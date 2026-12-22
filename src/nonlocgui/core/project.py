"""Restore a solver configuration and discover its saved runs without Qt."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from nonlocgui.core.model import MODES, load_config
from nonlocgui.geometry.mesh import Mesh2D, load_mesh
from nonlocgui.i18n import tr
from nonlocgui.postprocessing.results import frames


@dataclass(frozen=True)
class SavedRun:
    folder: Path
    label: str
    config: dict[str, Any]


@dataclass(frozen=True)
class Project:
    config: dict[str, Any]
    mesh: Mesh2D | None
    jobs: tuple[SavedRun, ...]
    selected_folder: Path | None
    study: bool = False


_SECTIONS = ("materials", "boundaries", "thermal_boundaries", "mechanical_boundaries")


def _object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(tr("Файл {path} должен содержать объект JSON.", "File {path} must contain a JSON object.", path=path))
    return value


def _run_metadata(path: Path) -> dict[str, Any]:
    try:
        return _object(path.with_name("run.json"))
    except (OSError, ValueError):
        return {}


def _run_label(path: Path) -> str | None:
    label = _run_metadata(path).get("label")
    return label if isinstance(label, str) and label.strip() else None


def _batch_members(folder: Path) -> list[Path]:
    # GUI run folders are numbered and carry metadata. Avoid mixing adjacent projects.
    return sorted(
        (path for path in folder.glob("*/config.json")
         if path.is_file() and _is_numbered_run(path)),
        key=lambda path: int(path.parent.name),
    )


def _is_numbered_run(path: Path) -> bool:
    name = path.parent.name
    return path.name == "config.json" and name.isascii() and name.isdecimal() and _run_label(path) is not None


def _is_study(path: Path, batch: list[Path]) -> bool:
    if not batch:
        return False
    metadata = _run_metadata(path)
    study = metadata.get("study")
    if isinstance(study, bool):
        return study
    # Older GUI releases named study variants with a numeric prefix and an assignment list.
    label = metadata.get("label")
    index, separator, parameters = (label if isinstance(label, str) else "").partition(" · ")
    return len(batch) > 1 or bool(separator and index.isdecimal() and "=" in parameters)


def _editable_config(path: Path) -> dict[str, Any]:
    config = load_config(path)
    task = config.get("task", {})
    mode = tuple(task.get(key) for key in ("dimension", "problem", "analysis_type")) if isinstance(task, dict) else ()
    if not mode or type(mode[0]) is not int or mode not in [entry[:3] for entry in MODES]:
        raise ValueError(tr("Постановка использует неподдерживаемый режим расчёта.", "The project uses an unsupported analysis mode."))

    dimension = mode[0]
    materials = config.get("materials")
    if dimension == 1 and (not isinstance(materials, list) or any(not isinstance(item, dict) for item in materials)):
        raise ValueError(tr("materials должен быть списком объектов для 1D.", "materials must be a list of objects for 1D."))
    if dimension == 2 and not isinstance(materials, dict):
        raise ValueError(tr("materials должен быть объектом для 2D.", "materials must be an object for 2D."))
    for section in (*_SECTIONS[1:], "mesh", "save", "time", "frequency", "auxiliary"):
        if section in config and not isinstance(config[section], dict):
            raise ValueError(tr("Поле {section} должно быть объектом.", "The {section} field must be an object.", section=section))
    mesh = config.get("mesh", {})
    if dimension == 1 and any(type(mesh.get(key, 1)) not in (str, int) for key in ("element_order", "quadrature_order")):
        raise ValueError(tr("Порядок сетки должен быть числом или названием.", "The mesh order must be a number or name."))
    if dimension == 2 and not isinstance(mesh.get("path", ""), str):
        raise ValueError(tr("Путь mesh.path должен быть строкой.", "The mesh.path value must be a string."))
    save = config.get("save", {})
    for field in ("folder", "csv", "vtk", "config"):
        if field in save and not isinstance(save[field], str):
            raise ValueError(tr("Поле save.{field} должно быть строкой.", "The save.{field} field must be a string.", field=field))
    return config


def _saved_run(path: Path, config: dict[str, Any], standalone: bool) -> SavedRun | None:
    save = config.get("save", {})
    try:
        if not frames(path.parent, config):
            is_dump = path.name == f"{save.get('config', 'config')}.json"
            if not (standalone or is_dump):
                return None
            # A CLI dump can be in its output folder while still recording the original relative path.
            config = {**config, "save": {**save, "folder": "."}}
            if not frames(path.parent, config):
                return None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    return SavedRun(path.parent, _run_label(path) or (path.parent.name if path.name == "config.json" else path.stem), config)


def _mesh_for(path: Path, config: dict[str, Any]) -> Mesh2D | None:
    mesh_reference = config.get("mesh", {}).get("path")
    if config["task"]["dimension"] == 1 or not mesh_reference:
        return None
    reference = Path(mesh_reference).expanduser()
    mesh_path = path.parent / reference
    if not reference.is_absolute() and not mesh_path.is_file():
        save = config.get("save", {})
        output = Path(save.get("folder", "."))
        if (path.name == f"{save.get('config', 'config')}.json" and not output.is_absolute()
                and 0 < len(output.parts) <= len(path.parent.parents) and ".." not in output.parts):
            origin = path.parent.parents[len(output.parts) - 1]
            if origin / output == path.parent and (origin / reference).is_file():
                mesh_path = origin / reference
                config["mesh"]["path"] = str(mesh_path.resolve())
    mesh = load_mesh(mesh_path)
    groups = set(mesh.regions) | set(mesh.boundaries)
    original_labels = list(mesh.labels.items())
    labels = mesh_path.with_suffix(".labels.json")
    if labels.is_file():
        for name, label in _object(labels).items():
            if name in groups:
                if not isinstance(label, str):
                    raise ValueError(tr("Названия групп сетки должны быть строками.", "Mesh group labels must be strings."))
                mesh.labels[name] = label

    regions = set(mesh.regions)
    if sum(map(len, mesh.regions.values())) < len(mesh.cells):
        regions.add("DEFAULT")
    for section in _SECTIONS:
        if section not in config:
            continue
        names = regions if section == "materials" else mesh.boundaries.keys()
        by_label = defaultdict(set)
        for name, label in [*original_labels, *mesh.labels.items()]:
            if name in names and label not in names:
                by_label[label].add(name)
        mapped = {}
        for name, value in config[section].items():
            options = by_label.get(name, ())
            key = next(iter(options)) if len(options) == 1 else name
            if key in mapped:
                raise ValueError(tr("Группа {name} задана дважды в {section}.", "Group {name} is specified twice in {section}.", name=key, section=section))
            mapped[key] = value
        config[section] = mapped
    return mesh


def _directory_config(folder: Path) -> Path:
    primary = folder / "config.json"
    if primary.is_file():
        return primary
    configs = []
    for candidate in sorted(folder.glob("*.json")):
        try:
            if "task" in _object(candidate):
                configs.append(candidate)
        except (OSError, ValueError):
            continue
    if len(configs) == 1:
        return configs[0]
    raise ValueError(tr("Выберите JSON постановки в папке {path}.", "Select the project JSON in {path}.", path=folder))


def load_project(path: str | Path) -> Project:
    path = Path(path).expanduser().resolve(strict=True)
    directory = path.is_dir()
    batch = _batch_members(path) if directory and not (path / "config.json").is_file() else []
    selected = (None if batch else _directory_config(path)) if directory else path
    if selected is not None and _is_numbered_run(selected):
        batch = _batch_members(selected.parent.parent)

    jobs = []
    configs = {}
    candidates = batch if batch else [selected]
    for candidate in candidates:
        try:
            candidate_config = _editable_config(candidate)
            configs[candidate] = candidate_config
            job = _saved_run(candidate, candidate_config, directory and not batch)
            if job is not None:
                jobs.append(job)
        except (OSError, ValueError):
            if candidate == selected:
                raise

    if not configs:
        raise ValueError(tr("В серии нет читаемых постановок.", "No readable project configurations in the study."))
    if selected is None:
        # Opening a batch restores the last result, like a fresh queue does.
        selected = jobs[-1].folder / "config.json" if jobs else next(iter(configs))
    config = deepcopy(configs[selected])
    selected_folder = next((job.folder for job in jobs if job.folder == selected.parent), None)
    try:
        mesh = _mesh_for(selected, config)
    except FileNotFoundError:
        if selected_folder is None:
            raise
        # A saved VTK still carries topology when the input mesh has been moved.
        mesh = None
    return Project(config, mesh, tuple(jobs), selected_folder, _is_study(selected, batch))
