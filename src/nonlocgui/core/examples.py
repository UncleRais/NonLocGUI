"""Inspect the bundled example projects without importing Qt."""

from dataclasses import dataclass
import json
from pathlib import Path

from nonlocgui.i18n import tr
from nonlocgui.paths import RESOURCES


@dataclass(frozen=True)
class Example:
    directory: Path
    name: tuple[str, str]
    description: tuple[str, str]
    materials: tuple[tuple[str, str], ...]

    @property
    def title(self):
        return tr(*self.name)


def load_examples(root: str | Path | None = None) -> tuple[Example, ...]:
    """Return read-only example locations. Copy a case before solving it in a script."""
    root = RESOURCES / "examples" if root is None else Path(root)
    entries = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    return tuple(Example(root / item["folder"], tuple(item["title"]), tuple(item["description"]),
                         tuple(tuple(row) for row in item["materials"])) for item in entries)
