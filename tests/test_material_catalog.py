import json
from pathlib import Path

import pytest

from nonlocgui.materials import material_catalog
from nonlocgui.materials.material_catalog import MaterialCatalog


def write_json(path, entries):
    path.write_text(json.dumps(entries, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def paths(tmp_path):
    bundled = tmp_path / "bundled.json"
    personal = tmp_path / "personal_materials.json"
    legacy = tmp_path / "materials_db.json"
    write_json(bundled, {"Steel": {"conductivity": 50}, "Graphite": {"conductivity": [300, 3.5]}})
    return bundled, personal, legacy


def open_catalog(paths):
    bundled, personal, legacy = paths
    return MaterialCatalog(bundled, personal, legacy_path=legacy)


def test_bundled_materials_are_read_only_and_copies_are_independent(paths):
    bundled, personal, _ = paths
    original = bundled.read_bytes()
    catalog = open_catalog(paths)

    assert catalog.all_names() == ["Graphite", "Steel"]
    assert catalog.is_builtin("Steel")
    assert catalog.search("STE") == ["Steel"]
    conductivity = catalog.get("Graphite")["conductivity"]
    conductivity[0] = 10
    assert catalog.get("Graphite")["conductivity"] == [300, 3.5]

    with pytest.raises(ValueError):
        catalog.save_personal("steel", {"conductivity": 47})
    with pytest.raises(ValueError):
        catalog.save_personal("Renamed", {}, previous_name="Steel")
    with pytest.raises(ValueError):
        catalog.delete_personal("Steel")
    assert bundled.read_bytes() == original
    assert not personal.exists()


def test_migration_skips_original_defaults_and_preserves_edits_under_unique_names(paths):
    _, personal, legacy = paths
    write_json(legacy, {
        "Graphite": {"conductivity": [300.0, 3.5]},
        "Steel": {"conductivity": 47},
        "Steel (personal)": {"density": 10},
        "Сплав": {"conductivity": 20, "model": {"local_weight": 0.6}},
    })
    original = legacy.read_bytes()
    catalog = open_catalog(paths)
    expected = {
        "Steel (personal) 2": {"conductivity": 47},
        "Steel (personal)": {"density": 10},
        "Сплав": {"conductivity": 20, "model": {"local_weight": 0.6}},
    }

    assert catalog.get("Steel") == {"conductivity": 50}
    assert catalog.get("Graphite (personal)") is None
    assert json.loads(personal.read_text(encoding="utf-8")) == expected
    assert legacy.read_bytes() == original

    catalog.delete_personal("Сплав")
    assert open_catalog(paths).get("Сплав") is None


def test_cross_instance_edits_refresh_and_keep_other_personal_entries(paths):
    first = open_catalog(paths)
    second = open_catalog(paths)
    assert first.save_personal("Сплав", {"conductivity": 2, "density": None}) == "Сплав"
    second.save_personal("Custom", {"conductivity": 3})
    assert second.get("Сплав") == {"conductivity": 2}

    with pytest.raises(ValueError):
        first.save_personal("CUSTOM", {}, previous_name="Сплав")
    assert first.get("Сплав") == {"conductivity": 2}
    assert first.save_personal(" Новый сплав ", {"conductivity": 4}, previous_name="Сплав") == "Новый сплав"
    assert second.search("сплав") == ["Новый сплав"]
    assert second.get("Custom") == {"conductivity": 3}


def test_protected_profile_remains_readable_and_can_migrate_on_retry(paths, monkeypatch):
    _, personal, legacy = paths
    write_json(legacy, {"Personal": {"density": 10}})

    def denied(*_args):
        raise PermissionError("protected folder")

    with monkeypatch.context() as patch:
        patch.setattr(material_catalog, "_write_catalog", denied)
        catalog = open_catalog(paths)
        assert catalog.get("Steel") == {"conductivity": 50}
        assert catalog.get("Personal") == {"density": 10}
        with pytest.raises(PermissionError):
            catalog.save_personal("New", {"density": 20})
        assert catalog.get("New") is None
        assert not personal.exists()

    assert open_catalog(paths).get("Personal") == {"density": 10}
    assert personal.is_file()


def test_failed_replacement_keeps_the_previous_catalogue(paths, monkeypatch):
    _, personal, _ = paths
    catalog = open_catalog(paths)
    catalog.save_personal("Existing", {"density": 10})
    original = personal.read_bytes()

    def denied(*_args):
        raise PermissionError("replacement refused")

    monkeypatch.setattr(Path, "replace", denied)
    with pytest.raises(PermissionError):
        catalog.save_personal("New", {"density": 20})
    assert personal.read_bytes() == original
    assert list(personal.parent.glob("*.tmp")) == []


def test_corrupt_personal_catalogue_is_left_untouched(paths):
    _, personal, _ = paths
    personal.write_bytes(b"broken JSON")
    catalog = open_catalog(paths)

    assert catalog.get("Steel") == {"conductivity": 50}
    with pytest.raises(ValueError):
        catalog.save_personal("New", {"density": 20})
    assert personal.read_bytes() == b"broken JSON"
