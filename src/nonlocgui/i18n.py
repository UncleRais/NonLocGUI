"""Display language for the desktop interface; saved solver keys stay unchanged."""

_language = "ru"


def set_language(code):
    global _language
    _language = code if code in ("ru", "en") else "ru"


def language():
    return _language


def tr(ru, en, **values):
    template = en if _language == "en" else ru
    return template.format(**values) if values else template
