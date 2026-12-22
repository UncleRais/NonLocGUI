"""Switchable workbench palettes shared by Qt widgets and custom plots."""

import re
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette


DEFAULT_THEME = "dark"
THEMES = (
    ("light", "Светлая", "Light"),
    ("dark", "Тёмная", "Dark"),
    ("graphite", "Графит", "Graphite"),
    ("ocean", "Океан", "Ocean"),
    ("forest", "Лес", "Forest"),
    ("plum", "Слива", "Plum"),
    ("paper", "Бумага", "Paper"),
)

_BASES = {
    # Workbench, panel, input, plot, ink, muted, accent, accent ink, selection, selected ink.
    "light": ("#edf3f9", "#f8fbfe", "#ffffff", "#f8fbff", "#21364d", "#526a83",
              "#007182", "#ffffff", "#c9eaf0", "#163c47"),
    "dark": ("#111822", "#1a2431", "#141d29", "#101720", "#e7edf4", "#90a2b6",
             "#61dbcb", "#0d2325", "#236461", "#f2fffe"),
    "graphite": ("#171719", "#252426", "#1d1c1f", "#121214", "#f1eee9", "#b9b3aa",
                 "#f3b85c", "#302310", "#62462a", "#fff4db"),
    "ocean": ("#10232d", "#173643", "#102b37", "#0d2029", "#e5f8fa", "#a5cad5",
              "#60d9ed", "#0c2832", "#1b6475", "#e9fcff"),
    "forest": ("#17251f", "#24392d", "#192e23", "#13231b", "#edf7ed", "#b3c7b1",
               "#ade586", "#203819", "#365c39", "#f2ffed"),
    "plum": ("#241b30", "#352743", "#2a2037", "#21182c", "#f8effa", "#cbb7d4",
             "#dfadfc", "#331b43", "#674781", "#fdf1ff"),
    "paper": ("#f1e7d6", "#faf2e4", "#fffbf3", "#fbf4e6", "#403426", "#715d46",
              "#895029", "#ffffff", "#ecd1b0", "#503221"),
}

_DARK_SERIES = ("#65bafa", "#ffb36d", "#61dbcb", "#f89cbf", "#bcabfa", "#dbdc83", "#f78d83", "#80d1e6")
_LIGHT_SERIES = ("#006cb2", "#b5490c", "#006e63", "#a72964", "#6043a5", "#687400", "#b03733", "#00718b")
SERIES_COLORS = list(_DARK_SERIES)

_DARK_DETAILS = {
    "heading": "#f1f6fb", "border": "#2c3a4b", "navigation": "#c6d4e1",
    "row_hover": "#27374a", "active_row": "#204346", "active_text": "#e6fffb",
    "button": "#233247", "button_text": "#edf4fa", "button_border": "#3b4c62",
    "button_hover": "#2c4056", "hover_border": "#587088", "button_pressed": "#1b2939",
    "accent_hover": "#86e8db", "accent_pressed": "#49bdaf", "accent_focus": "#c7fff6",
    "disabled": "#8493a6", "disabled_fill": "#1a2330", "disabled_border": "#2c3948",
    "input_border": "#394c61", "popup": "#1d2a3a", "popup_border": "#526a83", "popup_hover": "#2a4056",
    "group_border": "#334356", "group_title": "#c8d9e9", "alt_input": "#182432",
    "tab": "#1b2532", "tab_text": "#a9b9c9", "tab_hover": "#26374b",
    "header": "#253346", "console": "#0d151e", "console_text": "#cee1ed",
    "plot_border": "#2d3b4c", "plot_grid": "#273545", "plot_text": "#c8d5e2", "plot_muted": "#8fa3b9",
    "mesh_line": "#657a92", "mesh_boundary": "#b4c6d9", "mesh_selected": "#ff9cb0", "mesh_unmarked": "#879ab0",
    "splitter": "#263447", "splitter_hover": "#477687", "menu_text": "#dbe7f2",
    "menu_border": "#2b3a4c", "menu_hover": "#27394d", "menu_rule": "#3a4b61",
    "tooltip": "#26384d", "tooltip_border": "#617991", "status": "#a8bbce", "status_border": "#283649",
    "scroll": "#425973", "scroll_hover": "#64849f",
}


def _blend(first, second, weight):
    channels = [round(int(first[i:i+2], 16) * (1 - weight) + int(second[i:i+2], 16) * weight) for i in (1, 3, 5)]
    return "#" + "".join(f"{value:02x}" for value in channels)


def _colors(theme_id):
    window, panel, base, plot, ink, muted, accent, accent_ink, selection, selected_ink = _BASES[theme_id]
    light = theme_id in ("light", "paper")
    panel_tint = _blend(panel, ink, 0.07)
    hover = _blend(panel, accent, 0.16)
    border = _blend(panel, ink, 0.20)
    colors = {
        "window": window, "panel": panel, "base": base, "plot": plot, "ink": ink, "muted": muted,
        "accent": accent, "accent_ink": accent_ink, "selection": selection, "selected_ink": selected_ink,
        "heading": ink, "border": border, "navigation": ink,
        "row_hover": hover, "active_row": selection, "active_text": selected_ink,
        "button": panel_tint, "button_text": ink, "button_border": border,
        "button_hover": hover, "hover_border": _blend(border, accent, 0.35), "button_pressed": _blend(panel, ink, 0.12),
        "accent_hover": _blend(accent, ink, 0.13), "accent_pressed": _blend(accent, window, 0.18),
        "accent_focus": _blend(accent, ink, 0.45),
        "disabled": _blend(muted, base, 0.24), "disabled_fill": _blend(base, panel, 0.65), "disabled_border": border,
        "input_border": border, "popup": panel, "popup_border": _blend(panel, ink, 0.40), "popup_hover": hover,
        "group_border": border, "group_title": ink, "alt_input": _blend(base, ink, 0.05),
        "tab": panel_tint, "tab_text": muted, "tab_hover": hover,
        "header": panel_tint, "console": plot, "console_text": ink,
        "plot_border": border, "plot_grid": _blend(plot, ink, 0.14), "plot_text": ink, "plot_muted": muted,
        "mesh_line": _blend(plot, ink, 0.50), "mesh_boundary": ink,
        "mesh_selected": "#a81e54" if light else "#ff9cb0", "mesh_unmarked": muted,
        "splitter": border, "splitter_hover": _blend(border, accent, 0.45), "menu_text": ink,
        "menu_border": border, "menu_hover": hover, "menu_rule": border,
        "tooltip": panel_tint, "tooltip_border": _blend(panel, ink, 0.35), "status": muted, "status_border": border,
        "scroll": _blend(panel, ink, 0.36), "scroll_hover": _blend(panel, ink, 0.56),
        "warning": "#a62032" if light else "#ff9b9f", "visited": "#684297" if light else "#c3a8fa",
        "validation_ok": "#176641" if light else "#84dfa5",
    }
    if theme_id == DEFAULT_THEME:
        colors.update(_DARK_DETAILS)
    return colors


_active_colors = _colors(DEFAULT_THEME)


def theme_color(name):
    return _active_colors[name]


_PALETTE = {
    QPalette.ColorRole.Window: "window",
    QPalette.ColorRole.WindowText: "ink",
    QPalette.ColorRole.Base: "base",
    QPalette.ColorRole.AlternateBase: "alt_input",
    QPalette.ColorRole.ToolTipBase: "tooltip",
    QPalette.ColorRole.ToolTipText: "heading",
    QPalette.ColorRole.Text: "ink",
    QPalette.ColorRole.Button: "button",
    QPalette.ColorRole.ButtonText: "button_text",
    QPalette.ColorRole.BrightText: "warning",
    QPalette.ColorRole.Light: "hover_border",
    QPalette.ColorRole.Midlight: "border",
    QPalette.ColorRole.Mid: "button",
    QPalette.ColorRole.Dark: "tab",
    QPalette.ColorRole.Shadow: "plot",
    QPalette.ColorRole.Highlight: "selection",
    QPalette.ColorRole.HighlightedText: "selected_ink",
    QPalette.ColorRole.PlaceholderText: "muted",
    QPalette.ColorRole.Link: "accent",
    QPalette.ColorRole.LinkVisited: "visited",
}


_STYLE = """
QMainWindow { background: @window; }
QLabel#wordmark { color: @heading; font-size: 23pt; font-weight: 700; }
QLabel#fieldHint { color: @muted; }
QFrame#welcomeCard { background: @panel; border: 1px solid @input_border; border-radius: 16px; }
QLabel#welcomeTitle { color: @heading; font-size: 27pt; font-weight: 700; }
QLabel#welcomeSubtitle { color: @ink; font-size: 12pt; }
QLabel#exampleTitle { color: @heading; font-size: 16pt; font-weight: 700; }
QLabel#exampleHeading, QLabel#validationHeading { color: @heading; font-weight: 700; }
QLabel#validationStatus { font-weight: 700; }
QLabel#validationStatus[status="configured"], QLabel#validationReady { color: @validation_ok; }
QLabel#validationStatus[status="error"] { color: @warning; }
QLabel#geometryError { color: @warning; }
QListWidget#examplesList::item { padding: 9px 10px; }
QWidget#sidebar { background: @panel; border: 1px solid @border; border-radius: 9px; }
QScrollArea#sidebarScroll, QScrollArea#sidebarScroll > QWidget#qt_scrollarea_viewport {
    background: transparent;
    border: 0;
}
QListWidget#navigation {
    background: transparent;
    border: none;
    outline: none;
}
QListWidget#navigation::item {
    border: 1px solid transparent;
    border-left: 3px solid transparent;
    border-radius: 5px;
    color: @navigation;
    padding: 6px 10px;
    margin: 1px 0;
}
QListWidget#navigation::item:hover { background: @row_hover; color: @heading; }
QListWidget#navigation::item:selected {
    background: @active_row;
    border-left-color: @accent;
    color: @active_text;
}
QListWidget#navigation::item:selected:focus { border-color: @accent; }

QPushButton {
    background: @button;
    color: @button_text;
    border: 1px solid @button_border;
    border-radius: 5px;
    padding: 6px 10px;
}
QPushButton:hover { background: @button_hover; border-color: @hover_border; }
QPushButton:pressed { background: @button_pressed; }
QPushButton:focus { border-color: @accent; }
QPushButton#primary {
    color: @accent_ink;
    background: @accent;
    border-color: @accent;
    font-weight: 700;
}
QPushButton#primary:hover { background: @accent_hover; border-color: @accent_hover; }
QPushButton#primary:pressed { background: @accent_pressed; border-color: @accent_pressed; }
QPushButton#primary:focus { border-color: @accent_focus; }
QPushButton:disabled, QPushButton#primary:disabled {
    color: @disabled;
    background: @disabled_fill;
    border-color: @disabled_border;
}

QLineEdit, QPlainTextEdit, QComboBox {
    background: @base;
    color: @ink;
    border: 1px solid @input_border;
    border-radius: 5px;
    padding: 4px 6px;
    selection-color: @selected_ink;
    selection-background-color: @selection;
}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: @accent; }
QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled {
    background: @disabled_fill;
    border-color: @disabled_border;
    color: @disabled;
}
QComboBox { padding-right: 24px; }
QComboBox[defaultValue="true"]:enabled { color: @muted; }
QComboBox QAbstractItemView, QListView#comboPopup {
    background: @popup;
    color: @ink;
    border: 1px solid @popup_border;
    border-radius: 5px;
    outline: none;
    padding: 2px;
    selection-color: @selected_ink;
    selection-background-color: @selection;
}
QListView#comboPopup::item { padding: 4px 7px; }
QListView#comboPopup::item:hover { background: @popup_hover; }
QListView#comboPopup::item:selected { background: @selection; color: @selected_ink; }
QListView#comboPopup::item:disabled { color: @disabled; }

QGroupBox {
    border: 1px solid @group_border;
    border-radius: 6px;
    font-weight: 600;
    margin-top: 10px;
    padding-top: 6px;
}
QGroupBox::title { color: @group_title; subcontrol-origin: margin; left: 8px; padding: 0 4px; }
QGroupBox::title:disabled { color: @disabled; }
QCheckBox:disabled, QRadioButton:disabled { color: @disabled; }
QTabWidget::pane { border: 1px solid @group_border; border-radius: 5px; }
QTabBar::tab {
    background: @tab;
    color: @tab_text;
    border: 1px solid @group_border;
    padding: 5px 9px;
}
QTabBar::tab:hover { color: @heading; background: @tab_hover; }
QTabBar::tab:selected { color: @active_text; border-bottom: 2px solid @accent; background: @active_row; }

QTableView {
    background: @base;
    alternate-background-color: @alt_input;
    border: 1px solid @group_border;
    border-radius: 5px;
    gridline-color: @border;
    selection-background-color: @selection;
    selection-color: @selected_ink;
}
QHeaderView::section, QTableCornerButton::section {
    background: @header;
    color: @group_title;
    border: 0;
    padding: 5px;
}
QPlainTextEdit#console {
    background: @console;
    color: @console_text;
    border-color: @group_border;
    font-family: "%MONO%";
    font-size: 9.5pt;
}
QGraphicsView { border: 1px solid @plot_border; border-radius: 6px; }
QProgressBar#runProgress {
    border: 1px solid #486852;
    border-radius: 4px;
    background: #24352b;
    color: #ffffff;
    min-height: 16px;
    text-align: center;
}
QProgressBar#runProgress::chunk { background: #187744; border-radius: 3px; }
QSplitter::handle { background: @splitter; border-radius: 2px; }
QSplitter::handle:hover { background: @splitter_hover; }
QSplitter::handle:horizontal { width: 6px; }
QSplitter::handle:vertical { height: 6px; }

QMenuBar { background: @base; color: @menu_text; border-bottom: 1px solid @menu_border; }
QMenuBar::item { padding: 5px 9px; background: transparent; }
QMenuBar::item:selected { background: @menu_hover; }
QMenu { background: @popup; color: @ink; border: 1px solid @popup_border; padding: 3px; }
QMenu::item { padding: 5px 20px 5px 9px; }
QMenu::item:selected { background: @selection; color: @selected_ink; }
QMenu::item:disabled { color: @disabled; }
QMenu::separator { height: 1px; background: @menu_rule; margin: 3px 6px; }
QToolTip { background: @tooltip; color: @heading; border: 1px solid @tooltip_border; padding: 4px; }
QStatusBar { background: @window; color: @status; border-top: 1px solid @status_border; }
QStatusBar::item { border: none; }

QScrollBar:vertical, QScrollBar:horizontal { background: @base; border: none; margin: 0; }
QScrollBar:vertical { width: 10px; }
QScrollBar:horizontal { height: 10px; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background: @scroll;
    border: 2px solid @base;
    border-radius: 5px;
}
QScrollBar::handle:vertical { min-height: 23px; }
QScrollBar::handle:horizontal { min-width: 23px; }
QScrollBar::handle:hover { background: @scroll_hover; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


def apply_theme(app, theme_id=DEFAULT_THEME):
    global _active_colors
    if theme_id not in _BASES:
        theme_id = DEFAULT_THEME
    _active_colors = _colors(theme_id)
    SERIES_COLORS[:] = _LIGHT_SERIES if theme_id in ("light", "paper") else _DARK_SERIES

    if app.style().objectName().lower() != "fusion":
        app.setStyle("Fusion")
    palette = QPalette()
    for role, name in _PALETTE.items():
        palette.setColor(role, QColor(theme_color(name)))
    palette.setColor(QPalette.ColorRole.Accent, QColor(theme_color("accent")))
    for role in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText,
                 QPalette.ColorRole.PlaceholderText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(theme_color("disabled")))
    app.setPalette(palette)

    families = set(QFontDatabase.families())
    fallback = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont).family()
    family = next((name for name in ("Inter", "Segoe UI", "Ubuntu", "DejaVu Sans") if name in families), fallback)
    mono_fallback = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
    mono = next((name for name in ("Cascadia Mono", "Consolas", "Ubuntu Mono", "DejaVu Sans Mono") if name in families),
                mono_fallback)
    app.setFont(QFont(family, 10))
    style = re.sub(r"@([a-z_]+)", lambda match: theme_color(match[1]), _STYLE)
    app.setStyleSheet(style.replace("%MONO%", mono))
