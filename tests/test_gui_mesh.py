from dataclasses import replace
from math import hypot, pi, sqrt
from pathlib import Path

import pytest

from nonlocgui.geometry.mesh import (
    Mesh2D, Shape, combine_shapes, generate_mesh, load_mesh, save_su2,
    shape_bounds, validate_mesh, validate_shape,
)


SOLVER_FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_existing_su2_preserves_material_and_boundary_markers(tmp_path):
    mesh = load_mesh(SOLVER_FIXTURES / "composite_ring.su2")
    assert set(mesh.regions) == {"Inner_Material", "Outer_Material"}
    assert {"Left", "Outer", "Inner"} <= set(mesh.boundaries)
    validate_mesh(mesh, require_regions=True)

    output = tmp_path / "roundtrip.su2"
    save_su2(mesh, output)
    assert load_mesh(output) == mesh


def test_su2_canonicalizes_nodes_and_group_names(tmp_path):
    source = tmp_path / "external.su2"
    source.write_text(
        """% Noncontiguous external point IDs
NDIME = 2
NELEM= 2
5 10 20 30 1
5 10 30 40 2
NPOIN= 4
0 0 10
1 0 20
1 1 30
0 1 40
NMARK= 2
MARKER_TAG= Слой изолят
MARKER_ELEMS= 1
5 30 10 20
MARKER_TAG= fixed end
MARKER_ELEMS= 1
3 10 40
""",
        encoding="utf-8",
    )
    mesh = load_mesh(source)
    assert mesh.cells == [(0, 1, 2), (0, 2, 3)]
    assert mesh.regions == {"group": [0]}
    assert mesh.boundaries == {"fixed_end": [(0, 3)]}
    assert mesh.labels == {"group": "Слой изолят", "fixed_end": "fixed end"}
    with pytest.raises(ValueError, match="remaining 1"):
        validate_mesh(mesh, require_regions=True)
    mesh.regions["overlap"] = [0, 1]
    with pytest.raises(ValueError, match="overlaps"):
        validate_mesh(mesh)


def test_untagged_mesh_gets_exterior_edges_only(tmp_path):
    mesh = Mesh2D([(0, 0), (1, 0), (1, 1), (0, 1)], [(0, 1, 2), (0, 2, 3)])
    path = tmp_path / "untagged.su2"
    save_su2(mesh, path)
    assert load_mesh(path).boundaries == {"Boundary": [(0, 1), (1, 2), (2, 3), (3, 0)]}


def test_gmsh_import_preserves_physical_groups(tmp_path):
    pytest.importorskip("gmsh")
    source = tmp_path / "external.msh"
    source.write_text(
        """$MeshFormat
2.2 0 8
$EndMeshFormat
$PhysicalNames
2
1 1 "Fixed edge"
2 2 "Material A"
$EndPhysicalNames
$Nodes
3
1 0 0 0
2 1 0 0
3 0 1 0
$EndNodes
$Elements
2
1 1 2 1 1 1 2
2 2 2 2 2 1 2 3
$EndElements
""",
        encoding="ascii",
    )
    mesh = load_mesh(source)
    assert mesh.regions == {"Material_A": [0]}
    assert mesh.boundaries == {"Fixed_edge": [(0, 1)]}
    assert mesh.labels == {"Material_A": "Material A", "Fixed_edge": "Fixed edge"}


@pytest.mark.parametrize(
    ("operation", "regions"),
    [("add", 3), ("union", 1), ("intersection", 1), ("difference", 1)],
)
@pytest.mark.parametrize("angle", [0, 30])
def test_generate_boolean_mesh(operation, regions, angle):
    pytest.importorskip("gmsh")
    mesh = generate_mesh(
        [Shape("rectangle", 0, 0, 2, 2, angle=angle), Shape("circle", 2, 1, 0.6, 0, operation)],
        0.3,
    )
    assert len(mesh.regions) == regions
    assert mesh.boundaries
    validate_mesh(mesh, require_regions=True)


def test_rotated_rectangle_has_expected_corners_and_roundtrips(tmp_path):
    pytest.importorskip("gmsh")
    shape = Shape("rectangle", 3, -2, 4, 2, angle=30)
    assert shape.center == (5, -1)
    mesh = generate_mesh([shape], 0.5)
    expected = [(5 + (dx * sqrt(3) - dy) / 2, -1 + (dx + dy * sqrt(3)) / 2)
                for dx in (-2, 2) for dy in (-1, 1)]
    for x, y in expected:
        assert any(hypot(x - px, y - py) < 1e-10 for px, py in mesh.points)
    assert set(mesh.regions) == {"Region_1"}
    assert set(mesh.boundaries) == {f"Boundary_{index}" for index in range(1, 5)}
    path = tmp_path / "rotated.su2"
    save_su2(mesh, path)
    assert load_mesh(path) == mesh


def test_circle_angle_preserves_center_and_radius():
    pytest.importorskip("gmsh")
    shape = Shape("circle", 2, -1, 0.75, 0, angle=-137)
    assert shape.center == (2, -1)
    mesh = generate_mesh([shape], 0.2)
    boundary_nodes = {node for edges in mesh.boundaries.values() for edge in edges for node in edge}
    assert boundary_nodes
    for index in boundary_nodes:
        x, y = mesh.points[index]
        assert hypot(x - 2, y + 1) == pytest.approx(0.75)


def test_nonfinite_rotation_is_rejected():
    pytest.importorskip("gmsh")
    with pytest.raises(ValueError, match="finite"):
        generate_mesh([Shape("rectangle", 0, 0, 1, 1, angle=float("inf"))], 0.2)


def _area(mesh, indices=None):
    area = 0.0
    for index in range(len(mesh.cells)) if indices is None else indices:
        points = [mesh.points[node] for node in mesh.cells[index]]
        area += abs(sum(x * y1 - x1 * y for (x, y), (x1, y1) in zip(points, points[1:] + points[:1]))) / 2
    return area


def _centers(mesh):
    return [(sum(mesh.points[node][0] for node in cell) / len(cell),
             sum(mesh.points[node][1] for node in cell) / len(cell)) for cell in mesh.cells]


def test_shape_metadata_preserves_positional_constructor_and_rotated_bounds():
    shape = Shape("rectangle", 3, -2, 4, 2, "add", 30, "Layer", True)
    assert shape.name == "Layer" and shape.locked
    assert shape.center == (5, -1)
    assert shape_bounds(shape) == pytest.approx((4.5 - sqrt(3), -2 - sqrt(3) / 2, 5.5 + sqrt(3), sqrt(3) / 2))
    validate_shape(shape)


@pytest.mark.parametrize("kind,inner_radius", [("circle", 0.8), ("annulus", 0.8)])
def test_annulus_has_exact_inner_outer_boundaries_and_no_elements_in_hole(kind, inner_radius):
    pytest.importorskip("gmsh")
    shape = Shape(kind, 2, -1, 2, 0, angle=47, name="Insulation", inner_radius=inner_radius)
    assert shape.center == (2, -1)
    assert shape_bounds(shape) == (0, -3, 4, 1)
    mesh = generate_mesh([shape], 0.14)
    assert set(mesh.regions) == {"Insulation"}
    assert _area(mesh) == pytest.approx(pi * (4 - inner_radius**2), rel=0.004)
    assert all(hypot(x - 2, y + 1) >= inner_radius - 0.01 for x, y in _centers(mesh))
    radii = [hypot(mesh.points[node][0] - 2, mesh.points[node][1] + 1)
             for edges in mesh.boundaries.values() for edge in edges for node in edge]
    assert min(radii) == pytest.approx(inner_radius)
    assert max(radii) == pytest.approx(2)
    assert all(min(abs(radius - inner_radius), abs(radius - 2)) < 1e-10 for radius in radii)


@pytest.mark.parametrize("inner_radius", [-0.1, 1, 2, float("nan")])
def test_invalid_annulus_radii_are_rejected(inner_radius):
    with pytest.raises(ValueError, match="radius|finite"):
        validate_shape(Shape("annulus", 0, 0, 1, 0, inner_radius=inner_radius))


@pytest.mark.parametrize(
    "operation,area,xmin,xmax",
    [("union", 3, 0, 3), ("intersection", 1, 1, 2), ("difference", 1, 0, 1),
     ("symmetric_difference", 2, 0, 3)],
)
def test_explicit_boolean_objects_have_expected_areas_and_do_not_fill_gaps(operation, area, xmin, xmax):
    pytest.importorskip("gmsh")
    first = Shape("rectangle", 0, 0, 2, 1, name="First", locked=True)
    second = Shape("rectangle", 1, 0, 2, 1, name="Second")
    shape = combine_shapes(first, second, operation, name="Result")
    assert shape.kind == "boolean" and shape.operands == (first, second)
    assert shape.center == (1.5, 0.5)
    assert first.name == "First" and first.locked
    mesh = generate_mesh([shape], 0.2)
    assert set(mesh.regions) == {"Result"}
    assert _area(mesh) == pytest.approx(area)
    assert min(x for x, _ in mesh.points) == pytest.approx(xmin)
    assert max(x for x, _ in mesh.points) == pytest.approx(xmax)
    if operation == "symmetric_difference":
        assert all(x < 1 or x > 2 for x, _ in _centers(mesh))
    validate_mesh(mesh, require_regions=True)


@pytest.mark.parametrize("operation", ["intersection", "difference", "symmetric_difference"])
def test_empty_boolean_result_keeps_original_shapes_unchanged(operation):
    pytest.importorskip("gmsh")
    first = Shape("rectangle", 0, 0, 1, 1, name="Original")
    second = replace(first, x=2) if operation == "intersection" else first
    with pytest.raises(ValueError, match="empty 2D domain"):
        combine_shapes(first, second, operation, name="Empty")
    assert first == Shape("rectangle", 0, 0, 1, 1, name="Original")
    assert _area(generate_mesh([first], 0.3)) == pytest.approx(1)


def test_composite_transform_uses_same_conservative_pivot_as_bounds_and_keeps_gap(tmp_path):
    pytest.importorskip("gmsh")
    first = Shape("rectangle", 0, 0, 1, 1)
    second = Shape("rectangle", 3, 0, 1, 1)
    combined = combine_shapes(first, second, "union", "Two islands")
    shape = replace(combined, x=5, y=-2, angle=90)
    assert combined.center == (2, 0.5)
    assert shape.center == (7, -1.5)
    assert shape_bounds(shape) == pytest.approx((6.5, -3.5, 7.5, 0.5))
    mesh = generate_mesh([shape], 0.2)
    assert set(mesh.regions) == {"Two_islands"}
    assert mesh.labels["Two_islands"] == "Two islands"
    assert _area(mesh) == pytest.approx(2)
    assert all(y < -2.5 or y > -0.5 for _, y in _centers(mesh))
    actual_bounds = (min(x for x, _ in mesh.points), min(y for _, y in mesh.points),
                     max(x for x, _ in mesh.points), max(y for _, y in mesh.points))
    assert actual_bounds == pytest.approx(shape_bounds(shape))
    output = tmp_path / "islands.su2"
    save_su2(mesh, output)
    loaded = load_mesh(output)
    assert loaded.points == mesh.points and loaded.cells == mesh.cells
    assert loaded.regions == mesh.regions and loaded.boundaries == mesh.boundaries


def test_named_overlapping_shapes_keep_conformal_material_regions():
    pytest.importorskip("gmsh")
    mesh = generate_mesh([Shape("rectangle", 0, 0, 2, 1, name="Matrix"),
                          Shape("rectangle", 1, 0, 2, 1, name="Insert", locked=True)], 0.2)
    assert set(mesh.regions) == {"Matrix", "Insert"}
    assert _area(mesh, mesh.regions["Matrix"]) == pytest.approx(1)
    assert _area(mesh, mesh.regions["Insert"]) == pytest.approx(2)
    assert _area(mesh) == pytest.approx(3)
    region_nodes = {name: {node for index in cells for node in mesh.cells[index]}
                    for name, cells in mesh.regions.items()}
    shared = region_nodes["Matrix"] & region_nodes["Insert"]
    assert len(shared) >= 3
    assert all(mesh.points[node][0] == pytest.approx(1) for node in shared)
    assert len({(round(x, 12), round(y, 12)) for x, y in mesh.points}) == len(mesh.points)
    for edges in mesh.boundaries.values():
        for first, second in edges:
            x0, y0 = mesh.points[first]
            x1, y1 = mesh.points[second]
            assert (x0 + x1) / 2 == pytest.approx(0) or (x0 + x1) / 2 == pytest.approx(3) or \
                   (y0 + y1) / 2 == pytest.approx(0) or (y0 + y1) / 2 == pytest.approx(1)
    validate_mesh(mesh, require_regions=True)


def test_nested_boolean_keeps_hole_around_separate_island():
    pytest.importorskip("gmsh")
    frame = combine_shapes(Shape("rectangle", 0, 0, 4, 4), Shape("rectangle", 1, 1, 2, 2), "difference")
    island = Shape("rectangle", 1.5, 1.5, 1, 1)
    shape = combine_shapes(frame, island, "union", "Frame and island")
    mesh = generate_mesh([shape], 0.25)
    assert set(mesh.regions) == {"Frame_and_island"}
    assert _area(mesh) == pytest.approx(13)
    for x, y in _centers(mesh):
        if 1 < x < 3 and 1 < y < 3:
            assert 1.5 < x < 2.5 and 1.5 < y < 2.5


def test_annulus_and_core_share_interface_without_exposing_it_as_boundary():
    pytest.importorskip("gmsh")
    mesh = generate_mesh([Shape("annulus", 0, 0, 2, 0, name="Shell", inner_radius=1),
                          Shape("circle", 0, 0, 1, 0, name="Core")], 0.15)
    assert set(mesh.regions) == {"Shell", "Core"}
    assert _area(mesh, mesh.regions["Shell"]) == pytest.approx(3 * pi, rel=0.004)
    assert _area(mesh, mesh.regions["Core"]) == pytest.approx(pi, rel=0.004)
    region_nodes = {name: {node for index in cells for node in mesh.cells[index]}
                    for name, cells in mesh.regions.items()}
    interface = region_nodes["Shell"] & region_nodes["Core"]
    assert len(interface) > 10
    assert all(hypot(*mesh.points[node]) == pytest.approx(1) for node in interface)
    assert all(hypot(*mesh.points[node]) == pytest.approx(2)
               for edges in mesh.boundaries.values() for edge in edges for node in edge)
