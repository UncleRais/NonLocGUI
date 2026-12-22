"""Exercise the desktop reader using the Markdown shipped with the workbench."""

import os
from time import monotonic

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from nonlocgui.widgets.help import open_help
from nonlocgui.i18n import language, set_language


def browser_value(browser, expression="document.body.innerText", *, expected=None):
    page = browser.page()
    deadline = monotonic() + 5
    while monotonic() < deadline:
        QTest.qWait(10)
        if page.isLoading():
            continue
        result = []
        page.runJavaScript(expression, result.append)
        while not result and monotonic() < deadline:
            QTest.qWait(10)
        if result and result[0] not in (None, "") and (expected is None or expected in result[0]):
            return result[0]
    pytest.fail("Help browser did not return its document")


def test_help_uses_markdown_links_and_closes_with_workbench():
    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    old_language = language()
    set_language("ru")
    parent.show()
    try:
        help_window = open_help(parent)
        browser_value(help_window.browser, expected="Руководство пользователя")
        assert "x : 10 + x" in browser_value(help_window.browser)
        assert open_help(parent) is help_window
        tree = help_window.sections
        assert tree.font().pointSizeF() >= 11
        assert tree.visualItemRect(tree.topLevelItem(0)).height() >= tree.fontMetrics().height() + 8

        solver = help_window.sections.topLevelItem(1)
        assert solver.text(0) == "Запуск решателя без GUI"
        help_window.sections.setCurrentItem(solver.child(0))
        browser_value(help_window.browser, expected="make build")
        help_window.sections.setCurrentItem(solver.child(1))
        browser_value(help_window.browser, expected="analysis_type")
        assert browser_value(help_window.browser, "document.body.textContent.includes('одинаковых модельных параметров')")
        assert browser_value(help_window.browser, "document.querySelectorAll('details pre.highlight code span').length > 0")
        assert browser_value(help_window.browser, "Array.from(document.querySelectorAll('pre .kt'))"
                             ".some(token => token.textContent === '<str|int>')")
        assert browser_value(help_window.browser, "document.querySelector('pre .err') === null")
        help_window._open_link(QUrl("#task-field"))
        assert browser_value(help_window.browser, "window.scrollY > 0")
        help_window._open_link(QUrl("math_expressions.md"))
        browser_value(help_window.browser, expected="Интерпретатор математических выражений")

        help_window.sections.setCurrentItem(help_window.sections.topLevelItem(2).child(1))
        browser_value(help_window.browser, expected="Механика")
        assert browser_value(help_window.browser, "Array.from(document.querySelectorAll('mtext[mathvariant=bold]'))"
                             ".filter(node => node.textContent === 'C' && getComputedStyle(node).fontWeight === '700')"
                             ".length >= 2")
        assert "\\textbf" not in browser_value(help_window.browser)
        help_window._open_link(QUrl("nonlocal_operator.md"))
        browser_value(help_window.browser, expected="Основные соотношения нелокальной теории")
        assert browser_value(help_window.browser, "document.querySelectorAll('math').length > 30")
        assert browser_value(help_window.browser, "document.querySelectorAll('.math-source').length === 0")
        assert browser_value(help_window.browser, "document.querySelector('img').naturalWidth > 0")
        assert browser_value(help_window.browser, "Array.from(document.querySelectorAll('.math.block'))"
                             ".every(node => getComputedStyle(node).overflowY === 'hidden' && "
                             "getComputedStyle(node).overflowX === 'auto')")
        assert browser_value(help_window.browser, "(() => { const block = document.querySelector('.math.block'); "
                             "block.style.maxWidth = '90px'; const scrolls = block.scrollWidth > block.clientWidth; "
                             "block.style.maxWidth = ''; return scrolls; })()")
        browser_value(help_window.browser, "JSON.stringify(Array.from(document.fonts, font => font.status))",
                      expected='"loaded"')

        set_language("en")
        help_window.sections.setCurrentItem(help_window.sections.topLevelItem(0))
        assert open_help(parent).windowTitle() == "NonLocFEM Help"
        browser_value(help_window.browser, expected="User guide")
    finally:
        parent.close()
        app.processEvents()
        set_language(old_language)
    assert not help_window.isVisible()
