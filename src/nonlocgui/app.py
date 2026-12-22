"""NonLocGUI desktop application for an external NonLocFEM solver."""

from __future__ import annotations

import json
import sys
import tempfile
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QSettings, QSignalBlocker, QStandardPaths, QTimer, Qt, QTranslator, Signal
from PySide6.QtGui import QAction, QActionGroup, QIcon, QKeySequence, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QScrollArea, QSplitter,
    QStackedWidget, QVBoxLayout, QWidget,
)

from nonlocgui.core.examples import load_examples
from nonlocgui.core.model import MODES, boundary_section, build_config, build_study, new_config, parse_value
from nonlocgui.core.project import load_project
from nonlocgui.core.validation import check_project
from nonlocgui.geometry.mesh import save_su2
from nonlocgui.geometry.mesh_page import MeshPage
from nonlocgui.i18n import language, set_language, tr
from nonlocgui.materials.material_catalog import MaterialCatalog
from nonlocgui.paths import RESOURCES
from nonlocgui.postprocessing.result_page import ResultPage
from nonlocgui.postprocessing.results import frames
from nonlocgui.solver.executable import find_solver, require_solver
from nonlocgui.solver.runner import Job, RunQueue
from nonlocgui.widgets.controls import InWindowComboBox as QComboBox
from nonlocgui.widgets.controls import button, default_text
from nonlocgui.widgets.editors import AssignmentsPage, SettingsPage
from nonlocgui.widgets.examples import ExamplesWindow
from nonlocgui.widgets.theme import DEFAULT_THEME, THEMES, apply_theme
from nonlocgui.widgets.validation_dialog import ValidationDialog
from nonlocgui.widgets.welcome import WelcomeOverlay


TITLE = "NonLocGUI"
_DEFAULT_MODE = (1, "thermal", "stationary")
_AVAILABLE_MODES = frozenset(mode[:3] for mode in MODES)
_MODE_SELECTORS = (
    ("dimension", ("Размерность", "Dimension"), ((1, "1D", "1D"), (2, "2D", "2D"), (3, "3D", "3D"))),
    ("analysis_type", ("Тип расчёта", "Analysis type"), (
        ("stationary", "Стационарный", "Stationary"),
        ("time_harmonic", "Гармонический", "Harmonic"),
        ("time_dependent", "Нестационарный", "Transient"),
    )),
    ("problem", ("Физика", "Physics"), (
        ("mechanical", "Механика", "Mechanics"),
        ("thermal", "Теплопроводность", "Heat transfer"),
        ("thermomechanical", "Термоупругость", "Thermoelasticity"),
    )),
)


def _write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def _database():
    return MaterialCatalog.default()


def _unchanged_defaults(defaults, current):
    if isinstance(defaults, dict) and isinstance(current, dict):
        return {key: _unchanged_defaults(value, current[key]) for key, value in defaults.items() if key in current}
    if isinstance(defaults, list) and isinstance(current, list):
        if any(isinstance(value, (dict, list)) for value in defaults):
            return [_unchanged_defaults(value, actual) for value, actual in zip(defaults, current)]
    return defaults if defaults == current else None


def _mesh_region_names(mesh):
    if mesh is None:
        return []
    names = list(mesh.regions)
    if sum(len(cells) for cells in mesh.regions.values()) < len(mesh.cells):
        names.append("DEFAULT")
    return names


def _sidebar_scroll(page):
    scroll = QScrollArea()
    scroll.setObjectName("sidebarScroll")
    scroll.setWidgetResizable(True)
    scroll.setWidget(page)
    return scroll


class StudyParameters(QGroupBox):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        self.description = QLabel()
        self.description.setWordWrap(True)
        layout.addWidget(self.description)
        form = self.form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.region = QComboBox()
        self.physics = QComboBox()
        self.physics.addItem("", "thermal")
        self.physics.addItem("", "mechanical")
        form.addRow(QLabel(), self.region)
        form.addRow(QLabel(), self.physics)
        self.axes = {}
        self.axis_labels = {
            "p1": ("p₁ · Локальный вес", "p₁ · Local weight", "0.25, 0.5, 1"),
            "phi": ("φ · Функция влияния", "φ · Influence function", "constant, polynomial, exponential"),
            "r1": ("r₁ · Первая полуось / радиус, м", "r₁ · First semiaxis / radius, m", "0.05, 0.1"),
            "r2": ("r₂ · Вторая полуось, м", "r₂ · Second semiaxis, m", "0.05, 0.1"),
            "n": ("n · Показатель метрики", "n · Metric exponent", "2, 4"),
            "p": ("p · Параметр функции", "p · Kernel parameter", "2, 4"),
            "q": ("q · Параметр функции", "q · Kernel parameter", "1, 2"),
            "search_r1": ("Первая полуось поиска, м", "First search semiaxis, m", "0.1, 0.2"),
            "search_r2": ("Вторая полуось поиска, м", "Second search semiaxis, m", "0.1, 0.2"),
        }
        for key, (_, _, hint) in self.axis_labels.items():
            editor = QLineEdit()
            editor.setPlaceholderText(hint)
            editor.textChanged.connect(self._update_count)
            self.axes[key] = editor
            form.addRow(QLabel(), editor)
        layout.addLayout(form)
        self.count = QLabel()
        layout.addWidget(self.count)
        self._project = None
        self.retranslate()

    def retranslate(self):
        self.setTitle(tr("Параметры серии", "Study parameters"))
        self.description.setText(tr(
            "Все комбинации используют одну сетку. Пустые поля берут значения из материала. "
            "Для нелокальных вариантов задайте положительный радиус или полуоси влияния здесь либо в материале.",
            "All combinations use the same mesh. Blank fields inherit the material values. "
            "For nonlocal variants, set a positive influence radius or semiaxes here or in the material.",
        ))
        self.form.labelForField(self.region).setText(tr("Область / сегмент", "Region / segment"))
        self.form.labelForField(self.physics).setText(tr("Модель физики", "Physics model"))
        self.physics.setItemText(0, tr("Тепло", "Thermal"))
        self.physics.setItemText(1, tr("Механика", "Mechanical"))
        for key, (ru, en, _) in self.axis_labels.items():
            self.form.labelForField(self.axes[key]).setText(tr(ru, en))
        if self._project:
            self.set_project(*self._project)
        else:
            self._update_count()

    def set_project(self, config, mesh):
        self._project = (config, mesh)
        old = self.region.currentData()
        self.region.clear()
        dim = config["task"]["dimension"]
        for key in range(len(config["materials"])) if dim == 1 else _mesh_region_names(mesh):
            label = tr("Сегмент {number}", "Segment {number}", number=key + 1) if dim == 1 else mesh.labels.get(key, key)
            self.region.addItem(label, key)
        index = self.region.findData(old)
        if index >= 0:
            self.region.setCurrentIndex(index)
        self.physics.setEnabled(config["task"]["problem"] == "thermomechanical")
        for key in ("r2", "n", "p", "q", "search_r2"):
            self.axes[key].setEnabled(dim == 2)
        self._update_count()

    def selections(self):
        axes = {}
        for name, widget in self.axes.items():
            text = widget.text().strip()
            if not widget.isEnabled() or not text:
                continue
            value = parse_value(text)
            if not isinstance(value, list):
                value = [parse_value(part) for part in text.split(",") if part.strip()]
            axes[name] = value
        return axes

    def _update_count(self):
        axes = self.selections()
        count = 1
        for values in axes.values():
            count *= len(values)
        self.count.setText(tr("Вариантов: {count}", "Variants: {count}", count=count)
                           if axes else tr("Выберите параметры серии.", "Choose study parameters."))


class MainWindow(QMainWindow):
    SETUP, MESH, ASSIGNMENTS, RUN, RESULTS = range(5)

    def __init__(self, *, solver=None):
        super().__init__()
        self.resize(1280, 790)
        self.setMinimumSize(940, 620)
        self.setWindowTitle(TITLE)
        self.settings = QSettings()
        self._initial_solver = find_solver(solver, saved=self.settings.value("solver", ""))
        self.theme_id = _saved_theme(self.settings)
        set_language(self.settings.value("language", "ru"))
        self._qt_translator = QTranslator(self)
        self.config = new_config(*_DEFAULT_MODE)
        self._seeded_defaults = deepcopy(self.config)
        self.mesh = None
        self._successes = 0
        self._failures = 0
        self._current_log = None
        self._help = None
        self.queue = RunQueue(self)
        self.queue.log.connect(self._append_log)
        self.queue.started.connect(self._job_started)
        self.queue.completed.connect(self._job_completed)
        self.queue.finished.connect(self._queue_finished)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 10, 14, 12)
        heading = QHBoxLayout()
        wordmark = QLabel(TITLE)
        wordmark.setObjectName("wordmark")
        heading.addWidget(wordmark)
        heading.addStretch(1)
        layout.addLayout(heading)

        self.progress = QProgressBar()
        self.progress.setObjectName("runProgress")
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setFixedWidth(136)
        self.statusBar().addPermanentWidget(self.progress)
        self.setup = SettingsPage()
        self.mesh_page = MeshPage()
        self.assignments = AssignmentsPage(_database())
        self.study = StudyParameters()
        self.results = ResultPage()
        self.navigation = QListWidget()
        self.navigation.setObjectName("navigation")
        self.navigation.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.navigation.currentRowChanged.connect(self._show_page)
        self.sidebar_pages = QStackedWidget()
        for page in (self.setup, _sidebar_scroll(self.mesh_page), self.assignments,
                     _sidebar_scroll(self._run_page()), _sidebar_scroll(self.results.controls)):
            self.sidebar_pages.addWidget(page)

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setMinimumWidth(310)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(10, 10, 10, 10)
        self.mode_form = QFormLayout()
        self.mode_controls = {}
        for key, _, choices in _MODE_SELECTORS:
            selector = QComboBox()
            for value, _, _ in choices:
                selector.addItem("", value)
            selector.currentIndexChanged.connect(self._change_mode)
            self.mode_controls[key] = selector
            self.mode_form.addRow(QLabel(), selector)
        side_layout.addLayout(self.mode_form)
        self.validate_button = button("", self._validate_project)
        self.validate_button.setObjectName("validateProject")
        side_layout.addWidget(self.validate_button)
        side_layout.addWidget(self.navigation)
        side_layout.addWidget(self.sidebar_pages, 1)

        self.views = QStackedWidget()
        self.views.setMinimumWidth(430)
        self.views.addWidget(self.mesh_page.canvas)
        self.views.addWidget(self.results)
        self.workspace = QSplitter(Qt.Orientation.Vertical)
        self.workspace.addWidget(self.views)
        self.log_panel = self._log_panel()
        self.workspace.addWidget(self.log_panel)
        self.workspace.setStretchFactor(0, 1)
        self.workspace.setStretchFactor(1, 0)
        self.log_panel.hide()

        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(sidebar)
        split.addWidget(self.workspace)
        split.setChildrenCollapsible(False)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([380, 900])
        layout.addWidget(split, 1)
        self.setCentralWidget(root)
        self.mesh_page.changed.connect(self._mesh_changed)
        self.setup.changed.connect(self._refresh_seeded_defaults)
        self.assignments.changed.connect(self._refresh_seeded_defaults)
        self.mesh_page.changed.connect(self._refresh_seeded_defaults)
        self.mesh_page.segment_added.connect(self._remember_segment_defaults)
        self.mesh_page.segment_removed.connect(self._forget_segment_defaults)
        self.assignments.boundary_defaults_added.connect(self._remember_boundary_defaults)
        self.mesh_page.material_requested.connect(self._open_material)
        self.mesh_page.boundary_requested.connect(self._open_boundary)
        self.assignments.material_selected.connect(self._highlight_assignment)
        self.assignments.boundary_selected.connect(self._highlight_assignment)
        self.assignments.tabs.currentChanged.connect(self._highlight_assignment)
        self.results.open_requested.connect(self._open_folder)
        self.results.run.currentIndexChanged.connect(self._show_saved_log)
        self._menu()
        self._apply_qt_language()
        self._retranslate()
        self._bind_project()
        self.navigation.setCurrentRow(self.SETUP)

    def _menu(self):
        self.file_menu = self.menuBar().addMenu("")
        self.file_actions = []
        for ru, en, shortcut, callback in (
            ("Новая постановка", "New project", QKeySequence.StandardKey.New, self._new),
            ("Открыть…", "Open…", QKeySequence.StandardKey.Open, self._open),
            ("Открыть папку расчёта…", "Open run folder…", None, self._open_folder),
            ("Сохранить JSON и сетку…", "Save JSON and mesh…", QKeySequence.StandardKey.Save, self._save),
        ):
            action = QAction(self)
            if shortcut is not None:
                action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)
            self.file_menu.addAction(action)
            self.file_actions.append((action, ru, en))

        self.settings_menu = self.menuBar().addMenu("")
        self.language_menu = self.settings_menu.addMenu("")
        languages = QActionGroup(self)
        languages.setExclusive(True)
        self.language_actions = {}
        for code, name in (("ru", "Русский"), ("en", "English")):
            action = QAction(name, self, checkable=True)
            action.triggered.connect(lambda _checked, code=code: self._change_language(code))
            languages.addAction(action)
            self.language_menu.addAction(action)
            self.language_actions[code] = action

        self.theme_menu = self.settings_menu.addMenu("")
        themes = QActionGroup(self)
        themes.setExclusive(True)
        self.theme_actions = {}
        for code, _, _ in THEMES:
            action = QAction(self, checkable=True)
            action.triggered.connect(lambda _checked, code=code: self._change_theme(code))
            themes.addAction(action)
            self.theme_menu.addAction(action)
            self.theme_actions[code] = action

        self.examples_action = self.menuBar().addAction("")
        self.examples_action.triggered.connect(self._open_examples)
        self.help_action = self.menuBar().addAction("")
        self.help_action.setShortcut(QKeySequence.StandardKey.HelpContents)
        self.help_action.triggered.connect(self._open_help)

    def _open_help(self):
        try:
            from nonlocgui.widgets.help import open_help
        except ImportError as error:
            QMessageBox.warning(self, tr("Справка", "Help"), tr(
                "Не удалось загрузить компоненты справки NonLocGUI.\n{error}",
                "Could not load the NonLocGUI help components.\n{error}", error=error,
            ))
            return
        self._help = open_help(self)

    def _open_examples(self):
        if self.queue.active:
            return
        try:
            examples = load_examples()
        except (OSError, ValueError, KeyError, TypeError) as error:
            QMessageBox.warning(self, tr("Примеры", "Examples"), str(error))
            return
        dialog = ExamplesWindow(examples, self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        example = dialog.selected_example
        dialog.deleteLater()
        if accepted and example is not None and self._open_project(example.directory):
            self._run(example_label=example.title)

    def _change_theme(self, code):
        if code == self.theme_id:
            return
        self.theme_id = code
        self.settings.setValue("theme", code)
        apply_theme(QApplication.instance(), code)
        self.theme_actions[code].setChecked(True)
        self.mesh_page.canvas.refresh_theme()
        self.results.refresh_theme()

    def _apply_qt_language(self):
        app = QApplication.instance()
        app.removeTranslator(self._qt_translator)
        code = language()
        QLocale.setDefault(QLocale("ru_RU" if code == "ru" else "en_US"))
        if code == "ru" and self._qt_translator.load(
            "qtbase_ru", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        ):
            app.installTranslator(self._qt_translator)

    def _change_language(self, code):
        if code == language():
            return
        self._flush_editors()
        set_language(code)
        self.settings.setValue("language", code)
        self._apply_qt_language()
        self.statusBar().clearMessage()
        self._retranslate()
        if self._help is not None and self._help.isVisible():
            self._help.retranslate()

    def _retranslate(self):
        self.file_menu.setTitle(tr("Файл", "File"))
        self.settings_menu.setTitle(tr("Настройки", "Settings"))
        self.help_action.setText(tr("Справка", "Help"))
        self.examples_action.setText(tr("Примеры", "Examples"))
        self.language_menu.setTitle(tr("Язык", "Language"))
        self.theme_menu.setTitle(tr("Тема", "Theme"))
        self.language_actions[language()].setChecked(True)
        for code, ru, en in THEMES:
            self.theme_actions[code].setText(tr(ru, en))
        self.theme_actions[self.theme_id].setChecked(True)
        for action, ru, en in self.file_actions:
            action.setText(tr(ru, en))

        for key, labels, choices in _MODE_SELECTORS:
            selector = self.mode_controls[key]
            self.mode_form.labelForField(selector).setText(tr(*labels))
            with QSignalBlocker(selector):
                for row, (_, ru, en) in enumerate(choices):
                    selector.setItemText(row, tr(ru, en))
        pages = (
            ("Задача", "Setup"), ("Сетка", "Mesh"),
            ("Материалы и ГУ", "Materials and BCs"),
            ("Расчёт", "Run"), ("Результаты", "Results"),
        )
        row = self.navigation.currentRow()
        self.navigation.blockSignals(True)
        self.navigation.clear()
        self.navigation.addItems([tr(ru, en) for ru, en in pages])
        self.navigation.setCurrentRow(max(0, row))
        self.navigation.setFixedHeight(len(pages) * self.navigation.sizeHintForRow(0) + 2)
        self.navigation.blockSignals(False)
        self.validate_button.setText(tr("Проверить постановку", "Validate project"))
        self.run_button.setText(tr("Рассчитать", "Solve"))
        self.stop.setText(tr("Остановить", "Stop"))
        self.run_kind_label.setText(tr("Выбор запуска", "Run type"))
        self._refresh_run_kind()
        self.run_kind.setItemText(1, tr("Единичный", "Single"))
        self.run_kind.setItemText(2, tr("Серия", "Study"))
        self.log_title.setText(tr("Журнал расчёта", "Solver log"))
        for label, choose, ru, en in self.run_fields:
            label.setText(tr(ru, en))
            choose.setText(tr("Обзор…", "Browse…"))
        for page in (self.setup, self.mesh_page, self.assignments, self.study, self.results):
            page.retranslate()
        self._show_page(self.navigation.currentRow())

    def _show_page(self, index):
        if index < 0:
            return
        self.sidebar_pages.setCurrentIndex(index)
        self.mesh_page.set_geometry_tools_active(index == self.MESH)
        self.views.setCurrentWidget(self.results if index == self.RESULTS else self.mesh_page.canvas)
        self._highlight_assignment()
        self.log_panel.setVisible(index == self.RUN or self.queue.active)
        if not self.log_panel.isHidden() and self.workspace.sizes()[1] < 110:
            self.workspace.setSizes([560, 190])

    def _run_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.run_kind = QComboBox()
        self.run_kind_label = QLabel()
        for kind in (None, "single", "study"):
            self.run_kind.addItem("", kind)
        self.run_kind.currentIndexChanged.connect(self._refresh_run_kind)
        layout.addWidget(self.run_kind_label)
        layout.addWidget(self.run_kind)
        layout.addWidget(self.study)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
        self.solver = QLineEdit(str(self._initial_solver or ""))
        self.solver.editingFinished.connect(lambda: self.settings.setValue("solver", self.solver.text()))
        self.output = QLineEdit(self.settings.value("output", str(Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)) / "NonLocFEM" / "runs")))
        self.output.editingFinished.connect(lambda: self.settings.setValue("output", self.output.text()))
        self.run_fields = []
        for ru, en, editor, callback in (
            ("Солвер", "Solver", self.solver, self._select_solver),
            ("Папка расчётов", "Run directory", self.output, self._select_output),
        ):
            label, choose = QLabel(), button("", callback)
            row = QHBoxLayout()
            row.addWidget(editor, 1)
            row.addWidget(choose)
            form.addRow(label, row)
            self.run_fields.append((label, choose, ru, en))
        layout.addLayout(form)
        controls = QHBoxLayout()
        self.run_button = button("", self._run)
        self.run_button.setObjectName("primary")
        self.stop = button("", self.queue.cancel)
        self.stop.setEnabled(False)
        controls.addWidget(self.run_button)
        controls.addWidget(self.stop)
        layout.addLayout(controls)
        layout.addStretch(1)
        return page

    def _refresh_run_kind(self):
        self.run_kind.set_default_item_text(default_text(tr("единичный", "single")))
        self.study.setVisible(self.run_kind.currentData() == "study")

    def _log_panel(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        self.log_title = QLabel()
        self.log_title.setIndent(12)
        layout.addWidget(self.log_title)
        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(4000)
        layout.addWidget(self.console, 1)
        return page

    def _select_solver(self):
        file_filter = tr("Приложение (*.exe)", "Application (*.exe)") if sys.platform == "win32" else tr(
            "Исполняемый файл (*)", "Executable (*)"
        )
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Выбрать NonLocFEM", "Select NonLocFEM"), self.solver.text(), file_filter
        )
        if path:
            self.solver.setText(path)
            self.settings.setValue("solver", path)

    def _select_output(self):
        path = QFileDialog.getExistingDirectory(self, tr("Папка расчётов", "Run directory"), self.output.text())
        if path:
            self.output.setText(path)
            self.settings.setValue("output", path)

    def _flush_editors(self):
        for editor in (self.setup, self.assignments):
            flush = getattr(editor, "flush", None)
            if flush:
                flush()

    def _refresh_seeded_defaults(self):
        self._seeded_defaults = _unchanged_defaults(self._seeded_defaults, self.config)

    def _remember_segment_defaults(self, index):
        segments = self._seeded_defaults.setdefault("materials", [])
        segments.extend({} for _ in range(len(segments), index))
        segment = self.config["materials"][index]
        segments.append({key: segment[key] for key in ("length", "elements_count")})

    def _forget_segment_defaults(self, index):
        segments = self._seeded_defaults.get("materials", [])
        if index < len(segments):
            segments.pop(index)

    def _remember_boundary_defaults(self, section, name, component, values):
        boundaries = self._seeded_defaults.setdefault(section, {})
        if component < 0:
            boundaries[name] = {**(boundaries.get(name) or {}), **values}
        else:
            components = boundaries.get(name) or [None, None]
            components[component] = {**(components[component] or {}), **values}
            boundaries[name] = components

    def _validate_project(self):
        self._flush_editors()
        checks = check_project(self.config, self.mesh, geometry_pending=self.mesh_page.geometry_pending,
                               seeded_defaults=self._seeded_defaults)
        dialog = ValidationDialog(checks, self)
        dialog.exec()
        dialog.deleteLater()

    def _bind_project(self):
        self._sync_mode_controls()
        self.setup.set_project(self.config)
        self.mesh_page.set_project(self.config, self.mesh)
        self.assignments.set_project(self.config, self.mesh)
        self.study.set_project(self.config, self.mesh)
        self._highlight_assignment()

    def _highlight_assignment(self):
        if self.navigation.currentRow() != self.ASSIGNMENTS:
            return
        if self.assignments.tabs.currentIndex() == 1:
            if (key := self.assignments.boundary_selector.currentData()) is not None:
                self.mesh_page.highlight_boundary(key)
        elif (key := self.assignments.material_selector.currentData()) is not None:
            self.mesh_page.highlight_material(key)

    def _sync_mode_controls(self):
        task = self.config["task"]
        for key, selector in self.mode_controls.items():
            with QSignalBlocker(selector):
                selector.setCurrentIndex(selector.findData(task[key]))

    def _change_mode(self):
        dim, physics, analysis = (self.mode_controls[key].currentData()
                                  for key in ("dimension", "problem", "analysis_type"))
        if (dim, physics, analysis) not in _AVAILABLE_MODES:
            QMessageBox.warning(self, tr("Режим расчёта", "Analysis mode"), tr(
                "Данный режим расчета не поддерживается программным комплексом NonLocFEM",
                "This analysis mode is not supported by NonLocFEM",
            ))
            self._sync_mode_controls()
            return
        self._flush_editors()
        old = self.config["task"]
        self._seeded_defaults.pop("task", None)
        if (dim, physics) == (old["dimension"], old["problem"]):
            defaults = new_config(dim, physics, analysis)
            self.config["task"]["analysis_type"] = analysis
            for key in ("time", "frequency", "auxiliary"):
                if key in defaults and key not in self.config:
                    self.config[key] = defaults[key]
                    self._seeded_defaults[key] = deepcopy(defaults[key])
        else:
            previous = self.config
            previous_defaults = self._seeded_defaults
            self.config = new_config(dim, physics, analysis)
            self._seeded_defaults = deepcopy(self.config)
            self._seeded_defaults.pop("task")
            if dim != old["dimension"]:
                self.mesh = None
            elif dim == 1:
                seed = self.config["materials"][0]["physical"]
                self.config["mesh"] = previous.get("mesh", {})
                self.config["materials"] = [{"length": segment["length"], "elements_count": segment["elements_count"],
                                              "physical": dict(seed)} for segment in previous["materials"]]
                self._seeded_defaults["mesh"] = previous_defaults.get("mesh", {})
                previous_segments = previous_defaults.get("materials", [])
                seeded_segments = []
                for index in range(len(self.config["materials"])):
                    defaults = (previous_segments[index] or {}) if index < len(previous_segments) else {}
                    seeded_segments.append({**defaults, "physical": dict(seed)})
                self._seeded_defaults["materials"] = seeded_segments
        self.run_kind.setCurrentIndex(0)
        self._bind_project()

    def _mesh_changed(self):
        self._flush_editors()
        self.mesh = self.mesh_page.mesh
        if self.mesh is not None:
            regions = _mesh_region_names(self.mesh)
            materials = self.config["materials"]
            self.config["materials"] = {name: values for name, values in materials.items() if name in regions}
            problem = self.config["task"]["problem"]
            for section in {boundary_section(problem, physics) for physics in ("thermal", "mechanical")}:
                if section in self.config:
                    self.config[section] = {name: value for name, value in self.config[section].items()
                                            if name in self.mesh.boundaries}
        self.assignments.set_project(self.config, self.mesh)
        self.study.set_project(self.config, self.mesh)

    def _open_material(self, key):
        self.assignments.show_material(key)
        self.navigation.setCurrentRow(self.ASSIGNMENTS)

    def _open_boundary(self, key):
        self.assignments.show_boundary(key)
        self.navigation.setCurrentRow(self.ASSIGNMENTS)

    def _new(self):
        task = self.config["task"]
        self.config = new_config(task["dimension"], task["problem"], task["analysis_type"])
        self._seeded_defaults = deepcopy(self.config)
        self.mesh_page.reset_geometry_draft()
        self.mesh = None
        self.results.replace_runs([])
        self.run_kind.setCurrentIndex(0)
        self.console.clear()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self._bind_project()
        self.navigation.setCurrentRow(self.SETUP)

    def _open(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Открыть постановку", "Open project"), "", "JSON (*.json)")
        if path:
            self._open_project(Path(path))

    def _open_folder(self):
        documents = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation))
        directory = str(documents if documents.is_dir() else Path.home())
        if (output := self.output.text().strip()) and Path(output).expanduser().is_dir():
            directory = str(Path(output).expanduser().resolve())
        elif (index := self.results.run.currentIndex()) >= 0:
            job = self.results.runs[index]
            saved = job.folder / job.config.get("save", {}).get("folder", ".")
            if saved.is_dir():
                directory = str(saved.resolve())
        path = QFileDialog.getExistingDirectory(self, tr("Открыть папку расчёта или серии", "Open run or study folder"), directory)
        if path:
            self._open_project(Path(path))

    def _open_project(self, path):
        if self.queue.active:
            return False
        try:
            project = load_project(path)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            QMessageBox.warning(self, tr("Открытие постановки", "Open project"), str(error))
            return False
        self.mesh_page.reset_geometry_draft()
        self.config, self.mesh = project.config, project.mesh
        self._seeded_defaults = {}
        self.run_kind.setCurrentIndex(0)
        self._bind_project()
        self.results.replace_runs(project.jobs, project.selected_folder, study=project.study)
        self._show_saved_log()
        self.progress.setRange(0, 1)
        self.progress.setValue(int(bool(project.jobs)))
        self.navigation.setCurrentRow(self.RESULTS if project.jobs else self.SETUP)
        if project.jobs and self.config["task"]["dimension"] == 2 and self.mesh is None:
            message = tr("Открыты сохранённые результаты. Исходная сетка не найдена.",
                         "Saved results are open. The original mesh could not be found.")
        else:
            message = tr("Открыта постановка {path}", "Opened project {path}", path=path)
        self.statusBar().showMessage(message, 7000)
        return True

    def _show_saved_log(self):
        if self.queue.active:
            return
        index = self.results.run.currentIndex()
        if index < 0:
            self.console.clear()
            return
        job = self.results.runs[index]
        log = job.folder / "solver.log"
        if not log.is_file():
            log = job.folder / job.config.get("save", {}).get("folder", ".") / "solver.log"
        try:
            with log.open("rb") as stream:
                offset = max(0, log.stat().st_size - 512_000)
                if offset:
                    stream.seek(offset)
                    stream.readline()
                content = stream.read().decode("utf-8", errors="replace")
        except OSError:
            content = ""
        self.console.setPlainText(content)
        self.console.moveCursor(QTextCursor.MoveOperation.End)

    def _effective_config(self, config, *, mesh_path=None, save_folder=None):
        if config["task"]["dimension"] == 2 and self.mesh is None:
            raise ValueError(tr("Постройте или импортируйте 2D-сетку.", "Generate or import a 2D mesh."))
        if self.mesh_page.geometry_pending:
            raise ValueError(tr("Геометрия изменена. Постройте сетку заново на вкладке «Сетка».",
                                "The geometry has changed. Generate the mesh again in the Mesh panel."))
        return build_config(
            config, mesh_path=mesh_path, save_folder=save_folder,
            region_names=_mesh_region_names(self.mesh) if self.mesh else None,
            boundary_names=self.mesh.boundaries if self.mesh else None,
        )

    def _save(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, tr("Сохранить постановку", "Save project"), "case.json", "JSON (*.json)"
        )
        if not filename:
            return
        try:
            path = Path(filename).with_suffix(".json")
            self._flush_editors()
            mesh_path = path.with_suffix(".su2") if self.mesh else None
            config = self._effective_config(self.config, mesh_path=mesh_path.name if mesh_path else None)
            if mesh_path:
                save_su2(self.mesh, mesh_path)
                _write_json(mesh_path.with_suffix(".labels.json"), self.mesh.labels)
            _write_json(path, config)
            self.statusBar().showMessage(tr("Постановка сохранена: {path}", "Saved project: {path}", path=path), 5000)
        except Exception as error:
            QMessageBox.warning(self, tr("Сохранение JSON", "Save JSON"), str(error))

    def _set_running(self, running):
        self.stop.setEnabled(running)
        self.run_button.setEnabled(not running)
        self.run_kind.setEnabled(not running)
        for selector in self.mode_controls.values():
            selector.setEnabled(not running)
        self.results.open_button.setEnabled(not running)
        self.examples_action.setEnabled(not running)
        for action, _, _ in self.file_actions[:3]:
            action.setEnabled(not running)

    def _run(self, *, example_label=None):
        if self.queue.active:
            return
        try:
            solver = require_solver(self.solver.text().strip())
            output = self.output.text().strip()
            if not output:
                raise ValueError(tr("Укажите папку расчётов.", "Select a run directory."))
            study = self.run_kind.currentData() == "study"
            self._flush_editors()
            if study:
                variants = [(job.label, job.config) for job in build_study(
                    self.config, self.study.region.currentData(), self.study.selections(),
                    physics=self.study.physics.currentData())]
            else:
                variants = [(example_label or tr("Одиночный расчёт", "Single run"), self.config)]
            cases = []
            for label, raw in variants:
                config = self._effective_config(raw, mesh_path="../mesh.su2" if self.mesh else None, save_folder=".")
                # Keep output names relative for Windows runs with Unicode paths.
                config["save"]["csv"] = "solution"
                if self.mesh:
                    config["save"]["vtk"] = "solution"
                config["save"].pop("config", None)
                cases.append((label, config))
            Path(output).mkdir(parents=True, exist_ok=True)
            prefix = datetime.now().strftime("%Y-%m-%d_%H%M%S_")
            folder = Path(tempfile.mkdtemp(prefix=prefix, dir=Path(output).resolve()))
            if self.mesh:
                save_su2(self.mesh, folder / "mesh.su2")
                _write_json(folder / "mesh.labels.json", self.mesh.labels)
            jobs = []
            for index, (label, config) in enumerate(cases, 1):
                job_folder = folder / f"{index:04d}"
                job_folder.mkdir()
                _write_json(job_folder / "config.json", config)
                _write_json(job_folder / "run.json", {"label": label, "study": study})
                jobs.append(Job(job_folder, label, config))
            self.results.replace_runs([], study=study)
            self.console.clear()
            self._successes = self._failures = 0
            self._current_log = None
            self.progress.setRange(0, len(jobs))
            self.progress.setValue(0)
            self._set_running(True)
            self.navigation.setCurrentRow(self.RUN)
            self.queue.start(solver, jobs)
        except Exception as error:
            self._set_running(False)
            QMessageBox.warning(self, tr("Запуск расчёта", "Run calculation"), str(error))

    def _append_log(self, text):
        self.console.moveCursor(QTextCursor.MoveOperation.End)
        self.console.insertPlainText(text)
        self.console.ensureCursorVisible()
        if self._current_log is not None:
            try:
                with self._current_log.open("a", encoding="utf-8") as log:
                    log.write(text)
            except OSError:
                self._current_log = None

    def _job_started(self, index, total, job):
        self._current_log = job.folder / "solver.log"
        self.statusBar().showMessage(tr("Расчёт {index} из {total}", "Running {index} of {total}", index=index, total=total))

    def _job_completed(self, job, code):
        self.progress.setValue(self.progress.value() + 1)
        if code == 0 and not frames(job.folder, job.config):
            self._append_log(tr(
                "Решатель завершился без ожидаемых файлов результатов. Проверьте совместимость сборки NonLocFEM.\n",
                "The solver produced no expected result files. Check your NonLocFEM build for compatibility.\n",
            ))
            code = -1
        if code == 0:
            self._successes += 1
            self.results.add_run(job)
        else:
            self._failures += 1

    def _queue_finished(self):
        self._current_log = None
        self._set_running(False)
        self.statusBar().showMessage(tr(
            "Успешно: {ok}   Ошибок или отменено: {failed}", "Succeeded: {ok}   Failed or cancelled: {failed}",
            ok=self._successes, failed=self._failures,
        ))
        if self._successes and not self._failures:
            self.navigation.setCurrentRow(self.RESULTS)
        self._show_page(self.navigation.currentRow())

    def closeEvent(self, event):
        if self.queue.active:
            QMessageBox.information(self, TITLE, tr("Остановите расчёт перед выходом.", "Stop the calculation before exiting."))
            event.ignore()
        else:
            self.language_menu.hide()
            self.theme_menu.hide()
            self.settings_menu.hide()
            self.file_menu.hide()
            super().closeEvent(event)


def _saved_theme(settings):
    code = settings.value("theme", DEFAULT_THEME)
    return code if any(code == item[0] for item in THEMES) else DEFAULT_THEME


def configure_application(app):
    app.setOrganizationName("NonLocFEM")
    app.setApplicationName("NonLocGUI")
    app.setDesktopFileName("nonlocgui")
    assets = RESOURCES / "assets"
    app.setWindowIcon(QIcon(str(assets / ("nonloc.ico" if sys.platform == "win32" else "nonloc.svg"))))
    app.setAttribute(Qt.ApplicationAttribute.AA_DontUseNativeDialogs)
    apply_theme(app, _saved_theme(QSettings()))


def main(*, solver=None, project=None):
    app = QApplication([sys.argv[0]])
    configure_application(app)
    window = MainWindow(solver=solver)
    window.show()
    if project is not None:
        window._open_project(project)
    QTimer.singleShot(0, window, lambda: WelcomeOverlay(window))
    return app.exec()
