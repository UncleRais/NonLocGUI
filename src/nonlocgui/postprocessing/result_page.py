"""Inspect saved frames and compare profiles from the same study."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QSpinBox, QStackedWidget, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from nonlocgui.widgets.canvas import (
    COLOR_MAPS, LINE_STYLES, PALETTE, Chart, ChartSeries, ChartStyle, ColorBar, MapStyle, MeshCanvas,
    SeriesStyle, make_color_scale,
)
from nonlocgui.i18n import tr
from nonlocgui.postprocessing.results import frames, profile, read_result, result_ranges
from nonlocgui.widgets.controls import InWindowComboBox as QComboBox
from nonlocgui.widgets.controls import button
from nonlocgui.widgets.theme import theme_color


_FIELDS = {
    "temperature": (("Температура", "Temperature"), ("К", "K")),
    "flux": (("Тепловой поток", "Heat flux"), ("Вт/м²", "W/m²")),
    "displacement": (("Перемещение", "Displacement"), ("м", "m")),
    "stress": (("Напряжение", "Stress"), ("Па", "Pa")),
    "strain": (("Деформация", "Strain"), None),
}


def _field_title(key):
    field, _, component = key.partition("_")
    if field not in _FIELDS:
        return key
    labels, units = _FIELDS[field]
    title = tr(*labels)
    if component:
        title += " · " + (tr("модуль", "magnitude") if component == "magnitude" else component)
    return f"{title}, {tr(*units)}" if units else title


def _run_title(job):
    if job.label in ("Одиночный расчёт", "Single run"):
        return tr("Одиночный расчёт", "Single run")
    return job.label


class ResultPage(QWidget):
    open_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.runs = []
        self._current_frames = []
        self._cache = {}
        self._ranges = {}
        self._plot_variants = []
        self._syncing = False
        self._study = False
        self._map_key = None
        self._map_scale = None
        self._map_automatic = None
        self._map_defaults = MapStyle()
        self._map_fields = {}
        self._timer = QTimer(self)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._next_frame)

        self.controls = QWidget()
        controls = QVBoxLayout(self.controls)
        self.open_button = button("", self.open_requested.emit)
        controls.addWidget(self.open_button)
        form = QFormLayout()
        self.run_label = QLabel()
        self.frame_label = QLabel()
        self.field_label = QLabel()
        self.run = QComboBox()
        self.frame = QComboBox()
        self.field = QComboBox()
        self.run.currentIndexChanged.connect(self._load_run)
        self.frame.currentIndexChanged.connect(self._load_fields)
        self.field.currentIndexChanged.connect(self._draw)
        form.addRow(self.run_label, self.run)
        form.addRow(self.frame_label, self.frame)
        form.addRow(self.field_label, self.field)
        controls.addLayout(form)
        actions = QHBoxLayout()
        self.play = button("▶", self._play_pause)
        actions.addWidget(self.play)
        self.export_button = button("", self._export)
        actions.addWidget(self.export_button)
        controls.addLayout(actions)
        self.plot_options = button("", self._edit_plot)
        self.plot_options.setEnabled(False)
        controls.addWidget(self.plot_options)
        self.map_options = button("", self._edit_map)
        self.map_options.hide()
        controls.addWidget(self.map_options)

        self.section = QCheckBox()
        self.section.toggled.connect(self._draw)
        self.section.hide()
        controls.addWidget(self.section)
        self.profile_inputs = QWidget()
        comparison = QFormLayout(self.profile_inputs)
        comparison.setContentsMargins(0, 0, 0, 0)
        self.line_fields = []
        self.line_labels = []
        for label, value in (("x₀", "0"), ("y₀", "0.5"), ("x₁", "1"), ("y₁", "0.5")):
            edit = QLineEdit(value)
            edit.editingFinished.connect(self._draw)
            self.line_fields.append(edit)
            widget = QLabel()
            self.line_labels.append((widget, label))
            comparison.addRow(widget, edit)
        controls.addWidget(self.profile_inputs)
        self.profile_inputs.hide()
        controls.addStretch()

        layout = QVBoxLayout(self)
        self.views = QStackedWidget()
        self.chart = Chart()
        self.map = MeshCanvas()
        self.map_view = QWidget()
        map_layout = QHBoxLayout(self.map_view)
        map_layout.setContentsMargins(0, 0, 0, 0)
        map_layout.addWidget(self.map, 1)
        self.colorbar = ColorBar()
        map_layout.addWidget(self.colorbar)
        self.views.addWidget(self.chart)
        self.views.addWidget(self.map_view)
        layout.addWidget(self.views, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.retranslate()

    def retranslate(self):
        self.open_button.setText(tr("Открыть папку расчёта", "Open run folder"))
        self.run_label.setText(tr("Расчёт", "Run"))
        self.frame_label.setText(tr("Кадр / частота", "Frame / frequency"))
        self.field_label.setText(tr("Поле", "Field"))
        self.export_button.setText(tr("Сохранить PNG", "Save PNG"))
        self.plot_options.setText(tr("Настроить график…", "Customize plot…"))
        self.plot_options.setToolTip(tr("Подписи, границы осей и оформление отдельных кривых",
                                        "Labels, axis limits, and appearance of individual curves"))
        self.map_options.setText(tr("Настроить цветовую шкалу…", "Customize color map…"))
        self.section.setText(tr("2D-профиль вдоль отрезка", "2D profile along a line"))
        for widget, label in self.line_labels:
            widget.setText(f"{label}, {tr('м', 'm')}")
        self._translate_play()

        with QSignalBlocker(self.run):
            for index, job in enumerate(self.runs):
                self.run.setItemText(index, _run_title(job))
        if self.run.currentIndex() >= 0:
            job = self.runs[self.run.currentIndex()]
            translated_frames = {frame.path: frame for frame in frames(job.folder, job.config)}
            self._current_frames = [translated_frames.get(frame.path, frame) for frame in self._current_frames]
            with QSignalBlocker(self.frame), QSignalBlocker(self.field):
                for index, frame in enumerate(self._current_frames):
                    self.frame.setItemText(index, frame.label)
                for index in range(self.field.count()):
                    self.field.setItemText(index, _field_title(self.field.itemData(index)))
            self._draw()
        else:
            self.status.setText(tr("Здесь появятся поля рассчитанной задачи.", "Computed fields will appear here."))
            self.chart.update()

    def refresh_theme(self):
        self.map.refresh_theme()
        self.colorbar.update()
        self.chart.update()
        if self.map_style.show_mesh and self.views.currentWidget() is self.map_view:
            self._map_key = None
            self._draw()

    @property
    def map_style(self):
        limits, title = self._map_fields.get(self.field.currentData(), ((None, None), ""))
        return replace(self._map_defaults, limits=limits, scale_title=title)

    @map_style.setter
    def map_style(self, style):
        self._map_defaults = replace(style, limits=(None, None), scale_title="")
        self._map_fields[self.field.currentData()] = (style.limits, style.scale_title)

    def _translate_play(self):
        tooltip = (tr("Приостановить воспроизведение", "Pause playback") if self._timer.isActive()
                   else tr("Воспроизвести сохранённые кадры", "Play saved frames"))
        self.play.setToolTip(tooltip)

    def add_run(self, job):
        if any(existing.folder == job.folder for existing in self.runs):
            return
        if not frames(job.folder, job.config):
            return
        self.runs.append(job)
        self.run.addItem(_run_title(job), job.folder)
        self.run.setCurrentIndex(len(self.runs) - 1)

    def replace_runs(self, jobs, selected_folder=None, *, study=False):
        unique = {}
        for job in jobs:
            if job.folder not in unique and frames(job.folder, job.config):
                unique[job.folder] = job
        self.runs = list(unique.values())
        self._study = study
        self._current_frames.clear()
        self._cache.clear()
        self._ranges.clear()
        self._plot_variants.clear()
        self._map_key = None
        self._map_scale = None
        self._map_automatic = None
        self.colorbar.set_scale(None, "", self.map_style.ticks)
        with QSignalBlocker(self.section):
            self.section.setChecked(False)
        self.section.hide()
        self.map_options.hide()
        self.profile_inputs.hide()
        self._timer.stop()
        self.play.setText("▶")
        self._translate_play()
        with QSignalBlocker(self.run), QSignalBlocker(self.frame), QSignalBlocker(self.field):
            self.run.clear()
            self.frame.clear()
            self.field.clear()
            for job in self.runs:
                self.run.addItem(_run_title(job), job.folder)
            self.run.setCurrentIndex(-1)
        self.plot_options.setEnabled(False)
        self.chart.set_series([], "x", "")
        self.views.setCurrentWidget(self.chart)
        if self.runs:
            index = next((i for i, job in enumerate(self.runs) if job.folder == selected_folder), 0)
            self.run.setCurrentIndex(index)
        else:
            self.status.setText(tr("Здесь появятся поля рассчитанной задачи.", "Computed fields will appear here."))

    def _load_run(self):
        if self.run.currentIndex() < 0:
            return
        old = self.frame.currentData()
        self._current_frames = frames(self.runs[self.run.currentIndex()].folder, self.runs[self.run.currentIndex()].config)
        self._syncing = True
        self.frame.clear()
        for frame in self._current_frames:
            self.frame.addItem(frame.label, frame.index)
        index = self.frame.findData(old)
        if index >= 0:
            self.frame.setCurrentIndex(index)
        self._syncing = False
        self._load_fields()

    def _load_fields(self):
        if self._syncing or self.frame.currentIndex() < 0:
            return
        old = self.field.currentData()
        try:
            result = self._result(self._current_frames[self.frame.currentIndex()].path)
            self._syncing = True
            self.field.clear()
            for field in result.fields:
                self.field.addItem(_field_title(field), field)
            index = self.field.findData(old)
            if index >= 0:
                self.field.setCurrentIndex(index)
        except Exception as error:
            self.status.setText(str(error))
            return
        finally:
            self._syncing = False
        self._draw()

    def _result(self, path):
        if path not in self._cache:
            if len(self._cache) >= 12:
                self._cache.pop(next(iter(self._cache)))
            self._cache[path] = read_result(path)
        return self._cache[path]

    def _draw(self, *_args):
        if self._syncing or self.frame.currentIndex() < 0 or self.field.currentIndex() < 0:
            return
        job = self.runs[self.run.currentIndex()]
        frame = self._current_frames[self.frame.currentIndex()]
        field = self.field.currentData()
        title = _field_title(field)
        try:
            result = self._result(frame.path)
            alternatives = ([other for other in self.runs if other.config["task"] == job.config["task"]]
                            if self._study else [job])
            plot_mode = not result.cells or self.section.isChecked()
            self.section.setVisible(bool(result.cells))
            self.profile_inputs.setVisible(bool(result.cells) and plot_mode)
            self.plot_options.setVisible(plot_mode)
            self.plot_options.setEnabled(plot_mode)
            self.map_options.setVisible(not plot_mode)
            if not plot_mode:
                self._draw_map(job, alternatives, frame, field, title, result)
                return
            self._plot_variants = [(other.folder, _run_title(other)) for other in alternatives]
            series = []
            x_label = tr("x, м", "x, m")
            run_frames = [(other, self._current_frames if other is job else frames(other.folder, other.config))
                          for other in alternatives]
            for index, (other, saved) in enumerate(run_frames):
                candidate = next((f for f in saved if f.index == frame.index), None)
                if candidate is None:
                    continue
                data = self._result(candidate.path)
                if field not in data.fields:
                    continue
                if data.cells:
                    x0, y0, x1, y1 = (float(edit.text().replace(",", ".")) for edit in self.line_fields)
                    xs, ys = profile(data, field, (x0, y0), (x1, y1))
                    x_label = tr("Расстояние вдоль отрезка, м", "Distance along the line, m")
                else:
                    xs, ys = [point[0] for point in data.points], data.fields[field]
                series.append(ChartSeries(other.folder, _run_title(other), xs, ys, index))
            bounds = self._fixed_1d_bounds(run_frames, field) if not result.cells else None
            self.chart.set_series(series, x_label, title, bounds=bounds)
            self.views.setCurrentWidget(self.chart)
            self.status.setText(tr("{frame} · Кривых: {count}", "{frame} · Curves: {count}",
                                   frame=frame.label, count=len(series)))
        except Exception as error:
            self.status.setText(str(error))

    def _draw_map(self, job, alternatives, frame, field, title, result):
        style = self.map_style
        automatic = self._automatic_map_range(job, alternatives, field, style)
        if automatic is None:
            finite = [value for value in result.fields[field] if math.isfinite(value)]
            if not finite:
                raise ValueError(tr("Поле не содержит конечных значений.", "The field has no finite values."))
            automatic = min(finite), max(finite)
        key = (frame.path, field, style, automatic)
        self.views.setCurrentWidget(self.map_view)
        if self._map_key != key:
            self._map_scale = self.map.show_field(
                result, field, style=style, automatic=automatic, fit=self._map_scale is None,
            )
            self._map_key = key
            self._map_automatic = automatic
        self.colorbar.set_scale(self._map_scale, style.scale_title or title, style.ticks)
        self.status.setText(f"{frame.label} · {title}")

    def _automatic_map_range(self, job, alternatives, field, style):
        mode = style.auto_range
        if mode == "frame" or all(limit is not None for limit in style.limits):
            return None
        ranges = []
        for run in alternatives if mode == "study" else (job,):
            saved = self._current_frames if run is job else frames(run.folder, run.config)
            limits = self._run_ranges(run, saved)
            if field in limits:
                ranges.append(limits[field])
        if ranges:
            return min(low for low, _ in ranges), max(high for _, high in ranges)
        return None

    def _run_ranges(self, run, saved):
        if run.folder not in self._ranges:
            self._ranges[run.folder] = result_ranges(frame.path for frame in saved)
        return self._ranges[run.folder]

    def _fixed_1d_bounds(self, run_frames, field):
        x_limits, y_limits = [], []
        for run, saved in run_frames:
            limits = self._run_ranges(run, saved)
            if "x" in limits and field in limits:
                x_limits.append(limits["x"])
                y_limits.append(limits[field])
        if y_limits:
            return (
                (min(low for low, _ in x_limits), max(high for _, high in x_limits)),
                (min(low for low, _ in y_limits), max(high for _, high in y_limits)),
            )
        return None

    def _edit_plot(self):
        dialog = _PlotSettings(self.chart, self._plot_variants, self.controls)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.chart.set_appearance(dialog.appearance, dialog.series_styles)

    def _edit_map(self):
        automatic = self._map_automatic or (0.0, 1.0)
        title = _field_title(self.field.currentData())
        dialog = _MapSettings(self.map_style, automatic, title, self._study, self.controls)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.map_style = dialog.appearance
            self._draw()

    def _next_frame(self):
        if self.frame.count():
            self.frame.setCurrentIndex((self.frame.currentIndex() + 1) % self.frame.count())

    def _play_pause(self):
        if self._timer.isActive():
            self._timer.stop()
            self.play.setText("▶")
        elif self.frame.count() > 1:
            self._timer.start()
            self.play.setText("⏸")
        self._translate_play()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(self.controls, tr("Сохранить изображение", "Save image"),
                                              "result.png", "PNG (*.png)")
        if not path:
            return
        target = Path(path).with_suffix(".png")
        view = self.views.currentWidget()
        saved = self.chart.save_png(target) if view is self.chart else view.grab().save(str(target))
        if not saved:
            QMessageBox.warning(self.controls, tr("Экспорт", "Export"),
                                tr("Изображение не удалось сохранить.", "The image could not be saved."))


def _line_styles(*, inherit=False):
    combo = QComboBox()
    if inherit:
        combo.addItem(tr("Общий стиль", "Use common style"), "")
    for key, ru, en, _ in LINE_STYLES:
        combo.addItem(tr(ru, en), key)
    return combo


def _read_limits(fields):
    texts = [field.text().strip().replace(",", ".") for field in fields]
    low, high = (float(text) if text else None for text in texts)
    if any(value is not None and not math.isfinite(value) for value in (low, high)):
        raise ValueError
    return low, high


class _MapSettings(QDialog):
    def __init__(self, style, automatic, title, study, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Цветовая шкала 2D", "2D color map"))
        self.resize(570, 390)
        self._automatic = automatic
        self._title = title
        layout = QVBoxLayout(self)
        body = QHBoxLayout()
        form = QFormLayout()
        self.palette = QComboBox()
        for key, ru, en in COLOR_MAPS:
            self.palette.addItem(tr(ru, en), key)
        self.auto_range = QComboBox()
        self.auto_range.addItem(tr("Текущий кадр", "Current frame"), "frame")
        self.auto_range.addItem(tr("Все кадры расчёта", "All frames in the run"), "run")
        if study:
            self.auto_range.addItem(tr("Все варианты серии", "All runs in the study"), "study")
        self.low, self.high, self.scale_title = QLineEdit(), QLineEdit(), QLineEdit()
        self.low.setPlaceholderText(tr("Авто", "Auto"))
        self.high.setPlaceholderText(tr("Авто", "Auto"))
        self.scale_title.setPlaceholderText(title)
        self.ticks = QSpinBox()
        self.ticks.setRange(2, 9)
        self.reverse = QCheckBox(tr("Развернуть палитру", "Reverse palette"))
        self.show_mesh = QCheckBox(tr("Показывать контуры элементов", "Show element outlines"))
        for labels, editor in (
            (("Палитра", "Palette"), self.palette), (("Автодиапазон", "Automatic range"), self.auto_range),
            (("Минимум", "Minimum"), self.low), (("Максимум", "Maximum"), self.high),
            (("Подпись шкалы", "Scale title"), self.scale_title), (("Число делений", "Tick count"), self.ticks),
        ):
            form.addRow(tr(*labels), editor)
        form.addRow(self.reverse)
        form.addRow(self.show_mesh)
        body.addLayout(form, 1)
        self.preview = ColorBar()
        body.addWidget(self.preview)
        layout.addLayout(body, 1)
        self.error = QLabel()
        self.error.setStyleSheet(f"color: {theme_color('warning')}")
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        self._load(style)
        for signal in (self.palette.currentIndexChanged, self.auto_range.currentIndexChanged, self.low.textChanged,
                       self.high.textChanged, self.scale_title.textChanged, self.ticks.valueChanged, self.reverse.toggled):
            signal.connect(self._preview)
        standard = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(standard.Ok | standard.Cancel | standard.RestoreDefaults)
        buttons.accepted.connect(self._accept_settings)
        buttons.rejected.connect(self.reject)
        buttons.button(standard.RestoreDefaults).clicked.connect(lambda: self._load(MapStyle()))
        layout.addWidget(buttons)

    def _load(self, style):
        self.palette.setCurrentIndex(self.palette.findData(style.palette))
        index = self.auto_range.findData(style.auto_range)
        self.auto_range.setCurrentIndex(index if index >= 0 else self.auto_range.findData("run"))
        for editor, value in zip((self.low, self.high), style.limits):
            editor.setText("" if value is None else repr(value))
        self.scale_title.setText(style.scale_title)
        self.ticks.setValue(style.ticks)
        self.reverse.setChecked(style.reverse)
        self.show_mesh.setChecked(style.show_mesh)
        self.error.hide()
        self._preview()

    def _settings(self):
        try:
            low, high = _read_limits((self.low, self.high))
        except ValueError:
            raise ValueError(tr("Для границ шкалы нужны конечные числа.",
                                "Enter finite numbers for the color limits.")) from None
        if low is not None and high is not None and low >= high:
            raise ValueError(tr("Минимум должен быть меньше максимума.", "The minimum must be less than the maximum."))
        return MapStyle(
            palette=self.palette.currentData(), limits=(low, high), auto_range=self.auto_range.currentData(),
            reverse=self.reverse.isChecked(), ticks=self.ticks.value(), show_mesh=self.show_mesh.isChecked(),
            scale_title=self.scale_title.text().strip(),
        )

    def _preview(self, *_args):
        try:
            style = self._settings()
        except ValueError:
            return
        scale = make_color_scale(self._automatic, style)
        self.preview.set_scale(scale, style.scale_title or self._title, style.ticks)
        self.error.hide()

    def _accept_settings(self):
        try:
            self.appearance = self._settings()
        except ValueError as error:
            self.error.setText(str(error))
            self.error.show()
            return
        self.accept()


class _PlotSettings(QDialog):
    def __init__(self, chart, variants, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Настройки графика", "Plot settings"))
        self.resize(680, 410)
        self.series_styles = dict(chart.series_styles)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._appearance_page(chart), tr("Оформление", "Appearance"))
        self.tabs.addTab(self._axes_page(), tr("Границы осей", "Axis limits"))
        self.tabs.addTab(self._curves_page(variants), tr("Кривые", "Curves"))
        layout.addWidget(self.tabs)
        self.error = QLabel()
        self.error.setStyleSheet(f"color: {theme_color('warning')}")
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)

        self._load(chart.appearance, chart.series_styles)
        standard = QDialogButtonBox.StandardButton
        buttons = QDialogButtonBox(standard.Ok | standard.Cancel | standard.RestoreDefaults)
        buttons.accepted.connect(self._accept_settings)
        buttons.rejected.connect(self.reject)
        buttons.button(standard.RestoreDefaults).clicked.connect(lambda: self._load(ChartStyle(), {}))
        layout.addWidget(buttons)

    def _appearance_page(self, chart):
        page = QWidget()
        form = QFormLayout(page)
        self.title, self.x_label, self.y_label = QLineEdit(), QLineEdit(), QLineEdit()
        self.x_label.setPlaceholderText(chart.x_label)
        self.y_label.setPlaceholderText(chart.y_label)
        self.label_size = QSpinBox()
        self.label_size.setRange(10, 18)
        self.label_size.setSuffix(" pt")
        self.line_width = QDoubleSpinBox()
        self.line_width.setRange(0.75, 6.0)
        self.line_width.setSingleStep(0.25)
        self.line_style = _line_styles()
        self.grid = QCheckBox(tr("Показывать сетку", "Show grid"))
        self.legend = QCheckBox(tr("Показывать легенду", "Show legend"))
        for labels, editor in (
            (("Заголовок", "Title"), self.title), (("Подпись оси X", "X-axis label"), self.x_label),
            (("Подпись оси Y", "Y-axis label"), self.y_label), (("Размер подписей", "Label size"), self.label_size),
            (("Толщина линии", "Line width"), self.line_width), (("Общий стиль линии", "Common line style"), self.line_style),
        ):
            form.addRow(tr(*labels), editor)
        form.addRow(self.grid)
        form.addRow(self.legend)
        return page

    def _axes_page(self):
        page = QWidget()
        form = QFormLayout(page)
        hint = QLabel(tr("Пустая граница рассчитывается автоматически по сохранённым данным.",
                         "Leave a limit empty to calculate it from the saved data."))
        hint.setWordWrap(True)
        form.addRow(hint)
        self.axes = {}
        for axis in ("X", "Y"):
            editors = QHBoxLayout()
            fields = [QLineEdit(), QLineEdit()]
            for field, label in zip(fields, (tr("Минимум (авто)", "Minimum (auto)"),
                                              tr("Максимум (авто)", "Maximum (auto)"))):
                field.setPlaceholderText(label)
                editors.addWidget(field)
            self.axes[axis] = fields
            form.addRow(axis, editors)
        return page

    def _curves_page(self, variants):
        page = QWidget()
        layout = QVBoxLayout(page)
        hint = QLabel(tr("Пустая подпись сохраняет имя варианта. Пустой цвет следует выбранной теме.",
                         "An empty label keeps the run name. An empty color follows the selected theme."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        table = QTableWidget(len(variants), 4)
        table.setHorizontalHeaderLabels((
            tr("Вариант", "Run"), tr("Подпись", "Label"), tr("Цвет", "Color"), tr("Стиль", "Style"),
        ))
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().hide()
        for column in (0, 1, 2, 3):
            table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        self.curves = {}
        for index, (key, name) in enumerate(variants):
            item = QTableWidgetItem(f"{index + 1}. {name}")
            item.setToolTip(str(key))
            table.setItem(index, 0, item)
            label = QLineEdit()
            label.setPlaceholderText(name)
            color = QLineEdit()
            color.setPlaceholderText(tr("Авто", "Auto"))
            color_row = QWidget()
            color_layout = QHBoxLayout(color_row)
            color_layout.setContentsMargins(1, 1, 1, 1)
            color_layout.addWidget(color)
            choose = button("…", lambda _, edit=color, i=index: self._choose_color(edit, i))
            choose.setToolTip(tr("Выбрать цвет кривой", "Choose curve color"))
            color_layout.addWidget(choose)
            style = _line_styles(inherit=True)
            self.curves[key] = label, color, style
            table.setCellWidget(index, 1, label)
            table.setCellWidget(index, 2, color_row)
            table.setCellWidget(index, 3, style)
            table.setRowHeight(index, max(table.rowHeight(index), color_row.sizeHint().height() + 2))
        layout.addWidget(table)
        return page

    def _choose_color(self, editor, index):
        initial = QColor(editor.text())
        if not initial.isValid():
            initial = QColor(PALETTE[index % len(PALETTE)])
        color = QColorDialog.getColor(initial, self, tr("Цвет кривой", "Curve color"),
                                     QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if color.isValid():
            editor.setText(color.name())

    def _load(self, appearance, series_styles):
        self.title.setText(appearance.title)
        self.x_label.setText(appearance.x_label)
        self.y_label.setText(appearance.y_label)
        self.label_size.setValue(appearance.label_size)
        self.line_width.setValue(appearance.line_width)
        self.line_style.setCurrentIndex(self.line_style.findData(appearance.line_style))
        self.grid.setChecked(appearance.show_grid)
        self.legend.setChecked(appearance.show_legend)
        for axis, limits in (("X", appearance.x_limits), ("Y", appearance.y_limits)):
            for field, value in zip(self.axes[axis], limits):
                field.setText("" if value is None else repr(value))
        for key, (label, color, style) in self.curves.items():
            curve = series_styles.get(key, SeriesStyle())
            label.setText(curve.label)
            color.setText(curve.color)
            style.setCurrentIndex(style.findData(curve.line_style))
        self.error.hide()

    def _axis_values(self, axis):
        try:
            low, high = _read_limits(self.axes[axis])
        except ValueError:
            raise ValueError(tr("Для оси {axis} нужны конечные числа.", "Enter finite numbers for the {axis} axis.",
                                axis=axis)) from None
        if low is not None and high is not None and low >= high:
            raise ValueError(tr("Минимум по оси {axis} должен быть меньше максимума.",
                                "The {axis}-axis minimum must be less than its maximum.", axis=axis))
        return low, high

    def _accept_settings(self):
        try:
            x_limits, y_limits = self._axis_values("X"), self._axis_values("Y")
        except ValueError as error:
            self.tabs.setCurrentIndex(1)
            self.error.setText(str(error))
            self.error.show()
            return
        updated = dict(self.series_styles)
        for number, (key, (label, color, style)) in enumerate(self.curves.items(), 1):
            text = color.text().strip()
            value = QColor(text)
            if text and not value.isValid():
                self.tabs.setCurrentIndex(2)
                self.error.setText(tr("Проверьте цвет варианта {number}.", "Check the color for run {number}.",
                                      number=number))
                self.error.show()
                return
            entry = SeriesStyle(label.text().strip(), value.name() if text else "", style.currentData())
            if entry != SeriesStyle():
                updated[key] = entry
            else:
                updated.pop(key, None)
        self.series_styles = updated
        self.appearance = ChartStyle(
            title=self.title.text().strip(), x_label=self.x_label.text().strip(), y_label=self.y_label.text().strip(),
            label_size=self.label_size.value(), line_width=self.line_width.value(), show_grid=self.grid.isChecked(),
            show_legend=self.legend.isChecked(), x_limits=x_limits, y_limits=y_limits, line_style=self.line_style.currentData(),
        )
        self.accept()
