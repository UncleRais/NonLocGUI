"""Read-only bundled materials and a separate editable catalogue for each user."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from nonlocgui.paths import RESOURCES


def _fuzzy_score(query: str, name: str) -> int:
    """Higher = better match. 0 = no match."""
    if not query:
        return 1
    q, n = query.lower(), name.lower()
    if q in n:
        return 100 - n.index(q)
    qi = 0
    for ch in n:
        if qi < len(q) and ch == q[qi]:
            qi += 1
    return max(1, 50 - len(n)) if qi == len(q) else 0


def material_profile_directory() -> Path:
    if sys.platform == "win32":
        configured = os.environ.get("APPDATA")
        default = Path.home() / "AppData" / "Roaming"
    else:
        configured = os.environ.get("XDG_DATA_HOME")
        default = Path.home() / ".local" / "share"
    base = Path(configured) if configured and Path(configured).is_absolute() else default
    return base / "NonLocFEM" / "NonLocFEM GUI"


def _read_catalog(path: Path) -> dict[str, dict]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or any(not isinstance(entry, dict) for entry in data.values()):
        raise ValueError(f"Invalid materials catalogue in {path}.")
    return data


@contextmanager
def _lock_catalog(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    # The OS releases this lock when the handle closes, including after a crash.
    with path.with_suffix(".lock").open("a+b") as lock:
        if sys.platform == "win32":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _write_catalog(path: Path, entries: dict[str, dict]) -> None:
    contents = json.dumps(entries, ensure_ascii=False, indent=4, allow_nan=False) + "\n"
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    # One exclusive creation attempt avoids tempfile's retries on a protected Windows directory.
    stream = temporary.open("x", encoding="utf-8", newline="\n")
    try:
        with stream:
            stream.write(contents)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class MaterialCatalog:
    @classmethod
    def default(cls) -> MaterialCatalog:
        """Use the installed reference data and the existing per-user material profile."""
        profile = material_profile_directory()
        return cls(RESOURCES / "materials_db.json", profile / "personal_materials.json",
                   legacy_path=profile / "materials_db.json")

    def __init__(self, bundled_path: Path, personal_path: Path, *, legacy_path: Path | None = None) -> None:
        if personal_path.resolve() == bundled_path.resolve():
            raise ValueError("Bundled and personal catalogues must use separate files.")
        self._path = personal_path
        self._legacy_path = legacy_path
        try:
            self._bundled = _read_catalog(bundled_path)
        except FileNotFoundError:
            self._bundled = {}
        try:
            _, migrate = self._read_personal()
            if migrate:
                with _lock_catalog(self._path):
                    entries, migrate = self._read_personal()
                    if migrate:
                        _write_catalog(self._path, entries)
        except (OSError, ValueError):
            # Readable entries remain selectable even when the profile cannot be migrated.
            pass

    def _read_personal(self) -> tuple[dict[str, dict], bool]:
        try:
            entries = _read_catalog(self._path)
        except FileNotFoundError:
            if self._legacy_path is None:
                return {}, False
            try:
                entries = _read_catalog(self._legacy_path)
            except (OSError, ValueError):
                return {}, False
            entries = {name: entry for name, entry in entries.items() if entry != self._bundled.get(name)}
            return self._separate_names(entries), True
        return self._separate_names(entries), False

    def _separate_names(self, entries: dict[str, dict]) -> dict[str, dict]:
        reserved = {name.casefold() for name in (*self._bundled, *entries)}
        occupied = {name.casefold() for name in self._bundled}
        personal = {}
        for name, entry in entries.items():
            if name.casefold() in occupied:
                base = f"{name} (personal)"
                name = base
                number = 2
                while name.casefold() in reserved:
                    name = f"{base} {number}"
                    number += 1
                reserved.add(name.casefold())
            personal[name] = entry
            occupied.add(name.casefold())
        return personal

    def _personal_snapshot(self) -> dict[str, dict]:
        try:
            return self._read_personal()[0]
        except (OSError, ValueError):
            return {}

    def is_builtin(self, name: str) -> bool:
        return name in self._bundled

    def all_names(self) -> list[str]:
        return sorted((*self._bundled, *self._personal_snapshot()))

    def get(self, name: str) -> dict | None:
        if self.is_builtin(name):
            return deepcopy(self._bundled[name])
        return self._personal_snapshot().get(name)

    def search(self, query: str) -> list[str]:
        scored = [(name, _fuzzy_score(query, name)) for name in self.all_names()]
        return [name for name, score in sorted(scored, key=lambda match: -match[1]) if score > 0]

    def save_personal(self, name: str, data: dict, *, previous_name: str | None = None) -> str:
        name = name.strip()
        if not name:
            raise ValueError("Enter a material name.")
        with _lock_catalog(self._path):
            entries, _ = self._read_personal()
            if previous_name is not None and previous_name not in entries:
                raise ValueError(f'No personal material named "{previous_name}".')
            if any(existing != previous_name and existing.casefold() == name.casefold()
                   for existing in (*self._bundled, *entries)):
                raise ValueError(f'A material named "{name}" already exists.')
            if previous_name is not None:
                del entries[previous_name]
            entries[name] = {key: value for key, value in data.items() if value is not None}
            _write_catalog(self._path, entries)
        return name

    def delete_personal(self, name: str) -> None:
        with _lock_catalog(self._path):
            entries, _ = self._read_personal()
            if name not in entries:
                raise ValueError(f'No personal material named "{name}".')
            del entries[name]
            _write_catalog(self._path, entries)
