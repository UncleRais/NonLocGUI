"""Fields, validation and study variants for NonLocFEM JSON configurations."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, replace
from itertools import product
import json
from math import isfinite, prod
from pathlib import Path
import re
from sys import float_info
from typing import Any

from nonlocgui.i18n import tr


MODES = (
    (1, "thermal", "stationary", "1D · Стационарное тепло"),
    (1, "thermal", "time_dependent", "1D · Нестационарное тепло"),
    (1, "mechanical", "stationary", "1D · Статика"),
    (1, "mechanical", "time_harmonic", "1D · Гармоническая механика"),
    (2, "thermal", "stationary", "2D · Стационарное тепло"),
    (2, "thermal", "time_dependent", "2D · Нестационарное тепло"),
    (2, "mechanical", "stationary", "2D · Статика"),
    (2, "mechanical", "time_dependent", "2D · Динамика"),
    (2, "thermomechanical", "stationary", "2D · Термомеханика"),
)
_MODES_ENGLISH = (
    "1D · Steady heat transfer",
    "1D · Transient heat transfer",
    "1D · Static mechanics",
    "1D · Harmonic mechanics",
    "2D · Steady heat transfer",
    "2D · Transient heat transfer",
    "2D · Static mechanics",
    "2D · Transient mechanics",
    "2D · Thermomechanics",
)
_MODE_LABELS = {mode[:3]: (mode[3], english) for mode, english in zip(MODES, _MODES_ENGLISH)}
INFLUENCES = ("constant", "polynomial", "exponential")
FREQUENCY_UNITS = ("Hz", "KHz", "MHz", "GHz")
ORDERS = ("linear", "quadratic", "cubic", "quartic", "quintic")
NONLOCAL_THRESHOLD = 0.999


def mode_label(dimension: int, problem: str, analysis: str) -> str:
    return tr(*_MODE_LABELS[(dimension, problem, analysis)])


@dataclass(frozen=True)
class Field:
    key: str
    _label: str | tuple[str, str]
    kind: str = "number"
    default: Any = None
    choices: tuple[str, ...] = ()
    required: bool = False
    fallback: Any = None
    formula_examples: tuple[str, ...] = ()
    formula_dimension: int = 0

    @property
    def label(self) -> str:
        return self._label if isinstance(self._label, str) else tr(*self._label)

    def default_hint(self, values: Mapping[str, Any]) -> str | None:
        value = self.fallback(values) if callable(self.fallback) else self.fallback
        return None if value is None else format_value(value)

    @property
    def formula_variables(self) -> tuple[str, ...]:
        return ("x", "y")[:self.formula_dimension]

    def editor_text(self, value: Any) -> str:
        if self.formula_variables:
            value = _display_formula_value(value, self.formula_variables)
        return format_value(value)

    def parse_editor_text(self, text: str, previous: Any = None) -> Any:
        value = parse_value(text)
        if self.formula_variables:
            return _encode_formula_value(value, self.formula_variables, previous)
        return value


TIME_FIELDS = (
    Field("time_step", ("Шаг времени, с", "Time step, s"), default=0.01, required=True),
    Field("steps_count", ("Количество шагов", "Number of steps"), "integer", 100, required=True),
    Field("initial_time", ("Начальное время, с", "Initial time, s"), default=0, fallback=0),
    Field("save_frequency", ("Сохранять каждый N-й шаг", "Save every Nth step"), "integer", 1, fallback=1),
)
FREQUENCY_FIELDS = (
    Field("range", ("Частоты, Гц (список)", "Frequencies, Hz (list)"), "value"),
    Field("units", ("Единица интервала", "Interval units"), "choice", "Hz", FREQUENCY_UNITS),
    Field("min_value", ("Минимальная частота, в выбранной единице", "Minimum frequency, in selected units")),
    Field("max_value", ("Максимальная частота, в выбранной единице", "Maximum frequency, in selected units")),
    Field("number_of_points", ("Число интервалов", "Number of intervals"), "integer"),
)


def time_fields(dimension: int) -> tuple[Field, ...]:
    # The 1D transient entry point starts at zero regardless of initial_time.
    return tuple(field for field in TIME_FIELDS if dimension == 2 or field.key != "initial_time")


def material_fields(dimension: int, physics: str, analysis: str = "stationary") -> tuple[Field, ...]:
    fields: dict[str, Field] = {}
    if physics in ("thermal", "thermomechanical"):
        fields.update((field.key, field) for field in (
            Field("conductivity", ("Теплопроводность, Вт/(м·К)", "Thermal conductivity, W/(m·K)"),
                  "value", required=True, formula_dimension=dimension,
                  formula_examples=("10 + x",) if dimension == 1 else (
                      "10 + x", '["10 + x", 12]', '["10 + x", 12, 0]')),
            Field("capacity", ("Удельная теплоёмкость, Дж/(кг·К)", "Specific heat capacity, J/(kg·K)"), fallback=1),
            Field("density", ("Плотность, кг/м³", "Density, kg/m³"), fallback=1),
            Field("relaxation_time", ("Время релаксации, с", "Relaxation time, s"), fallback=0),
        ))
    if physics in ("mechanical", "thermomechanical"):
        young = "youngs_modulus" if dimension == 1 else "young_modulus"
        young_examples = (("2e11 + 1e9*x",) if dimension == 1 else
                          ("2e11 + 1e9*x", '["2e11 + 1e9*x", 1.5e11]'))
        fields[young] = Field(young, ("Модуль Юнга, Па", "Young’s modulus, Pa"), "value", required=True,
                              formula_examples=young_examples, formula_dimension=dimension)
        if physics != "thermomechanical":
            density_required = dimension == 2 and analysis == "time_dependent"
            fields["density"] = Field("density", ("Плотность, кг/м³", "Density, kg/m³"), "value",
                                      required=density_required, fallback=1 if dimension == 1 else None,
                                      formula_examples=("7800 + 10*x",), formula_dimension=dimension)
        if dimension == 2:
            fields.update((field.key, field) for field in (
                Field("poissons_ratio", ("Коэффициент Пуассона", "Poisson’s ratio"), "value", required=True,
                      formula_examples=("0.3 + 0.01*x", '["0.3 + 0.01*x", null]'), formula_dimension=dimension),
                Field("shear_modulus", ("Модуль сдвига, Па", "Shear modulus, Pa"), "value",
                      formula_examples=("8e10 + 1e9*x",), formula_dimension=dimension),
                Field("angle", ("Угол поворота материала, рад", "Material rotation angle, rad"), "value",
                      formula_examples=("0.1*x",), formula_dimension=dimension),
                Field("thermal_expansion", ("Коэффициент теплового расширения, 1/К", "Thermal expansion coefficient, 1/K"),
                      "value", fallback=0, formula_dimension=dimension, formula_examples=(
                          '["1.2e-5 + 1e-6*x", 1.2e-5]',
                          '["1.2e-5 + 1e-6*x", 1.2e-5, 0]')),
            ))
    return tuple(fields.values())


def _influence_exponent_default(values: Mapping[str, Any]) -> int | None:
    return None if values.get("influence") == "constant" else 2


def _influence_q_default(values: Mapping[str, Any]) -> int | float | None:
    influence = values.get("influence", "polynomial")
    if influence == "polynomial":
        return 1
    return 0.5 if influence == "exponential" else None


def model_fields(dimension: int) -> tuple[Field, ...]:
    radius_label = (("Радиус влияния, м", "Influence radius, m") if dimension == 1
                    else ("Полуоси влияния [r₁, r₂], м", "Influence radii [r₁, r₂], m"))
    common = (
        Field("local_weight", ("p₁ · Вес локальной части", "p₁ · Local weight"), default=1, fallback=1),
        Field("influence", ("φ · Функция влияния", "φ · Influence function"), "choice", "polynomial", INFLUENCES,
              fallback="polynomial"),
        Field("nonlocal_radius", radius_label, "value", 0, fallback=0),
        Field("search_radius", ("Радиус поиска соседей, м", "Neighbour search radius, m"), "value",
              fallback=lambda values: values.get("nonlocal_radius", 0)),
    )
    if dimension == 1:
        return common
    return common + (
        Field("distance", ("Метрика области влияния", "Influence distance metric"), "choice", "lp",
              ("lp", "ellipse_with_rotation"), fallback="lp"),
        Field("n", ("n · Показатель метрики", "n · Metric exponent"), "value",
              fallback=lambda values: None if values.get("distance") == "ellipse_with_rotation" else 2),
        Field("p", ("p · Параметр функции влияния", "p · Influence parameter"), "value",
              fallback=_influence_exponent_default),
        Field("q", ("q · Параметр функции влияния", "q · Influence parameter"), "value", fallback=_influence_q_default),
    )


def auxiliary_fields(dimension: int, problem: str, analysis: str) -> tuple[Field, ...]:
    if problem == "mechanical":
        if dimension != 1:
            return ()
        return (
            Field("right_part", ("Объёмная сила, Н/м³", "Body force density, N/m³"), "value", 0, fallback=0,
                  formula_examples=("1000*(1 + x)",), formula_dimension=1),
            Field("initial_distribution", ("Начальное приближение перемещения, м", "Initial displacement guess, m"),
                  "value", 0, fallback=0, formula_examples=("0.001*x",), formula_dimension=1),
        )
    kind = "number" if dimension == 1 else "value"
    fields = (
        Field("right_part", ("Объёмный источник тепла, Вт/м³", "Volumetric heat source, W/m³"), kind, 0, fallback=0,
              formula_examples=() if dimension == 1 else ("100 + 20*x",),
              formula_dimension=dimension if dimension == 2 else 0),
        Field("initial_distribution", ("Начальное распределение температуры, К", "Initial temperature distribution, K"),
              kind, 0, fallback=0, formula_examples=() if dimension == 1 else ("293.15 + 10*y",),
              formula_dimension=dimension if dimension == 2 else 0),
    )
    if analysis == "stationary":
        energy_label = (("Интеграл температуры для задачи Неймана, К·м", "Temperature integral for a Neumann problem, K·m")
                        if dimension == 1 else
                        ("Интеграл температуры для задачи Неймана, К·м²", "Temperature integral for a Neumann problem, K·m²"))
        fields += (Field("energy", energy_label, default=0, fallback=0),)
        if dimension == 2:
            fields += (Field("tolerance", ("Точность итераций", "Iteration tolerance"),
                             fallback=100 * float_info.epsilon),
                       Field("max_iterations", ("Максимальное количество итераций", "Maximum number of iterations"),
                             "integer", fallback=100))
    return fields


def boundary_section(problem: str, physics: str) -> str:
    return f"{physics}_boundaries" if problem == "thermomechanical" else "boundaries"


def model_section(problem: str, physics: str) -> str:
    return f"{physics}_model" if problem == "thermomechanical" else "model"


def boundary_kinds(dimension: int, physics: str) -> tuple[str, ...]:
    if physics == "thermal":
        kinds = ("temperature", "flux", "convection", "radiation", "combined")
    elif dimension == 1:
        kinds = ("displacement", "pressure", "spring", "combined")
    else:
        kinds = ("displacement", "pressure")
    return (("none",) + kinds) if dimension == 2 else kinds


def boundary_fields(dimension: int, physics: str, kind: str) -> tuple[Field, ...]:
    coefficient = "value" if dimension == 2 else "number"
    if physics == "thermal":
        temperature = Field("temperature", ("Температура, К", "Temperature, K"), coefficient, 0, required=True,
                            formula_examples=("293.15 + 10*x",) if dimension == 2 else (),
                            formula_dimension=dimension if dimension == 2 else 0)
        flux = Field("flux", ("Плотность теплового потока, Вт/м²", "Heat flux density, W/m²"), coefficient, 0,
                     required=True, formula_examples=("100 + 20*y",) if dimension == 2 else (),
                     formula_dimension=dimension if dimension == 2 else 0)
        heat_transfer = Field("heat_transfer", ("Коэффициент теплоотдачи, Вт/(м²·К)", "Heat transfer coefficient, W/(m²·K)"),
                              default=0, required=True)
        emissivity = Field("emissivity", ("Коэффициент излучения (≥ 0)", "Emissivity (≥ 0)"), default=0, required=True)
        return {
            "temperature": (temperature,),
            "flux": (flux,),
            "convection": (temperature, heat_transfer),
            "radiation": (emissivity,),
            "combined": (
                replace(flux, required=False, fallback=0),
                replace(temperature, required=False, fallback=lambda values: None if "heat_transfer" in values else 0),
                replace(heat_transfer, required=False, fallback=0),
                replace(emissivity, required=False, fallback=0),
            ),
        }.get(kind, ())
    displacement = Field("displacement", ("Перемещение, м", "Displacement, m"), coefficient, 0, required=True,
                         formula_examples=("0.001*x",) if dimension == 2 else (),
                         formula_dimension=dimension if dimension == 2 else 0)
    pressure_label = (("Нагрузка на границе, Па", "Boundary traction, Pa") if dimension == 1 else
                      ("Компонента нагрузки на границе, Па", "Boundary traction component, Pa"))
    pressure = Field("pressure", pressure_label, coefficient, 0, required=True,
                     formula_examples=("1000*(1 + y)",) if dimension == 2 else (),
                     formula_dimension=dimension if dimension == 2 else 0)
    stiffness = Field("stiffness", ("Удельная жёсткость пружины, Па/м", "Spring stiffness per unit area, Pa/m"),
                      default=0, required=True)
    return {
        "displacement": (displacement,),
        "pressure": (pressure,),
        "spring": (displacement, stiffness),
        "combined": (
            replace(pressure, required=False, fallback=0),
            replace(displacement, required=False, fallback=lambda values: None if "stiffness" in values else 0),
            replace(stiffness, required=False, fallback=0),
        ),
    }.get(kind, ())


def parse_value(text: str) -> Any:
    text = text.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        try:
            value = float(text)
        except ValueError:
            return text
        return value if isfinite(value) else text


def format_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def material_from_db(entry: Mapping[str, Any], dimension: int, physics: str) -> dict[str, Any]:
    physical = dict(entry)
    if dimension == 2 and "young_modulus" not in physical and "youngs_modulus" in physical:
        physical["young_modulus"] = physical["youngs_modulus"]
    if dimension == 1 and "youngs_modulus" not in physical and "young_modulus" in physical:
        physical["youngs_modulus"] = physical["young_modulus"]
    return {field.key: deepcopy(physical[field.key])
            for field in material_fields(dimension, physics) if field.key in physical}


def new_config(dimension: int, problem: str, analysis: str) -> dict[str, Any]:
    if (dimension, problem, analysis) not in {mode[:3] for mode in MODES}:
        raise ValueError(tr("Эта постановка не поддерживается.", "This analysis is not supported."))
    config: dict[str, Any] = {
        "task": {"dimension": dimension, "problem": problem, "analysis_type": analysis},
        "save": {"folder": "results", "csv": "solution", "precision": 12},
    }
    if dimension == 1:
        config["mesh"] = {"element_order": 1, "quadrature_order": 2}
        physical = {"conductivity": 1} if problem == "thermal" else {"youngs_modulus": 1, "density": 1}
        config["materials"] = [{"length": 1, "elements_count": 20, "physical": physical}]
        if problem == "thermal":
            config["boundaries"] = {
                "left": {"kind": "temperature", "temperature": 300},
                "right": {"kind": "temperature", "temperature": 400},
            }
        else:
            config["boundaries"] = {
                "left": {"kind": "displacement", "displacement": 0},
                "right": {"kind": "pressure", "pressure": 1},
            }
    else:
        config["mesh"] = {"path": ""}
        config["materials"] = {}
        config["save"]["vtk"] = "solution"
        for physics in _physics(problem):
            config[boundary_section(problem, physics)] = {}
    if analysis == "time_dependent":
        config["time"] = {field.key: field.default for field in time_fields(dimension)}
        if dimension == 1 and problem == "thermal":
            config["auxiliary"] = {"initial_distribution": 300}
    if analysis == "time_harmonic":
        config["frequency"] = {"range": [0, 10, 20]}
    return config


def _physics(problem: str) -> tuple[str, ...]:
    return ("thermal", "mechanical") if problem == "thermomechanical" else (problem,)


def _normalize_config(config: Mapping[str, Any]) -> dict[str, Any]:
    result = deepcopy(dict(config))
    task = result.get("task")
    if not isinstance(task, dict):
        return result
    old_time = task.pop("time_dependency", None)
    if "analysis_type" not in task and isinstance(old_time, bool):
        task["analysis_type"] = "time_dependent" if old_time else "stationary"
    materials = result.get("materials")
    if task.get("dimension") == 2 and isinstance(materials, dict):
        for material in materials.values():
            physical = material.get("physical") if isinstance(material, dict) else None
            if isinstance(physical, dict) and "young_modulus" not in physical and "youngs_modulus" in physical:
                physical["young_modulus"] = physical.pop("youngs_modulus")
    if task.get("dimension") == 1 and task.get("problem") == "mechanical":
        boundaries = result.get("boundaries")
        if isinstance(boundaries, dict):
            for condition in boundaries.values():
                if isinstance(condition, dict) and condition.get("kind") == "force" and "force" in condition:
                    condition["kind"] = "pressure"
                    condition["pressure"] = condition.pop("force")
    return result


def load_config(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError(tr("Файл постановки должен содержать объект JSON.", "The project file must contain a JSON object."))
    result = _normalize_config(data)
    mesh = result.get("mesh")
    if isinstance(mesh, dict) and isinstance(mesh.get("path"), str) and mesh["path"]:
        mesh_path = Path(mesh["path"]).expanduser()
        if not mesh_path.is_absolute():
            candidate = path.parent / mesh_path
            if candidate.is_file():
                mesh["path"] = str(candidate.resolve())
    return result


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


_VARIABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z_0-9.]*")
_FORMULA_TOKEN = re.compile(
    r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|[A-Za-z_][A-Za-z_0-9.]*"
)
_COORDINATE_NAMES = {"x", "y", "z", "t", "u"}


def _formula_parts(value: str, dimension: int) -> tuple[list[str], str] | None:
    header, separator, expression = value.partition(":")
    variables = header.replace(",", " ").split()
    # The CLI uses the declaration order to bind coordinates. Extra declared
    # arguments would be treated as solution-dependent coefficients.
    if (value.isascii() and separator and expression.strip() and ":" not in expression
        and len(set(variables)) == len(variables) == dimension
        and all(_VARIABLE_NAME.fullmatch(name) for name in variables)):
        return variables, expression.strip()
    return None


def _display_formula_value(value: Any, coordinates: tuple[str, ...]) -> Any:
    if isinstance(value, list):
        return [_display_formula_value(component, coordinates) for component in value]
    if isinstance(value, str) and (parts := _formula_parts(value, len(coordinates))):
        aliases, expression = parts
        names = dict(zip(aliases, coordinates))
        return _FORMULA_TOKEN.sub(lambda token: names.get(token[0], token[0]), expression)
    return value


def _encode_formula_value(value: Any, coordinates: tuple[str, ...], previous: Any) -> Any:
    if isinstance(value, list):
        previous_values = previous if isinstance(previous, list) else []
        return [
            _encode_formula_value(component, coordinates, previous_values[i] if i < len(previous_values) else None)
            for i, component in enumerate(value)
        ]
    if not isinstance(value, str) or ":" in value:
        return value
    if isinstance(previous, str) and ":" in previous and value == _display_formula_value(previous, coordinates):
        return previous
    return f"{' '.join(coordinates)} : {value}"


def _coefficient(value: Any, dimension: int) -> bool:
    if _number(value):
        return True
    if not isinstance(value, str) or not (parts := _formula_parts(value, dimension)):
        return False
    variables, expression = parts
    reserved = _COORDINATE_NAMES.intersection(_FORMULA_TOKEN.findall(expression))
    return reserved.issubset(variables)


def _field_value_valid(field: Field, value: Any, dimension: int) -> bool:
    if field.kind == "integer":
        return _integer(value)
    if field.formula_variables:
        return _coefficient(value, dimension)
    return _number(value)


def _radius(value: Any, dimension: int) -> list[float] | None:
    if _number(value):
        return [value] * dimension
    if isinstance(value, (list, tuple)) and len(value) == dimension and all(_number(x) for x in value):
        return list(value)
    return None


def _validate_nonlocal(model: Any, dimension: int, path: str) -> list[str]:
    if not isinstance(model, dict):
        return [tr("{path} должен быть объектом.", "{path} must be an object.", path=path)]
    errors = []
    weight = model.get("local_weight")
    radius = _radius(model.get("nonlocal_radius"), dimension)
    if not _number(weight) or not 0 < weight <= 1:
        errors.append(tr("{path}.local_weight должен быть в интервале (0, 1].",
                         "{path}.local_weight must be in the interval (0, 1].", path=path))
    if radius is None or min(radius) < 0:
        errors.append(tr("{path}.nonlocal_radius должен задавать {dimension} неотрицательных радиусов.",
                         "{path}.nonlocal_radius must specify {dimension} nonnegative radii.", path=path, dimension=dimension))
    elif _number(weight) and 0 < weight < NONLOCAL_THRESHOLD and min(radius) <= 0:
        errors.append(tr("При p₁ = {weight:g} радиус влияния ({path}.nonlocal_radius) должен быть положительным. "
                         "Задайте радиус в материале или укажите r₁ и, для 2D, r₂ в серии.",
                         "With p₁ = {weight:g}, the influence radius ({path}.nonlocal_radius) must be positive. "
                         "Set the material radius or enter r₁ and, for 2D, r₂ in the study.", path=path, weight=weight))
    if "search_radius" in model:
        search = _radius(model["search_radius"], dimension)
        if search is None or min(search) < 0:
            errors.append(tr("{path}.search_radius должен задавать {dimension} неотрицательных радиусов.",
                             "{path}.search_radius must specify {dimension} nonnegative radii.", path=path, dimension=dimension))
    if model.get("influence", "polynomial") not in INFLUENCES:
        errors.append(tr("{path}.influence должен быть выбран из {choices}.",
                         "{path}.influence must be one of {choices}.", path=path, choices=", ".join(INFLUENCES)))
    if dimension == 2:
        if model.get("distance", "lp") not in ("lp", "ellipse_with_rotation"):
            errors.append(tr("{path}.distance должен быть lp или ellipse_with_rotation.",
                             "{path}.distance must be lp or ellipse_with_rotation.", path=path))
        for key in ("n", "p", "q"):
            if key in model:
                value = model[key]
                if value not in ("inf", "infinity") and not (_number(value) and value > 0):
                    errors.append(tr("{path}.{key} должен быть положительным числом или inf.",
                                     "{path}.{key} must be a positive number or inf.", path=path, key=key))
    return errors


def _validate_boundary(value: Any, dimension: int, physics: str, path: str) -> list[str]:
    if dimension == 2 and physics == "mechanical":
        if not isinstance(value, list) or len(value) != 2:
            return [tr("{path} должен содержать два компонента ГУ.",
                       "{path} must contain two boundary condition components.", path=path)]
        errors = []
        for axis, condition in zip(("X", "Y"), value):
            if condition is None:
                continue
            if (not isinstance(condition, dict)
                or len({"pressure", "displacement"}.intersection(condition)) != 1
                or not _coefficient(condition.get("pressure", condition.get("displacement")), dimension)):
                errors.append(tr("{path}, {axis} · задай нагрузку или перемещение числом или формулой от двух координат. "
                                 "Свободный компонент оставь пустым.",
                                 "{path}, {axis} · Enter traction or displacement as a number or a two-coordinate "
                                 "expression. Leave a free component blank.",
                                 path=path, axis=axis))
        return errors
    if (not isinstance(value, dict) or value.get("kind") == "none"
        or value.get("kind") not in boundary_kinds(dimension, physics)):
        return [tr("{path} · выбери тип граничного условия.", "{path} · Select a boundary condition type.", path=path)]
    fields = boundary_fields(dimension, physics, value["kind"])
    errors = []
    for field in fields:
        if field.key not in value and not field.required:
            continue
        if not _field_value_valid(field, value.get(field.key), dimension):
            errors.append(tr("{path}.{key} · укажи {label}.", "{path}.{key} · Enter {label}.",
                             path=path, key=field.key, label=field.label.lower()))
    for name in ("emissivity", "heat_transfer", "stiffness"):
        coefficient = value.get(name)
        if _number(coefficient) and coefficient < 0:
            errors.append(tr("{path}.{name} · недопустимый коэффициент.",
                             "{path}.{name} · Invalid coefficient.", path=path, name=name))
    if value["kind"] == "combined":
        dependency = ("temperature", "heat_transfer") if physics == "thermal" else ("displacement", "stiffness")
        if dependency[1] in value and dependency[0] not in value:
            errors.append(tr("{path}.{first} требуется вместе с {second}.",
                             "{path}.{first} is required with {second}.", path=path, first=dependency[0], second=dependency[1]))
    return errors


def _validate_material(value: Any, dimension: int, problem: str, analysis: str, path: str) -> list[str]:
    if not isinstance(value, dict) or not isinstance(value.get("physical"), dict):
        return [tr("{path} · назначь материал.", "{path} · Assign a material.", path=path)]
    physical = value["physical"]
    errors = []
    for field in material_fields(dimension, problem, analysis):
        item = physical.get(field.key)
        if field.key not in physical and not field.required:
            continue
        # The expansion reader accepts a scalar only as a JSON number. Its
        # tensor components use the usual spatial coefficient parser.
        valid = (_number(item) if field.key == "thermal_expansion"
                 else _field_value_valid(field, item, dimension))
        if dimension == 2 and isinstance(item, list):
            if field.key in ("conductivity", "thermal_expansion"):
                valid = len(item) in (2, 3) and all(_coefficient(x, dimension) for x in item)
            elif field.key in ("young_modulus", "poissons_ratio"):
                valid = len(item) == 2 and all(x is None or _coefficient(x, dimension) for x in item)
        if not valid:
            errors.append(tr("{path}.physical.{key} · укажи {label}.", "{path}.physical.{key} · Enter {label}.",
                             path=path, key=field.key, label=field.label.lower()))
        if _number(item) and field.key in ("conductivity", "capacity", "density", "young_modulus", "youngs_modulus",
                                             "shear_modulus") and item <= 0:
            errors.append(tr("{path}.physical.{key} должен быть положительным.",
                             "{path}.physical.{key} must be positive.", path=path, key=field.key))
        if _number(item) and field.key == "relaxation_time" and item < 0:
            errors.append(tr("{path}.physical.relaxation_time должен быть неотрицательным.",
                             "{path}.physical.relaxation_time must be nonnegative.", path=path))
    if dimension == 2 and problem in ("mechanical", "thermomechanical"):
        young = physical.get("young_modulus")
        poisson = physical.get("poissons_ratio")
        has_pairs = isinstance(young, list) or isinstance(poisson, list)
        if "angle" in physical and "shear_modulus" not in physical:
            errors.append(tr("{path}.physical.shear_modulus требуется для повёрнутого материала.",
                             "{path}.physical.shear_modulus is required for a rotated material.", path=path))
        if has_pairs:
            if "shear_modulus" not in physical:
                errors.append(tr("{path}.physical.shear_modulus требуется для ортотропного материала.",
                                 "{path}.physical.shear_modulus is required for an orthotropic material.", path=path))
            if not isinstance(young, list) or not isinstance(poisson, list):
                errors.append(tr("{path} · для ортотропии нужны пары модуля Юнга и коэффициента Пуассона.",
                                 "{path} · Orthotropy requires pairs for Young’s modulus and Poisson’s ratio.", path=path))
            elif (young + poisson).count(None) != 1:
                errors.append(tr("{path} · оставь ровно одну из четырёх упругих констант как null.",
                                 "{path} · Set exactly one of the four elastic constants to null.", path=path))
        elif "shear_modulus" in physical and (isinstance(young, str) or isinstance(poisson, str)):
            errors.append(tr("{path} · при заданном модуле сдвига формулы для модуля Юнга и коэффициента Пуассона "
                             "допустимы только в парах.",
                             "{path} · With shear modulus set, formulas for Young’s modulus and Poisson’s ratio are "
                             "accepted only in pairs.", path=path))
    for key in ("model", "thermal_model", "mechanical_model"):
        if key in value:
            errors.extend(_validate_nonlocal(value[key], dimension, f"{path}.{key}"))
    return errors


def _validate_time(time: Any) -> list[str]:
    if not isinstance(time, dict):
        return [tr("Заполни настройки времени.", "Enter the time settings.")]
    errors = []
    step = time.get("time_step")
    if not _number(step) or step <= 0:
        errors.append(tr("time.time_step должен быть положительным.", "time.time_step must be positive."))
    for key, default in (("steps_count", None), ("save_frequency", 1)):
        value = time.get(key, default)
        if not _integer(value) or value < 1:
            errors.append(tr("time.{key} должен быть положительным целым числом.",
                             "time.{key} must be a positive integer.", key=key))
    if "initial_time" in time and not _number(time["initial_time"]):
        errors.append(tr("time.initial_time должен быть числом.", "time.initial_time must be a number."))
    return errors


def _validate_frequency(frequency: Any) -> list[str]:
    if not isinstance(frequency, dict):
        return [tr("Заполни настройки частот.", "Enter the frequency settings.")]
    keys = ("min_value", "max_value", "number_of_points")
    if all(key in frequency for key in keys):
        lower, upper, count = (frequency[key] for key in keys)
        if (frequency.get("units") in FREQUENCY_UNITS and _number(lower) and _number(upper)
            and 0 <= lower <= upper and _integer(count) and count >= 1):
            return []
        return [tr("frequency · укажи единицу, корректный интервал и положительное число его делений.",
                   "frequency · Enter the units, a valid interval, and a positive number of divisions.")]
    values = frequency.get("range")
    if isinstance(values, list) and values and all(_number(x) and x >= 0 for x in values):
        return []
    return [tr("frequency.range должен содержать список неотрицательных частот, Гц.",
               "frequency.range must contain a list of nonnegative frequencies in Hz.")]


def validate_config_sections(
    config: Mapping[str, Any], *, region_names: Iterable[str] | None = None,
    boundary_names: Iterable[str] | None = None,
) -> dict[str, list[str]]:
    config = _normalize_config(config)
    task = config.get("task", {})
    if not isinstance(task, dict):
        return {"task": [tr("Заполни параметры задачи.", "Enter the analysis settings.")]}
    dimension, problem, analysis = (task.get(key) for key in ("dimension", "problem", "analysis_type"))
    if not _integer(dimension) or (dimension, problem, analysis) not in [mode[:3] for mode in MODES]:
        return {"task": [tr("Выбери поддерживаемые размерность, физику и режим расчёта.",
                            "Select a supported dimension, physics, and analysis type.")]}
    sections: dict[str, list[str]] = {"mesh": [], "materials": []}
    mesh_errors = sections["mesh"]
    errors = sections["materials"]
    mesh = config.get("mesh", {})
    materials = config.get("materials")
    if dimension == 1:
        if not isinstance(materials, list) or not materials:
            mesh_errors.append(tr("Добавь хотя бы один сегмент 1D.", "Add at least one 1D segment."))
        else:
            for index, value in enumerate(materials):
                path = f"materials[{index}]"
                segment = value if isinstance(value, dict) else {}
                length, elements = segment.get("length"), segment.get("elements_count")
                if not _number(length) or length <= 0:
                    mesh_errors.append(tr("{path}.length должен быть положительным.", "{path}.length must be positive.", path=path))
                if not _integer(elements) or elements < 1:
                    mesh_errors.append(tr("{path}.elements_count должен быть положительным целым числом.",
                                          "{path}.elements_count must be a positive integer.", path=path))
                errors.extend(_validate_material(value, dimension, problem, analysis, path))
        if not isinstance(mesh, dict):
            mesh_errors.append(tr("mesh должен быть объектом.", "mesh must be an object."))
        else:
            for key in ("element_order", "quadrature_order"):
                if key in mesh and not (mesh[key] in ORDERS or _integer(mesh[key]) and 1 <= mesh[key] <= 5):
                    mesh_errors.append(tr("mesh.{key} должен задавать порядок от 1 до 5.",
                                          "mesh.{key} must specify an order from 1 to 5.", key=key))
    else:
        mesh_path = mesh.get("path") if isinstance(mesh, dict) else None
        if not isinstance(mesh_path, str) or Path(mesh_path).suffix.lower() != ".su2":
            mesh_errors.append(tr("Для 2D нужна расчётная сетка в формате .su2.", "A 2D analysis requires a .su2 solver mesh."))
        if not isinstance(materials, dict) or not materials:
            errors.append(tr("Назначь материалы для областей сетки.", "Assign materials to the mesh regions."))
        else:
            if region_names is not None:
                for name in region_names:
                    if name not in materials:
                        errors.append(tr("Область «{name}» без материала.",
                                         "Region “{name}” has no material.", name=name))
            for name, value in materials.items():
                errors.extend(_validate_material(value, dimension, problem, analysis, f"materials.{name}"))
    known_boundaries = None if boundary_names is None else set(boundary_names)
    for physics in _physics(problem):
        section = boundary_section(problem, physics)
        errors = sections[section] = []
        boundaries = config.get(section)
        if not isinstance(boundaries, dict):
            errors.append(tr("{section} · задай граничные условия.", "{section} · Enter boundary conditions.", section=section))
            continue
        if dimension == 1:
            for name in ("left", "right"):
                if name not in boundaries:
                    errors.append(tr("{section}.{name} · задай граничное условие.",
                                     "{section}.{name} · Enter a boundary condition.", section=section, name=name))
        for name, value in boundaries.items():
            if dimension == 2 and known_boundaries is not None and name not in known_boundaries:
                errors.append(tr("{section}.{name} · такая граница отсутствует на сетке.",
                                 "{section}.{name} · This boundary does not exist on the mesh.", section=section, name=name))
            errors.extend(_validate_boundary(value, dimension, physics, f"{section}.{name}"))
    if analysis == "time_dependent":
        sections["time"] = _validate_time(config.get("time"))
    if analysis == "time_harmonic":
        sections["frequency"] = _validate_frequency(config.get("frequency"))
    errors = sections["auxiliary"] = []
    auxiliary = config.get("auxiliary", {})
    if not isinstance(auxiliary, dict):
        errors.append(tr("auxiliary должен быть объектом.", "auxiliary must be an object."))
    else:
        for field in auxiliary_fields(dimension, problem, analysis):
            if field.key in auxiliary:
                if not _field_value_valid(field, auxiliary[field.key], dimension):
                    errors.append(tr("auxiliary.{key} · неверное значение.", "auxiliary.{key} · Invalid value.", key=field.key))
    return sections


def validate_config(
    config: Mapping[str, Any], *, region_names: Iterable[str] | None = None,
    boundary_names: Iterable[str] | None = None,
) -> list[str]:
    sections = validate_config_sections(config, region_names=region_names, boundary_names=boundary_names)
    return [error for errors in sections.values() for error in errors]


def build_config(
    config: Mapping[str, Any], *, mesh_path: str | Path | None = None,
    save_folder: str | Path | None = None, region_names: Iterable[str] | None = None,
    boundary_names: Iterable[str] | None = None,
) -> dict[str, Any]:
    result = _normalize_config(config)
    if mesh_path is not None:
        mesh = result.setdefault("mesh", {})
        if not isinstance(mesh, dict):
            raise ValueError(tr("mesh должен быть объектом.", "mesh must be an object."))
        mesh["path"] = str(mesh_path)
    errors = validate_config(result, region_names=region_names, boundary_names=boundary_names)
    if errors:
        raise ValueError("\n".join(errors))
    save = result.setdefault("save", {})
    if not isinstance(save, dict):
        raise ValueError(tr("save должен быть объектом.", "save must be an object."))
    if save_folder is not None:
        save["folder"] = str(save_folder)
    save.setdefault("folder", "results")
    save.setdefault("csv", "solution")
    if result["task"]["dimension"] == 2:
        save.setdefault("vtk", "solution")
    json.dumps(result, allow_nan=False)
    return result


@dataclass(frozen=True)
class StudyJob:
    label: str
    config: dict[str, Any]
    parameters: dict[str, Any]


_STUDY_ALIASES = {"p1": "local_weight", "phi": "influence"}
_RADIUS_AXES = {"r1": ("nonlocal_radius", 0), "r2": ("nonlocal_radius", 1),
                "search_r1": ("search_radius", 0), "search_r2": ("search_radius", 1)}
_STUDY_AXES = set(_RADIUS_AXES) | {"local_weight", "influence", "nonlocal_radius", "search_radius", "n", "p", "q"}


def build_study(
    config: Mapping[str, Any], region: int | str, axes: Mapping[str, Sequence[Any]], *,
    physics: str | None = None, max_runs: int = 1000,
) -> list[StudyJob]:
    base = _normalize_config(config)
    task = base.get("task", {})
    dimension, problem = task.get("dimension"), task.get("problem")
    if dimension not in (1, 2):
        raise ValueError(tr("Серия расчётов поддерживает 1D и 2D постановки.", "Parameter studies support 1D and 2D analyses."))
    if problem == "thermomechanical" and physics not in _physics(problem):
        raise ValueError(tr("Выбери физику для изменения параметров модели.", "Select the physics to vary in this study."))
    if problem != "thermomechanical":
        physics = problem
    try:
        material = base["materials"][region]
    except (KeyError, IndexError, TypeError):
        raise ValueError(tr("Область «{region}» отсутствует в постановке.",
                            "Region “{region}” does not exist in the project.", region=region)) from None
    if not isinstance(material, dict) or dimension == 1 and (not _integer(region) or region < 0):
        raise ValueError(tr("Некорректная область «{region}».", "Invalid region “{region}”.", region=region))

    active: dict[str, Sequence[Any]] = {}
    for name, values in axes.items():
        key = _STUDY_ALIASES.get(name, name)
        if (key not in _STUDY_AXES or key in active or isinstance(values, (str, bytes))
            or not isinstance(values, Sequence)):
            raise ValueError(tr("Недопустимая ось серии «{name}».", "Invalid study parameter “{name}”.", name=name))
        if not values:
            continue
        if dimension == 1 and key in ("r2", "search_r2", "n", "p", "q"):
            raise ValueError(tr("Параметр {name} доступен только для 2D.", "Parameter {name} is available only for 2D.", name=name))
        active[key] = values
    if not active:
        raise ValueError(tr("Задай значения хотя бы одного параметра серии.", "Enter values for at least one study parameter."))
    for key in ("nonlocal_radius", "search_radius"):
        if key in active and any(axis in active and target == key for axis, (target, _) in _RADIUS_AXES.items()):
            raise ValueError(tr("Задай либо {key}, либо его компоненты.", "Specify either {key} or its components.", key=key))
    count = prod(len(values) for values in active.values())
    if count > max_runs:
        raise ValueError(tr("В серии {count} вариантов. Предел — {max_runs}.",
                            "The study has {count} variants. The limit is {max_runs}.", count=count, max_runs=max_runs))

    specific = f"{physics}_model"
    model_key = specific if problem == "thermomechanical" or specific in material else "model"
    initial_model = material.get(model_key, material.get("model", {"local_weight": 1, "nonlocal_radius": 0}))
    if not isinstance(initial_model, dict):
        raise ValueError(tr("Модель области должна быть объектом.", "The region model must be an object."))
    jobs = []
    for index, combination in enumerate(product(*active.values()), start=1):
        parameters = dict(zip(active, combination))
        variant = deepcopy(base)
        model = deepcopy(initial_model)
        for key, value in parameters.items():
            if key not in _RADIUS_AXES:
                model[key] = deepcopy(value)
        for key, (target, component) in _RADIUS_AXES.items():
            if key in parameters:
                default = model["nonlocal_radius"] if target == "search_radius" else 0
                radii = _radius(model.get(target, default), dimension)
                if radii is None:
                    raise ValueError(tr("Некорректный базовый {target}.", "Invalid base {target}.", target=target))
                radii[component] = parameters[key]
                model[target] = radii[0] if dimension == 1 else radii
        details = ", ".join(f"{name}={format_value(value)}" for name, value in parameters.items())
        errors = _validate_nonlocal(model, dimension, model_key)
        if errors:
            raise ValueError(tr("Вариант {index} ({details})", "Variant {index} ({details})",
                                index=index, details=details) + "\n" + "\n".join(errors))
        variant["materials"][region][model_key] = model
        jobs.append(StudyJob(f"{index:03d} · {details}", variant, parameters))
    return jobs
