"""Desktop mesh interchange and Gmsh geometry, independent of Qt."""

from __future__ import annotations

from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from math import cos, isfinite, radians, remainder, sin
from pathlib import Path
import re
from threading import Lock


_CELL_CODES = {3: 5, 4: 9, 6: 22, 8: 23, 9: 28}
_EDGE_CODES = {2: 3, 3: 21}
_CELL_SIZES = {code: size for size, code in _CELL_CODES.items()}
_EDGE_SIZES = {code: size for size, code in _EDGE_CODES.items()}
_GMSH_CELLS = {2: 3, 3: 4, 9: 6, 16: 8, 10: 9}
_GMSH_EDGES = {1: 2, 8: 3}
_SAFE_ID = re.compile(r"[A-Za-z0-9_.-]+")
_GMSH_LOCK = Lock()


@dataclass
class Mesh2D:
    points: list[tuple[float, float]]
    cells: list[tuple[int, ...]]
    regions: dict[str, list[int]] = field(default_factory=dict)
    boundaries: dict[str, list[tuple[int, ...]]] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Shape:
    """Immutable geometry tree; angles are counterclockwise degrees.

    Rectangle x/y are its unrotated bottom-left corner, circle x/y its center.
    A Boolean shape stores two complete operands, with its own x/y translation
    applied after rotation about the midpoint of the operand bounding box.
    Names become material-region labels; locking affects editing only.
    """

    kind: str
    x: float
    y: float
    width: float
    height: float
    operation: str = "add"
    angle: float = 0.0
    name: str = ""
    locked: bool = False
    inner_radius: float = 0.0
    operands: tuple[Shape, ...] = ()

    @property
    def center(self) -> tuple[float, float]:
        if self.kind == "rectangle":
            return self.x + self.width / 2, self.y + self.height / 2
        if self.kind == "boolean":
            x0, y0, x1, y1 = _operand_bounds(self)
            return (x0 + x1) / 2 + self.x, (y0 + y1) / 2 + self.y
        return self.x, self.y


_BOOLEAN_OPERATIONS = {"union", "intersection", "difference", "symmetric_difference"}


def validate_shape(shape: Shape) -> None:
    """Validate editable geometry values without starting Gmsh."""
    if not all(isfinite(value) for value in (shape.x, shape.y, shape.width, shape.height, shape.angle, shape.inner_radius)):
        raise ValueError("Geometry values must be finite.")
    if shape.kind == "boolean":
        if shape.operation not in _BOOLEAN_OPERATIONS:
            raise ValueError(f"Unknown Boolean operation {shape.operation}.")
        if len(shape.operands) != 2:
            raise ValueError("A Boolean operation requires exactly two shapes.")
        for operand in shape.operands:
            validate_shape(operand)
    elif shape.kind == "rectangle":
        if shape.width <= 0 or shape.height <= 0:
            raise ValueError("Rectangle width and height must be positive.")
        if shape.inner_radius:
            raise ValueError("Only a circle or annulus can have an inner radius.")
    elif shape.kind in ("circle", "annulus"):
        if shape.width <= 0:
            raise ValueError("The outer radius must be positive.")
        if not 0 <= shape.inner_radius < shape.width:
            raise ValueError("The inner radius must be nonnegative and smaller than the outer radius.")
        if shape.kind == "annulus" and shape.inner_radius == 0:
            raise ValueError("An annulus requires a positive inner radius.")
    else:
        raise ValueError(f"Unknown shape {shape.kind}.")


def _operand_bounds(shape: Shape) -> tuple[float, float, float, float]:
    bounds = [shape_bounds(operand) for operand in shape.operands]
    return min(b[0] for b in bounds), min(b[1] for b in bounds), max(b[2] for b in bounds), max(b[3] for b in bounds)


def shape_bounds(shape: Shape) -> tuple[float, float, float, float]:
    """Conservative world bounds, also defining the Boolean editor pivot.

    Operand bounds deliberately include the cut-away parts of Boolean shapes,
    so moving or rotating a composite never changes its pivot unexpectedly.
    """
    if shape.kind in ("circle", "annulus"):
        return shape.x - shape.width, shape.y - shape.width, shape.x + shape.width, shape.y + shape.width
    if shape.kind == "boolean":
        x0, y0, x1, y1 = _operand_bounds(shape)
        x0, y0, x1, y1 = x0 + shape.x, y0 + shape.y, x1 + shape.x, y1 + shape.y
    else:
        x0, y0, x1, y1 = shape.x, shape.y, shape.x + shape.width, shape.y + shape.height
    cx, cy = shape.center
    angle = radians(remainder(shape.angle, 360.0))
    c, s = cos(angle), sin(angle)
    corners = [(cx + c * (x - cx) - s * (y - cy), cy + s * (x - cx) + c * (y - cy))
               for x in (x0, x1) for y in (y0, y1)]
    return min(x for x, _ in corners), min(y for _, y in corners), max(x for x, _ in corners), max(y for _, y in corners)


def group_id(label: str, used: set[str], prefix: str = "group") -> str:
    """Keep solver identifiers independent of user-facing names."""
    base = re.sub(r"[^A-Za-z0-9_.-]+", "_", label.strip()).strip("_.-") or prefix
    result = base
    number = 2
    while result == "DEFAULT" or result in used:
        result = f"{base}_{number}"
        number += 1
    return result


def validate_mesh(mesh: Mesh2D, require_regions: bool = False) -> None:
    if not mesh.points or not mesh.cells:
        raise ValueError("The mesh must contain nodes and 2D elements.")
    if any(not (isfinite(x) and isfinite(y)) for x, y in mesh.points):
        raise ValueError("The mesh contains non-finite coordinates.")

    names = set(mesh.regions) | set(mesh.boundaries)
    if len(names) != len(mesh.regions) + len(mesh.boundaries):
        raise ValueError("A boundary and a material region use the same identifier.")
    if any(not _SAFE_ID.fullmatch(name) or name == "DEFAULT" for name in names):
        raise ValueError("A group has an invalid solver identifier.")

    nodes = len(mesh.points)
    elements = set()
    for cell in mesh.cells:
        if len(cell) not in _CELL_CODES or len(set(cell)) != len(cell) or any(not 0 <= node < nodes for node in cell):
            raise ValueError("The mesh contains an invalid or unsupported 2D element.")
        key = frozenset(cell)
        if key in elements:
            raise ValueError("The mesh contains duplicate 2D elements.")
        elements.add(key)

    assigned: set[int] = set()
    for name, indices in mesh.regions.items():
        if not indices or any(not 0 <= index < len(mesh.cells) for index in indices):
            raise ValueError(f"Material region {name} is empty or references an unknown element.")
        if len(set(indices)) != len(indices) or assigned.intersection(indices):
            raise ValueError(f"Material region {name} overlaps another assignment.")
        assigned.update(indices)
    if require_regions and len(assigned) != len(mesh.cells):
        raise ValueError(f"Assign materials to the remaining {len(mesh.cells) - len(assigned)} elements.")

    for name, edges in mesh.boundaries.items():
        if not edges or any(
            len(edge) not in _EDGE_CODES or len(set(edge)) != len(edge) or any(not 0 <= node < nodes for node in edge)
            for edge in edges
        ):
            raise ValueError(f"Boundary {name} is empty or contains an invalid edge.")


def _records(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            text = line.split("%", 1)[0].strip()
            if text:
                yield text


def _header(records, key: str) -> str:
    label, separator, value = next(records, "").partition("=")
    if not separator or label.strip() != key or not value.strip():
        raise ValueError(f"Expected {key} in the SU2 mesh.")
    return value.strip()


def _count(records, key: str) -> int:
    count = int(_header(records, key))
    if count < 0:
        raise ValueError(f"Invalid count for {key}.")
    return count


def _element(text: str, sizes: dict[int, int]) -> tuple[int, tuple[int, ...]]:
    values = tuple(map(int, text.split()))
    if not values or values[0] not in sizes or len(values) not in (sizes[values[0]] + 1, sizes[values[0]] + 2):
        raise ValueError(f"Unsupported or incomplete mesh element: {text}")
    code = values[0]
    return code, values[1 : sizes[code] + 1]


def _load_su2(path: Path) -> Mesh2D:
    with closing(_records(path)) as records:
        return _read_su2(records)


def _read_su2(records) -> Mesh2D:
    if _count(records, "NDIME") != 2:
        raise ValueError("Only planar 2D SU2 meshes are supported.")
    raw_cells = [_element(next(records, ""), _CELL_SIZES)[1] for _ in range(_count(records, "NELEM"))]

    points, node_ids = [], {}
    for index in range(_count(records, "NPOIN")):
        values = next(records, "").split()
        if len(values) not in (2, 3):
            raise ValueError("Invalid SU2 node record.")
        node = int(values[2]) if len(values) == 3 else index
        if node in node_ids:
            raise ValueError(f"Duplicate SU2 node {node}.")
        node_ids[node] = index
        points.append((float(values[0]), float(values[1])))

    def remap(nodes):
        try:
            return tuple(node_ids[node] for node in nodes)
        except KeyError as error:
            raise ValueError(f"Element references unknown SU2 node {error.args[0]}.") from error

    mesh = Mesh2D(points, [remap(nodes) for nodes in raw_cells])
    cell_indices = {frozenset(cell): index for index, cell in enumerate(mesh.cells)}
    used: set[str] = set()
    element_sizes = _CELL_SIZES | _EDGE_SIZES
    for _ in range(_count(records, "NMARK")):
        label = _header(records, "MARKER_TAG")
        items = [_element(next(records, ""), element_sizes) for _ in range(_count(records, "MARKER_ELEMS"))]
        if not items:
            continue
        name = group_id(label, used)
        used.add(name)
        if name != label:
            mesh.labels[name] = label
        if all(code in _EDGE_SIZES for code, _ in items):
            mesh.boundaries[name] = [remap(nodes) for _, nodes in items]
        elif all(code in _CELL_SIZES for code, _ in items):
            try:
                mesh.regions[name] = [cell_indices[frozenset(remap(nodes))] for _, nodes in items]
            except KeyError as error:
                raise ValueError(f"Material marker {label} refers to an element outside NELEM.") from error
        else:
            raise ValueError(f"SU2 marker {label} mixes edges and 2D elements.")
    return mesh


def save_su2(mesh: Mesh2D, path: str | Path) -> None:
    validate_mesh(mesh)

    def record(code: int, nodes: tuple[int, ...]) -> str:
        return " ".join(map(str, (code, *nodes)))

    # NonLocFEM matches material marker rows to NELEM rows as text.
    cells = [record(_CELL_CODES[len(cell)], cell) for cell in mesh.cells]
    with Path(path).open("w", encoding="ascii", newline="\n") as stream:
        stream.write(f"NDIME= 2\nNELEM= {len(cells)}\n")
        stream.writelines(f"{row} {index}\n" for index, row in enumerate(cells))
        stream.write(f"NPOIN= {len(mesh.points)}\n")
        stream.writelines(f"{x:.17g} {y:.17g} {index}\n" for index, (x, y) in enumerate(mesh.points))
        stream.write(f"NMARK= {len(mesh.boundaries) + len(mesh.regions)}\n")
        for name, edges in mesh.boundaries.items():
            stream.write(f"MARKER_TAG= {name}\nMARKER_ELEMS= {len(edges)}\n")
            stream.writelines(record(_EDGE_CODES[len(edge)], edge) + "\n" for edge in edges)
        for name, indices in mesh.regions.items():
            stream.write(f"MARKER_TAG= {name}\nMARKER_ELEMS= {len(indices)}\n")
            stream.writelines(cells[index] + "\n" for index in indices)


@contextmanager
def _gmsh_session():
    try:
        import gmsh
    except (ImportError, OSError) as error:
        raise RuntimeError("Gmsh and its native library are required to open .msh or generate a 2D mesh.") from error
    with _GMSH_LOCK:
        gmsh.initialize(interruptible=False)
        try:
            gmsh.option.setNumber("General.Terminal", 0)
            yield gmsh
        except Exception as error:
            raise ValueError(f"Gmsh: {error}") from error
        finally:
            gmsh.finalize()


def _gmsh_elements(model, dimension: int, tag: int, indices: dict[int, int]):
    expected = _GMSH_CELLS if dimension == 2 else _GMSH_EDGES
    types, groups, node_groups = model.mesh.getElements(dimension, tag)
    for code, element_tags, node_tags in zip(types, groups, node_groups):
        if code not in expected:
            raise ValueError(f"Unsupported Gmsh element type {code}.")
        size = expected[code]
        for index, element in enumerate(element_tags):
            yield int(element), tuple(indices[node] for node in node_tags[index * size : (index + 1) * size])


def _read_gmsh(model) -> Mesh2D:
    if model.getEntities(3):
        raise ValueError("Only planar 2D Gmsh meshes are supported.")
    node_tags, coords, _ = model.mesh.getNodes()
    points = [(float(x), float(y)) for x, y in zip(coords[::3], coords[1::3])]
    z = coords[2::3]
    if len(z) and max(z) - min(z) > 1e-10 * max(1.0, max(map(abs, coords))):
        raise ValueError("The Gmsh mesh is not parallel to the XY plane.")

    nodes = {tag: index for index, tag in enumerate(node_tags)}
    cells = dict(_gmsh_elements(model, 2, -1, nodes))
    cell_indices = {tag: index for index, tag in enumerate(cells)}
    mesh = Mesh2D(points, list(cells.values()))
    used: set[str] = set()
    for dimension in (1, 2):
        for _, physical_tag in model.getPhysicalGroups(dimension):
            prefix = "Boundary" if dimension == 1 else "Region"
            label = model.getPhysicalName(dimension, physical_tag) or f"{prefix}_{physical_tag}"
            name = group_id(label, used, prefix)
            group = dict(
                item
                for entity in model.getEntitiesForPhysicalGroup(dimension, physical_tag)
                for item in _gmsh_elements(model, dimension, entity, nodes)
            )
            if not group:
                continue
            used.add(name)
            if name != label:
                mesh.labels[name] = label
            if dimension == 1:
                mesh.boundaries[name] = list(group.values())
            else:
                mesh.regions[name] = [cell_indices[tag] for tag in group]
    return mesh


def _add_exterior_boundary(mesh: Mesh2D) -> None:
    edges = {}
    counts = Counter()
    for cell in mesh.cells:
        corners = 3 if len(cell) in (3, 6) else 4
        for index in range(corners):
            edge = (cell[index], cell[(index + 1) % corners])
            key = tuple(sorted(edge))
            counts[key] += 1
            edges[key] = (*edge, cell[corners + index]) if len(cell) > corners else edge
    if any(count > 2 for count in counts.values()):
        raise ValueError("The mesh contains a non-manifold edge.")
    boundary = [edges[key] for key, count in counts.items() if count == 1]
    if boundary:
        mesh.boundaries[group_id("Boundary", set(mesh.regions))] = boundary


def load_mesh(path: str | Path) -> Mesh2D:
    path = Path(path)
    match path.suffix.lower():
        case ".su2":
            mesh = _load_su2(path)
        case ".msh":
            with _gmsh_session() as gmsh:
                gmsh.open(str(path.resolve()))
                mesh = _read_gmsh(gmsh.model)
        case _:
            raise ValueError("Choose an SU2 (.su2) or Gmsh (.msh) mesh.")
    validate_mesh(mesh)
    if not mesh.boundaries:
        _add_exterior_boundary(mesh)
    return mesh


def _surfaces(entities) -> list[tuple[int, int]]:
    return [(dimension, tag) for dimension, tag in entities if dimension == 2]


def _occ_boolean(occ, first, second, operation: str) -> list[tuple[int, int]]:
    if operation == "symmetric_difference":
        # Two disjoint cuts preserve holes and disconnected pieces exactly.
        # Keep the original right operand as a tool for the first cut, then
        # consume it with a copy of the original left operand in the second.
        first_copy = occ.copy(first)
        left_only, _ = occ.cut(first, second, removeTool=False)
        right_only, _ = occ.cut(second, first_copy)
        return _surfaces(left_only) + _surfaces(right_only)
    methods = {
        "add": occ.fragment,
        "fragment": occ.fragment,
        "union": occ.fuse,
        "intersection": occ.intersect,
        "difference": occ.cut,
    }
    if operation not in methods:
        raise ValueError(f"Unknown geometry operation {operation}.")
    result, _ = methods[operation](first, second)
    return _surfaces(result)


def _nonempty(occ, surfaces) -> None:
    if not surfaces or not sum(occ.getMass(2, tag) for _, tag in surfaces) > 0:
        raise ValueError("The Boolean operation produced an empty 2D domain; the original shapes were kept.")


def _build_occ_shape(occ, shape: Shape) -> list[tuple[int, int]]:
    if shape.kind == "boolean":
        first, second = (_build_occ_shape(occ, operand) for operand in shape.operands)
        surfaces = _occ_boolean(occ, first, second, shape.operation)
        _nonempty(occ, surfaces)
        # Operands already carry their own transforms. The new object's
        # rotation is independent, about the shared canvas/backend pivot.
        if remainder(shape.angle, 360.0):
            cx, cy = shape.center
            occ.rotate(surfaces, cx - shape.x, cy - shape.y, 0, 0, 0, 1, radians(remainder(shape.angle, 360.0)))
        if shape.x or shape.y:
            occ.translate(surfaces, shape.x, shape.y, 0)
        return surfaces
    if shape.kind == "rectangle":
        surfaces = [(2, occ.addRectangle(shape.x, shape.y, 0, shape.width, shape.height))]
        if remainder(shape.angle, 360.0):
            cx, cy = shape.center
            occ.rotate(surfaces, cx, cy, 0, 0, 0, 1, radians(remainder(shape.angle, 360.0)))
        return surfaces
    surfaces = [(2, occ.addDisk(shape.x, shape.y, 0, shape.width, shape.width))]
    if shape.inner_radius:
        hole = [(2, occ.addDisk(shape.x, shape.y, 0, shape.inner_radius, shape.inner_radius))]
        surfaces = _occ_boolean(occ, surfaces, hole, "difference")
    return surfaces


def combine_shapes(first: Shape, second: Shape, operation: str, name: str = "") -> Shape:
    """Return a valid Boolean object without modifying either input object.

    Empty intersections, complete subtractions and identical symmetric
    differences raise before the GUI replaces the selected source objects.
    """
    shape = Shape("boolean", 0, 0, 0, 0, operation=operation, name=name, operands=(first, second))
    validate_shape(shape)
    with _gmsh_session() as gmsh:
        gmsh.model.add("ValidateBoolean")
        _nonempty(gmsh.model.occ, _build_occ_shape(gmsh.model.occ, shape))
    return shape


def _geometry_regions(occ, shapes: list[Shape]):
    # Retain the original sequential API for older saved/calling code. New
    # Boolean objects encapsulate their own operations, independently of peers.
    if any(shape.kind != "boolean" and shape.operation not in ("add", "fragment") for shape in shapes):
        surfaces = []
        for shape in shapes:
            new_surfaces = _build_occ_shape(occ, shape)
            operation = "add" if shape.kind == "boolean" else shape.operation
            if surfaces:
                surfaces = _occ_boolean(occ, surfaces, new_surfaces, operation)
            elif operation in ("add", "fragment"):
                surfaces = new_surfaces
            else:
                raise ValueError("The first shape must be added before a Boolean operation.")
            _nonempty(occ, surfaces)
        return surfaces, [(f"Region_{index}", [tag]) for index, (_, tag) in enumerate(sorted(surfaces), 1)]

    entities, owners = [], []
    for index, shape in enumerate(shapes):
        new_surfaces = _build_occ_shape(occ, shape)
        entities.extend(new_surfaces)
        owners.extend([index] * len(new_surfaces))
    if len(entities) > 1:
        result, mapping = occ.fragment(entities[:1], entities[1:])
        surfaces = _surfaces(result)
    else:
        surfaces, mapping = entities, [entities]
    _nonempty(occ, surfaces)

    # Fragment all figures in one OCC operation: touching/overlapping material
    # regions then share actual mesh nodes. In an overlap, the last named
    # figure owns the shared part, so each element has just one material.
    ownership = {tag: owner for owner, pieces in zip(owners, mapping) for _, tag in _surfaces(pieces)}
    groups: dict[tuple[str, int], tuple[str, list[int]]] = {}
    for index, (_, tag) in enumerate(sorted(surfaces), 1):
        owner = ownership[tag]
        name = shapes[owner].name
        key = ("named", owner) if name else ("fragment", tag)
        groups.setdefault(key, (name or f"Region_{index}", []))[1].append(tag)
    return surfaces, list(groups.values())


def generate_mesh(shapes: list[Shape], mesh_size: float) -> Mesh2D:
    if not shapes or not isfinite(mesh_size) or mesh_size <= 0:
        raise ValueError("Add at least one shape and enter a positive mesh size.")
    for shape in shapes:
        validate_shape(shape)
    with _gmsh_session() as gmsh:
        model = gmsh.model
        model.add("NonLocFEM")
        surfaces, regions = _geometry_regions(model.occ, shapes)
        model.occ.synchronize()

        for name, tags in regions:
            group = model.addPhysicalGroup(2, tags)
            model.setPhysicalName(2, group, name)
        boundary = model.getBoundary(surfaces, combined=True, oriented=False)
        for index, (_, tag) in enumerate(sorted(boundary), 1):
            group = model.addPhysicalGroup(1, [tag])
            model.setPhysicalName(1, group, f"Boundary_{index}")
        gmsh.option.setNumber("Mesh.MeshSizeMin", mesh_size)
        gmsh.option.setNumber("Mesh.MeshSizeMax", mesh_size)
        model.mesh.generate(2)
        mesh = _read_gmsh(model)
    validate_mesh(mesh, require_regions=True)
    return mesh
