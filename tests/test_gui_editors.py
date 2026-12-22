"""Check visible defaults and formula entry without modifying solver values."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QDialog, QLabel, QLineEdit, QListWidget, QPushButton

from nonlocgui.materials.material_catalog import MaterialCatalog
from nonlocgui.widgets.editors import Form, SettingsPage, _DatabasePicker, _FormulaDialog, _PersonalMaterialEditor
from nonlocgui.i18n import language, set_language
from nonlocgui.paths import RESOURCES
from nonlocgui.core.model import material_fields, model_fields, new_config


@pytest.fixture
def qt_app():
    instance = QApplication.instance() or QApplication([])
    previous = language()
    set_language("ru")
    yield instance
    set_language(previous)


def test_choice_default_is_visible_without_writing_to_json(qt_app):
    values = {}
    form = Form(model_fields(2), values)
    influence = form.editors["influence"]
    q = form.editors["q"]

    assert influence.currentText() == "По умолчанию (Полиномиальная)"
    assert influence.property("defaultValue") is True
    assert q.placeholderText() == "По умолчанию (1)"
    assert values == {}

    influence.setCurrentIndex(influence.findData("exponential"))
    assert influence.property("defaultValue") is False
    assert q.placeholderText() == "По умолчанию (0.5)"
    assert values == {"influence": "exponential"}
    influence.setCurrentIndex(influence.findData("constant"))
    assert q.placeholderText() == ""
    influence.setCurrentIndex(0)
    assert q.placeholderText() == "По умолчанию (1)"
    assert values == {}

    set_language("en")
    translated = Form(model_fields(2), values)
    assert translated.editors["influence"].currentText() == "Default (Polynomial)"


def test_material_picker_copies_reference_into_editable_personal_library(qt_app, tmp_path, monkeypatch):
    asset = RESOURCES / "materials_db.json"
    personal = tmp_path / "personal_materials.json"
    catalog = MaterialCatalog(asset, personal)
    picker = _DatabasePicker(catalog, None)
    picker.query.setText("Steel")
    original = catalog.get("Steel")
    assert picker.selected == "Steel"
    assert "только для чтения" in picker.origin.text()
    assert not picker.edit_material.isEnabled()
    assert not picker.delete_material.isEnabled()

    def copy(dialog):
        dialog.name.setText("Моя сталь")
        dialog.findChild(QLineEdit, "youngs_modulus").setText("210e9")
        dialog._save()
        return dialog.result()

    monkeypatch.setattr(_PersonalMaterialEditor, "exec", copy)
    picker.copy_material.click()
    assert picker.selected == "Моя сталь"
    assert picker.edit_material.isEnabled()
    assert picker.delete_material.isEnabled()
    reopened = MaterialCatalog(asset, personal)
    assert reopened.get("Моя сталь") == {**original, "youngs_modulus": 210e9}
    assert reopened.get("Steel") == original


def test_iteration_settings_are_labeled_and_explained_for_steady_2d_heat(qt_app):
    page = SettingsPage()
    config = new_config(2, "thermal", "stationary")
    page.set_project(config)
    labels = [label.text() for label in page.findChildren(QLabel)]
    assert "Точность итераций" in labels
    assert "Максимальное количество итераций" in labels
    assert "линеаризацией излучения по Ньютону" in page.findChild(QLabel, "fieldHint").text()
    assert page.findChild(QLineEdit, "max_iterations").placeholderText() == "По умолчанию (100)"
    page.findChild(QLineEdit, "tolerance").setText("1e-8")
    assert config["auxiliary"]["tolerance"] == 1e-8

    page.set_project(new_config(2, "thermal", "time_dependent"))
    assert page.findChild(QLineEdit, "max_iterations") is None
    assert page.findChild(QLabel, "fieldHint") is None


def test_formula_button_inserts_array_as_existing_solver_json(qt_app, monkeypatch):
    field = next(field for field in material_fields(2, "thermal") if field.key == "conductivity")
    sample = next(sample for sample in field.formula_examples if sample.startswith("["))
    values = {}
    form = Form((field,), values)

    def choose_example(dialog):
        examples = dialog.findChild(QListWidget)
        row = field.formula_examples.index(sample)
        examples.itemClicked.emit(examples.item(row))
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(_FormulaDialog, "exec", choose_example)
    form.findChild(QPushButton).click()
    assert form.editors[field.key].text() == sample
    assert sample == '["10 + x", 12]'
    assert values[field.key] == ["x y : 10 + x", 12]


def test_number_only_field_does_not_offer_formula_entry(qt_app):
    field = next(field for field in material_fields(1, "thermal") if field.key == "capacity")
    assert Form((field,), {}).findChild(QPushButton) is None


def test_1d_conductivity_offers_spatial_formula(qt_app):
    field = next(field for field in material_fields(1, "thermal") if field.key == "conductivity")
    values = {}
    form = Form((field,), values)
    assert form.findChild(QPushButton) is not None
    assert field.formula_examples == ("10 + x",)
    form.editors[field.key].setText("20 + x")
    assert values[field.key] == "x : 20 + x"
    form.editors[field.key].setText("20")
    assert values[field.key] == 20


def test_legacy_expression_display_preserves_original_until_edit(qt_app):
    field = next(field for field in material_fields(2, "thermal") if field.key == "conductivity")
    values = {field.key: ["s r : 10 + s - r", 12]}
    form = Form((field,), values)
    editor = form.editors[field.key]
    assert editor.text() == '["10 + x - y", 12]'
    assert values[field.key] == ["s r : 10 + s - r", 12]
    editor.setText('["10 + x - y", "12 + y"]')
    assert values[field.key] == ["s r : 10 + s - r", "x y : 12 + y"]
    editor.setText('["a b : 3 + a", 12]')
    editor.editingFinished.emit()
    assert editor.text() == '["3 + x", 12]'
    assert values[field.key] == ["a b : 3 + a", 12]
