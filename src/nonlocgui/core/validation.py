"""Summarize project readiness and distinguish explicit values from defaults."""

from dataclasses import dataclass, field

from nonlocgui.geometry.mesh import validate_mesh
from nonlocgui.i18n import tr
from nonlocgui.core.model import (
    FREQUENCY_FIELDS, NONLOCAL_THRESHOLD, Field, _normalize_config, auxiliary_fields, boundary_fields,
    boundary_section, material_fields, mode_label, model_fields, time_fields,
    validate_config_sections,
)


@dataclass(frozen=True)
class Check:
    title: str
    status: str
    details: tuple[str, ...]
    has_defaults: bool = False
    errors: tuple[str, ...] = ()


@dataclass
class _Section:
    title: str
    errors: list[str] = field(default_factory=list)
    details: list[str] = field(default_factory=list)
    has_default: bool = False
    has_configured: bool = False

    def add(self, label, value, *, origin="configured"):
        marks = {
            "configured": ("задано", "set"),
            "default": ("по умолчанию", "default"),
            "seeded": ("стартовое значение GUI", "GUI starter value"),
        }
        self.details.append(f"{label} · {value} ({tr(*marks[origin])})")
        self.has_default |= origin != "configured"
        self.has_configured |= origin == "configured"

    def result(self):
        status = "error" if self.errors else "configured" if self.has_configured else "default"
        return Check(self.title, status, (*self.errors, *self.details), self.has_default, tuple(self.errors))


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _fields(row, values, fields, seeded, group=""):
    for item in fields:
        label = f"{group} · {item.label}" if group else item.label
        if item.key in values:
            origin = "seeded" if item.key in seeded and seeded[item.key] == values[item.key] else "configured"
            try:
                text = item.editor_text(values[item.key])
            except (TypeError, ValueError):
                continue  # The section already carries the validation error.
            row.add(label, text, origin=origin)
        else:
            try:
                fallback = item.default_hint(values)
            except (TypeError, ValueError):
                continue
            if fallback is not None:
                row.add(label, fallback, origin="default")


def _segment(index):
    return tr("Сегмент {index}", "Segment {index}", index=index + 1)


def _mesh_details(row, dimension, mesh, config, seeded, geometry_pending):
    if dimension == 2:
        if geometry_pending:
            row.errors.append(tr("Эскиз изменён. Постройте сетку заново.",
                                 "The geometry has changed. Generate the mesh again."))
        if mesh is None:
            if not geometry_pending:
                row.errors.append(tr("Постройте или импортируйте 2D-сетку.", "Generate or import a 2D mesh."))
            return
        try:
            validate_mesh(mesh)
        except ValueError as error:
            row.errors.append(str(error))
        row.add(tr("Сетка", "Mesh"), tr("{nodes} узлов, {cells} элементов", "{nodes} nodes, {cells} elements",
                                        nodes=len(mesh.points), cells=len(mesh.cells)))
        return

    spec = _mapping(config.get("mesh"))
    fields = (
        Field("element_order", ("Порядок элемента", "Element order"), fallback=1),
        Field("quadrature_order", ("Порядок квадратуры", "Quadrature order"),
              fallback=lambda values: values.get("element_order", 1)),
    )
    _fields(row, spec, fields, _mapping(seeded.get("mesh")))
    segment_fields = (
        Field("length", ("Длина, м", "Length, m")),
        Field("elements_count", ("Количество элементов", "Number of elements")),
    )
    old_segments = seeded.get("materials", [])
    if isinstance(config.get("materials"), list):
        for index, segment in enumerate(config["materials"]):
            old = old_segments[index] if isinstance(old_segments, list) and index < len(old_segments) else {}
            _fields(row, _mapping(segment), segment_fields, _mapping(old), _segment(index))


def _material_details(row, config, seeded, dimension, problem, analysis, mesh, physics):
    materials = config.get("materials")
    if not isinstance(materials, list if dimension == 1 else dict):
        return
    seed_materials = seeded.get("materials", [] if dimension == 1 else {})
    items = enumerate(materials) if dimension == 1 else materials.items()
    for key, material in items:
        material = _mapping(material)
        if dimension == 1:
            old = _mapping(seed_materials[key]) if isinstance(seed_materials, list) and key < len(seed_materials) else {}
            group = _segment(key)
        else:
            old = _mapping(_mapping(seed_materials).get(key))
            group = mesh.labels.get(key, key) if mesh else key
        physical = _mapping(material.get("physical"))
        fields = material_fields(dimension, problem, analysis)
        if analysis == "stationary":
            # Heat storage and relaxation apply to transient problems.
            fields = tuple(item for item in fields if item.key not in ("capacity", "density", "relaxation_time")
                           or item.key in physical)
        if problem == "mechanical":
            fields = tuple(item for item in fields if item.key != "thermal_expansion" or item.key in physical)
        _fields(row, physical, fields, _mapping(old.get("physical")), group)
        for kind in physics:
            model_key = f"{kind}_model" if f"{kind}_model" in material else "model"
            label = group if len(physics) == 1 else f"{group} · {_physics_name(kind)}"
            if model_key not in material:
                row.add(label, tr("локальная модель, p₁ = 1", "local model, p₁ = 1"), origin="default")
                continue
            model = _mapping(material[model_key])
            fields = tuple(item for item in model_fields(dimension)
                           if item.key not in ("local_weight", "nonlocal_radius") or item.key in model)
            weight = model.get("local_weight")
            if isinstance(weight, (int, float)) and weight >= NONLOCAL_THRESHOLD:
                fields = tuple(item for item in fields if item.key in model)
            _fields(row, model, fields, _mapping(old.get(model_key)), label)


def _physics_name(physics):
    return tr("Теплопроводность", "Heat transfer") if physics == "thermal" else tr("Механика", "Mechanics")


def _boundary_details(row, boundaries, seeded, dimension, physics, mesh):
    names = ("left", "right") if dimension == 1 else dict.fromkeys([*(mesh.boundaries if mesh else ()), *boundaries])
    side_labels = {"left": tr("Слева", "Left"), "right": tr("Справа", "Right")}
    for name in names:
        group = side_labels.get(name, name) if dimension == 1 else mesh.labels.get(name, name) if mesh else name
        condition = boundaries.get(name)
        old = seeded.get(name)
        if name not in boundaries and dimension == 2:
            value = tr("нулевой тепловой поток", "zero heat flux") if physics == "thermal" else tr(
                "свободная граница, нулевая нагрузка", "free boundary, zero traction")
            row.add(group, value, origin="default")
        elif dimension == 2 and physics == "mechanical" and isinstance(condition, list):
            for index, (axis, component) in enumerate(zip(("x", "y"), condition)):
                label = f"{group} · {axis}"
                if component is None:
                    row.add(label, tr("нулевая нагрузка", "zero traction"), origin="default")
                elif isinstance(component, dict):
                    kind = "pressure" if "pressure" in component else "displacement"
                    old_component = _mapping(old[index]) if isinstance(old, list) and index < len(old) else {}
                    _fields(row, component, boundary_fields(dimension, physics, kind), old_component, label)
        elif isinstance(condition, dict) and isinstance(condition.get("kind"), str):
            kind = condition["kind"]
            old = _mapping(old)
            _fields(row, condition, boundary_fields(dimension, physics, kind),
                    old if old.get("kind") == kind else {}, group)


def check_project(config, mesh=None, *, geometry_pending=False, seeded_defaults=None):
    config = _normalize_config(config)
    seeded = _mapping(seeded_defaults)
    task = _mapping(config.get("task"))
    dimension, problem, analysis = (task.get(key) for key in ("dimension", "problem", "analysis_type"))

    regions = list(mesh.regions) if mesh else None
    if mesh and sum(map(len, mesh.regions.values())) < len(mesh.cells):
        regions.append("DEFAULT")
    effective = config
    if dimension == 2 and isinstance(config.get("mesh", {}), dict):
        # The GUI writes the current mesh to a fresh SU2 file for each run.
        effective = {**config, "mesh": {"path": "mesh.su2"}}
    errors = validate_config_sections(effective, region_names=regions, boundary_names=mesh.boundaries if mesh else None)

    task_row = _Section(tr("Режим расчёта", "Analysis mode"), errors.get("task", []))
    if task_row.errors:
        return (task_row.result(),)
    task_row.add(tr("Режим", "Mode"), mode_label(dimension, problem, analysis),
                 origin="seeded" if task == seeded.get("task") else "configured")

    mesh_row = _Section(tr("Сетка", "Mesh"), errors["mesh"])
    _mesh_details(mesh_row, dimension, mesh, config, seeded, geometry_pending)
    rows = [task_row, mesh_row]
    physics = ("thermal", "mechanical") if problem == "thermomechanical" else (problem,)
    material_row = _Section(tr("Материалы и нелокальность", "Materials and nonlocality"), errors["materials"])
    _material_details(material_row, config, seeded, dimension, problem, analysis, mesh, physics)
    rows.append(material_row)

    for kind in physics:
        key = boundary_section(problem, kind)
        title = tr("Граничные условия", "Boundary conditions")
        if len(physics) > 1:
            title = f"{title} · {_physics_name(kind)}"
        row = _Section(title, errors[key])
        _boundary_details(row, _mapping(config.get(key)), _mapping(seeded.get(key)), dimension, kind, mesh)
        if dimension == 2 and mesh is None and not row.errors:
            row.errors.append(tr("Загрузите сетку, чтобы проверить границы.", "Load a mesh to check the boundaries."))
        rows.append(row)

    if analysis == "time_dependent":
        row = _Section(tr("Время", "Time"), errors["time"])
        _fields(row, _mapping(config.get("time")), time_fields(dimension), _mapping(seeded.get("time")))
        rows.append(row)
    elif analysis == "time_harmonic":
        row = _Section(tr("Частоты", "Frequencies"), errors["frequency"])
        _fields(row, _mapping(config.get("frequency")), FREQUENCY_FIELDS, _mapping(seeded.get("frequency")))
        rows.append(row)

    auxiliary = auxiliary_fields(dimension, problem, analysis)
    if auxiliary or errors["auxiliary"]:
        row = _Section(tr("Источники и параметры решателя", "Sources and solver settings"), errors["auxiliary"])
        _fields(row, _mapping(config.get("auxiliary")), auxiliary, _mapping(seeded.get("auxiliary")))
        rows.append(row)
    row = _Section(tr("Сохранение результатов", "Saving results"))
    save = config.get("save", {})
    if not isinstance(save, dict):
        row.errors.append(tr("Поле save должно быть объектом.", "The save field must be an object."))
    elif "precision" in save and type(save["precision"]) is not int:
        row.errors.append(tr("Точность сохранения должна быть целым числом.", "Output precision must be an integer."))
    else:
        precision = Field("precision", ("Точность текстовых результатов", "Text output precision"), "integer",
                          fallback=6 if dimension == 1 else "17 (CSV), 6 (VTK)")
        _fields(row, save, (precision,), _mapping(seeded.get("save")))
    rows.append(row)
    return tuple(row.result() for row in rows)
