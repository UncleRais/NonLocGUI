"""Read the CSV and legacy ASCII VTK files written by NonLocFEM."""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

from nonlocgui.i18n import tr


@dataclass(frozen=True)
class Frame:
    index: int
    label: str
    path: Path


@dataclass
class Result:
    points: list[tuple[float, float]]
    cells: list[tuple[int, ...]]
    fields: dict[str, list[float]]


def triangles(cell: tuple[int, ...]):
    """Triangulate a 2D VTK cell in node order, including midside nodes."""
    splits = {
        3: ((0, 1, 2),),
        4: ((0, 1, 2), (0, 2, 3)),
        6: ((0, 3, 5), (3, 1, 4), (5, 4, 2), (3, 4, 5)),
        8: ((0, 4, 7), (4, 1, 5), (5, 2, 6), (7, 6, 3), (4, 5, 6), (4, 6, 7)),
        9: ((0, 4, 8), (4, 1, 8), (1, 5, 8), (5, 2, 8), (2, 6, 8), (6, 3, 8), (3, 7, 8), (7, 0, 8)),
    }
    return [(cell[a], cell[b], cell[c]) for a, b, c in splits[len(cell)]]


def frames(directory: Path, config: dict) -> list[Frame]:
    task = config["task"]
    dim = task["dimension"]
    analysis = task["analysis_type"]
    extension = "csv" if dim == 1 else "vtk"
    save = config.get("save", {})
    name = save.get(extension, "solution")
    directory = directory / save.get("folder", ".")
    result = []
    for path in directory.glob(f"*.{extension}"):
        stem = path.stem
        if analysis == "stationary":
            if stem == name:
                result.append(Frame(0, tr("Стационарное решение", "Stationary solution"), path))
            continue
        if analysis == "time_harmonic":
            prefix = name + "_"
            index = stem[len(prefix):] if stem.startswith(prefix) else ""
        else:
            suffix = name if dim == 1 else "_" + name
            index = stem[:-len(suffix)] if stem.endswith(suffix) else ""
        if not index.isascii() or not index.isdigit():
            continue
        step = int(index)
        if analysis == "time_harmonic":
            frequency = config.get("frequency", {})
            sequence = frequency.get("range")
            if all(key in frequency for key in ("min_value", "max_value", "number_of_points")) and frequency["number_of_points"] > 0:
                start = frequency["min_value"]
                end = frequency["max_value"]
                value = start + step * (end - start) / frequency["number_of_points"]
                label = f"{value:g} {frequency['units']}"
            elif sequence is not None and step < len(sequence):
                label = f"{sequence[step]:g} Hz"
            else:
                label = tr("Частота {number}", "Frequency {number}", number=step + 1)
        else:
            time = config["time"]
            initial_time = time.get("initial_time", 0) if dim == 2 else 0
            value = initial_time + step * time["time_step"]
            label = tr("Шаг {step} · t = {value:g} с", "Step {step} · t = {value:g} s", step=step, value=value)
        result.append(Frame(step, label, path))
    return sorted(result, key=lambda frame: frame.index)


def read_result(path: Path) -> Result:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            if not reader.fieldnames or "x" not in reader.fieldnames:
                raise ValueError(tr("В CSV нет координаты x.", "The CSV does not contain coordinate x."))
            fields = {name: [] for name in reader.fieldnames if name != "x"}
            points = []
            for row in reader:
                points.append((float(row["x"]), 0.0))
                for name, values in fields.items():
                    values.append(float(row[name]))
        return Result(points, [], fields)
    return _read_vtk(path)


def result_ranges(paths):
    """Merge finite ranges from readable saved frames without keeping them in memory."""
    ranges = {}
    for path in paths:
        try:
            result = read_result(path)
        except (OSError, ValueError, TypeError, csv.Error, StopIteration):
            # A bad frame should report its error only when selected for display.
            continue
        columns = {"x": (point[0] for point in result.points), **result.fields}
        for name, values in columns.items():
            low, high = ranges.get(name, (math.inf, -math.inf))
            for value in values:
                if math.isfinite(value):
                    low, high = min(low, value), max(high, value)
            if low <= high:
                ranges[name] = low, high
    return ranges


def axis_range(automatic, overrides, *, padding=0.0):
    """Apply either explicit bound independently over the automatic frame range."""
    auto_low, auto_high = automatic
    manual_low, manual_high = overrides
    if auto_low == auto_high:
        margin = (abs(auto_low) * 0.05 or 1.0) if padding else 1.0
    else:
        margin = (auto_high - auto_low) * padding
    low = auto_low - margin if manual_low is None else manual_low
    high = auto_high + margin if manual_high is None else manual_high
    if low >= high:
        if manual_low is None:
            low = high - (abs(high) * 0.05 or 1.0)
        elif manual_high is None:
            high = low + (abs(low) * 0.05 or 1.0)
        else:
            raise ValueError(tr("Минимум должен быть меньше максимума.", "The minimum must be less than the maximum."))
    return low, high


def color_range(automatic, overrides):
    """Use exact map limits, preserving a constant range in automatic mode."""
    if overrides == (None, None):
        return automatic
    low, high = (default if explicit is None else explicit for default, explicit in zip(automatic, overrides))
    return (low, high) if low < high else axis_range(automatic, overrides)


def _read_vtk(path: Path) -> Result:
    with path.open(encoding="ascii") as source:
        header = [source.readline().strip() for _ in range(4)]
        if header[2:] != ["ASCII", "DATASET UNSTRUCTURED_GRID"]:
            raise ValueError(tr("Ожидается текстовый VTK UNSTRUCTURED_GRID.", "Expected an ASCII VTK UNSTRUCTURED_GRID."))
        tokens = (token for line in source for token in line.split())
        if next(tokens, None) != "POINTS":
            raise ValueError(tr("В VTK отсутствуют узлы.", "The VTK does not contain points."))
        count = int(next(tokens))
        next(tokens)
        points = []
        for _ in range(count):
            x, y, _z = float(next(tokens)), float(next(tokens)), float(next(tokens))
            points.append((x, y))
        if next(tokens, None) != "CELLS":
            raise ValueError(tr("В VTK отсутствуют ячейки.", "The VTK does not contain cells."))
        cells_count = int(next(tokens))
        next(tokens)
        cells = []
        for _ in range(cells_count):
            cell = tuple(int(next(tokens)) for _ in range(int(next(tokens))))
            cells.append(cell)
        if next(tokens, None) != "CELL_TYPES" or int(next(tokens)) != cells_count:
            raise ValueError(tr("В VTK отсутствуют типы ячеек.", "The VTK does not contain cell types."))
        cell_types = [int(next(tokens)) for _ in range(cells_count)]
        sizes = {5: 3, 9: 4, 22: 6, 23: 8, 28: 9}
        if any(len(cell) != sizes.get(kind) for cell, kind in zip(cells, cell_types)):
            raise ValueError(tr("В VTK есть неподдерживаемый тип 2D-ячейки.", "The VTK contains an unsupported 2D cell type."))
        if next(tokens, None) != "POINT_DATA" or int(next(tokens)) != count:
            raise ValueError(tr("В VTK отсутствуют поля в узлах.", "The VTK does not contain nodal fields."))
        fields = {}
        for kind in tokens:
            name = next(tokens)
            next(tokens)
            if kind == "SCALARS":
                if next(tokens) != "1" or next(tokens) != "LOOKUP_TABLE":
                    raise ValueError(tr("Неподдерживаемое скалярное поле {name}.", "Unsupported scalar field {name}.", name=name))
                next(tokens)
                fields[name] = [float(next(tokens)) for _ in range(count)]
            elif kind == "VECTORS":
                x_values, y_values, magnitude = [], [], []
                for _ in range(count):
                    x, y, z = float(next(tokens)), float(next(tokens)), float(next(tokens))
                    x_values.append(x)
                    y_values.append(y)
                    magnitude.append(math.hypot(x, y, z))
                fields[f"{name}_x"], fields[f"{name}_y"], fields[f"{name}_magnitude"] = x_values, y_values, magnitude
            elif kind == "TENSORS":
                xx, yy, xy = [], [], []
                for _ in range(count):
                    tensor = [float(next(tokens)) for _ in range(9)]
                    xx.append(tensor[0])
                    yy.append(tensor[4])
                    xy.append(tensor[1])
                fields[f"{name}_xx"], fields[f"{name}_yy"], fields[f"{name}_xy"] = xx, yy, xy
            else:
                raise ValueError(tr("Неподдерживаемый тип поля VTK {kind}.", "Unsupported VTK field type {kind}.", kind=kind))
    return Result(points, cells, fields)


def profile(result: Result, field: str, start: tuple[float, float], end: tuple[float, float],
            samples: int = 160) -> tuple[list[float], list[float]]:
    """Sample nodal values on a segment. A gap outside the mesh stays a gap."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if not length:
        raise ValueError(tr("Укажите две разные точки сечения.", "Enter two distinct points for the section."))
    values = result.fields[field]
    xmin, xmax = sorted((start[0], end[0]))
    ymin, ymax = sorted((start[1], end[1]))
    candidates = []
    for cell in result.cells:
        points = [result.points[node] for node in cell]
        px, py = zip(*points)
        left, right, bottom, top = min(px), max(px), min(py), max(py)
        if left > xmax or right < xmin or bottom > ymax or top < ymin:
            continue
        candidates.append((left, right, bottom, top, triangles(cell)))
    distances, line = [], []
    for i in range(samples + 1):
        fraction = i / samples
        x, y = start[0] + dx * fraction, start[1] + dy * fraction
        value = math.nan
        for left, right, bottom, top, pieces in candidates:
            if not (left <= x <= right and bottom <= y <= top):
                continue
            for a, b, c in pieces:
                ax, ay = result.points[a]
                bx, by = result.points[b]
                cx, cy = result.points[c]
                determinant = (bx - ax) * (cy - ay) - (cx - ax) * (by - ay)
                if determinant == 0:
                    continue
                u = ((x - ax) * (cy - ay) - (y - ay) * (cx - ax)) / determinant
                v = ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / determinant
                if min(u, v, 1 - u - v) >= -1e-10:
                    value = (1 - u - v) * values[a] + u * values[b] + v * values[c]
                    break
            if math.isfinite(value):
                break
        distances.append(length * fraction)
        line.append(value)
    return distances, line
