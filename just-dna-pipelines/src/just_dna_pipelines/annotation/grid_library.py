"""The grid a comparison's tables are drawn with, written into the page so the report stays one file.

Tabulator (MIT, https://tabulator.info), version 6.7.1, as its package ships it: ``tabulator.min.js`` and
``tabulator.min.css`` under ``templates/vendor/``, with its licence beside them. The maintainer's pick for a one-file
report (2026-12-23): no dependencies, a row can open a panel under itself, columns freeze and sort. The template leaves
two empty elements in a comparison's ``<head>``; ``inline_grid_library`` fills them after the page's indentation is
stripped, so the library's text is never rewritten.
"""

from pathlib import Path

TABULATOR_VERSION = "6.7.1"
VENDOR_DIR = Path(__file__).parent / "templates" / "vendor" / f"tabulator-{TABULATOR_VERSION}"
STYLE_SLOT = '<style id="gridLibraryStyle"></style>'
SCRIPT_SLOT = '<script id="gridLibrary"></script>'


def inline_grid_library(html: str) -> str:
    """The page with the grid library in its two slots; a page without the slots comes back unchanged."""
    if SCRIPT_SLOT not in html:
        return html
    css = (VENDOR_DIR / "tabulator.min.css").read_text(encoding="utf-8").split("/*# sourceMappingURL")[0]
    js = (VENDOR_DIR / "tabulator.min.js").read_text(encoding="utf-8").split("//# sourceMappingURL")[0]
    note = f"/* Tabulator {TABULATOR_VERSION}, MIT licence, https://tabulator.info */"
    return html.replace(STYLE_SLOT, f'<style id="gridLibraryStyle">{note}{css.replace("</style", "<\\/style")}</style>', 1) \
        .replace(SCRIPT_SLOT, f'<script id="gridLibrary">{note}{js.replace("</script", "<\\/script")}</script>', 1)


def without_grid_library(html: str) -> str:
    """The page with the two slots empty again, as the template rendered them (for readers of the page's own HTML)."""
    for slot in (STYLE_SLOT, SCRIPT_SLOT):
        open_tag, close_tag = slot[:slot.index(">") + 1], slot[slot.index(">") + 1:]
        start = html.find(open_tag)
        if start != -1:
            html = html[:start] + slot + html[html.index(close_tag, start) + len(close_tag):]
    return html
