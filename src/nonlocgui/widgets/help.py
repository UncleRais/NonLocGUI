"""Show the bundled Markdown documentation inside the desktop workbench."""

from __future__ import annotations

from html import escape
import json
import os
from pathlib import Path
import re
import sys

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPalette
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout
from latex2mathml.converter import convert as latex_to_mathml
from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.dollarmath import dollarmath_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.lexers.data import JsonLexer
from pygments.token import Error, Keyword
from pygments.util import ClassNotFound

from nonlocgui.i18n import tr
from nonlocgui.paths import RESOURCES


_GUIDE = "GUI.md"
_GUIDE_HEADINGS = ("Руководство пользователя", "User guide")
_MATH_FONT = "assets/STIXTwoMath-Regular.ttf"
_TEXT_BOLD = re.compile(r"\\text\s*\{\s*(\\textbf\s*\{[^{}]*\})\s*\}")
_JSON_PLACEHOLDER = re.compile(r"<[A-Za-z][A-Za-z0-9_|\[\],. ]*>|\.\.\.")
_CHAPTERS = (
    (("Запуск решателя без GUI", "Running the solver without the GUI"), (
        ("README.md", ("Сборка и запуск NonLocFEM", "Building and running NonLocFEM")),
        ("documents/config/config_structure.md", ("Конфигурация JSON", "JSON configuration")),
        ("documents/config/math_expressions.md", ("Математические выражения", "Mathematical expressions")),
    )),
    (("Теория", "Theory"), (
        ("documents/theory/thermal.md", ("Теплопроводность", "Heat transfer")),
        ("documents/theory/mechanical.md", ("Механика", "Mechanics")),
        ("documents/theory/nonlocal_operator.md", ("Нелокальный оператор", "Nonlocal operator")),
    )),
)


def _slug(text: str) -> str:
    return re.sub(r"[^\w-]", "", text.strip().casefold().replace(" ", "-"))


def _guide_section(markdown: str) -> str:
    heading = "## " + tr(*_GUIDE_HEADINGS)
    _, found, content = markdown.partition(f"\n{heading}\n")
    return heading + "\n" + content.split("\n## ", 1)[0] if found else markdown


def _math(tex, options):
    try:
        # A standalone text style also works without an enclosing \text.
        normalized = _TEXT_BOLD.sub(r"\1", tex)
        return latex_to_mathml(normalized, display="block" if options["display_mode"] else "inline")
    except Exception:
        # A malformed equation should leave the rest of the article readable.
        return f'<code class="math-source">{escape(tex)}</code>'


def _image(renderer, tokens, index, options, env):
    token = tokens[index]
    if QUrl(token.attrGet("src") or "").scheme() in ("http", "https"):
        return escape(token.content)
    return renderer.image(tokens, index, options, env)


class _HelpJsonLexer(JsonLexer):
    def get_tokens_unprocessed(self, text):
        skip_until = 0
        for index, token, value in super().get_tokens_unprocessed(text):
            if index < skip_until:
                continue
            placeholder = _JSON_PLACEHOLDER.match(text, index) if token is Error else None
            if placeholder:
                skip_until = placeholder.end()
                yield index, Keyword.Type, placeholder.group()
            else:
                yield index, token, value


def _render_markdown(markdown: str, palette: QPalette, math_font: Path) -> str:
    background = palette.color(QPalette.ColorRole.Base)
    text = palette.color(QPalette.ColorRole.Text).name()
    border = palette.color(QPalette.ColorRole.Mid).name()
    link = palette.color(QPalette.ColorRole.Link).name()
    formatter = HtmlFormatter(nowrap=True, style="monokai" if background.lightness() < 128 else "friendly")

    def code(source, language, _attributes):
        if language:
            try:
                lexer = _HelpJsonLexer() if language.lower() == "json" else get_lexer_by_name(language)
                return f'<pre class="highlight"><code>{highlight(source, lexer, formatter)}</code></pre>'
            except ClassNotFound:
                pass
        return ""

    parser = MarkdownIt("commonmark", {"html": True, "highlight": code}).enable(("table", "strikethrough"))
    parser.use(anchors_plugin, min_level=1, max_level=6, slug_func=_slug)
    parser.use(dollarmath_plugin, renderer=_math)
    parser.add_render_rule("image", _image)
    body = parser.render(markdown)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src file: data:; font-src file:; style-src 'unsafe-inline'">
<style>
    @font-face {{ font-family: Help Math; src: url("{math_font.as_uri()}") format("truetype"); }}
    html {{ color-scheme: {"dark" if background.lightness() < 128 else "light"}; }}
    body {{ background: {background.name()}; color: {text}; font: 15px/1.55 system-ui, sans-serif;
            margin: 1.35rem auto; max-width: 66rem; padding: 0 1.5rem 2rem; overflow-wrap: anywhere; }}
    h1, h2, h3 {{ line-height: 1.25; }}
    a {{ color: {link}; }}
    pre {{ overflow-x: auto; padding: .85rem; border: 1px solid {border}; border-radius: .35rem; }}
    code {{ font-family: ui-monospace, Consolas, monospace; }}
    details {{ border-left: 2px solid {border}; padding: 0 .8rem; margin: .8rem 0; }}
    summary {{ cursor: pointer; font-weight: 600; }}
    img {{ max-width: 100%; height: auto; vertical-align: middle; box-sizing: border-box;
           background: #fff; border-radius: .35rem; padding: .55rem; }}
    table {{ border-collapse: collapse; }}
    th, td {{ border: 1px solid {border}; padding: .25rem .55rem; }}
    math {{ font-family: "Help Math", "Cambria Math", math; }}
    mtext[mathvariant="bold"] {{ font-weight: 700; }}
    .math.block {{ overflow-x: auto; overflow-y: hidden; padding: .55em 0; margin: .6rem 0; }}
    {formatter.get_style_defs('.highlight')}
</style></head><body>{body}</body></html>"""


class _HelpPage(QWebEnginePage):
    def __init__(self, open_link, parent):
        super().__init__(parent)
        self._open_link = open_link

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if navigation_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            self._open_link(url)
            return False
        return url.scheme() in ("data", "about")


class HelpWindow(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        parent.installEventFilter(self)
        self.setObjectName("solverHelp")
        self.resize(930, 670)
        self._root = RESOURCES
        self._items = {}
        self._labels = []
        self._current_path = None
        self._pending_anchor = ""

        layout = QVBoxLayout(self)
        split = QSplitter()
        self.sections = QTreeWidget()
        self.sections.setHeaderHidden(True)
        self.sections.setMinimumWidth(220)
        self.sections.setStyleSheet("QTreeWidget { font-size: 11pt; } QTreeWidget::item { padding: 6px 4px; }")
        if sys.platform == "linux" and os.environ.get("WSL_DISTRO_NAME"):
            # WSLg's compositor does not always share Chromium's GPU buffers.
            flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
            if "--disable-gpu" not in flags.split():
                os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{flags} --disable-gpu".strip()
            if os.geteuid() == 0:
                os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
        self.browser = QWebEngineView()
        self.browser.setPage(_HelpPage(self._open_link, self.browser))
        self.browser.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        self.browser.loadFinished.connect(self._article_loaded)
        split.addWidget(self.sections)
        split.addWidget(self.browser)
        split.setStretchFactor(1, 1)
        split.setSizes([274, 656])
        layout.addWidget(split, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self._close = buttons.button(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

        guide = self._add_section(self.sections, _GUIDE_HEADINGS, _GUIDE)
        for title, articles in _CHAPTERS:
            group = self._add_section(self.sections, title)
            group.setExpanded(True)
            for path, label in articles:
                self._add_section(group, label, path)
        self.sections.setCurrentItem(guide)
        self.sections.currentItemChanged.connect(self._show_article)
        self.retranslate()

    def eventFilter(self, watched, event):
        if watched is self.parentWidget() and event.type() == QEvent.Type.Hide:
            self.close()
        return super().eventFilter(watched, event)

    def _add_section(self, parent, label, path=None):
        item = QTreeWidgetItem(parent)
        self._labels.append((item, label))
        if path is None:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        else:
            source = (self._root / path).resolve()
            item.setData(0, Qt.ItemDataRole.UserRole, str(source))
            self._items[source] = item
        return item

    def retranslate(self):
        self.setWindowTitle(tr("Справка NonLocFEM", "NonLocFEM Help"))
        self._close.setText(tr("Закрыть", "Close"))
        for item, label in self._labels:
            item.setText(0, tr(*label))
        self._show_article(self.sections.currentItem())

    def _show_article(self, item):
        filename = item.data(0, Qt.ItemDataRole.UserRole) if item is not None else None
        if not filename:
            return
        path = Path(filename)
        self._current_path = path
        try:
            markdown = path.read_text(encoding="utf-8-sig")
        except (OSError, ValueError):
            markdown = tr("Не удалось прочитать {name}.", "Could not read {name}.", name=path.name)
        if path.name == "GUI.md":
            markdown = _guide_section(markdown)
        palette = self.palette()
        self.browser.page().setBackgroundColor(palette.color(QPalette.ColorRole.Base))
        self.browser.setHtml(_render_markdown(markdown, palette, self._root / _MATH_FONT), QUrl.fromLocalFile(str(path)))

    def _article_loaded(self, ok):
        if ok and self._pending_anchor:
            anchor, self._pending_anchor = self._pending_anchor, ""
            self._scroll_to_anchor(anchor)

    def _scroll_to_anchor(self, anchor):
        self.browser.page().runJavaScript(f"document.getElementById({json.dumps(anchor)})?.scrollIntoView()")

    def _open_link(self, url):
        if self._current_path is None:
            return
        resolved = QUrl.fromLocalFile(str(self._current_path)).resolved(url)
        if resolved.isLocalFile():
            path = Path(resolved.toLocalFile()).resolve()
            if path in self._items:
                item = self._items[path]
                if item is not self.sections.currentItem():
                    self._pending_anchor = resolved.fragment()
                    self.sections.setCurrentItem(item)
                elif resolved.hasFragment():
                    self._scroll_to_anchor(resolved.fragment())
            elif path.is_relative_to(self._root / "documents") and path.exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        elif resolved.scheme() in ("http", "https"):
            QDesktopServices.openUrl(resolved)


def open_help(parent):
    window = parent.findChild(HelpWindow, "solverHelp", Qt.FindChildOption.FindDirectChildrenOnly)
    if window is None:
        window = HelpWindow(parent)
    else:
        window.retranslate()
    window.show()
    window.raise_()
    window.activateWindow()
    return window
