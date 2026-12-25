# /// script
# requires-python = ">=3.13"
# dependencies = ["fonttools[woff]"]
# ///
"""Draw Fomantic UI's icons as SVG paths, so a report file can show a module's own icon without a font or a connection.

    uv run --script scripts/build_icon_paths.py

A module's manifest names its icon (``display.icon``, ``icon_set: fomantic``). The web UI draws it from Fomantic's icon
font; a report is one file that must open offline, and the font alone is 78 KB of glyphs a page does not use. This
writes every solid icon as ``name -> [width, path]`` into the pipelines package, read by ``annotation/module_icons.py``.
Run again only when the pinned Fomantic version moves. The drawings are Font Awesome Free's (CC BY 4.0).
"""

import gzip
import io
import json
import re
import urllib.request
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

VERSION = "2.9.4"
BASE = f"https://cdn.jsdelivr.net/npm/fomantic-ui-css@{VERSION}"
OUT = Path(__file__).resolve().parents[1] / "just-dna-pipelines/src/just_dna_pipelines/annotation/icons/fomantic_solid.json.gz"
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def fetch(path: str) -> bytes:
    with urllib.request.urlopen(f"{BASE}/{path}", timeout=60) as response:
        return response.read()


def main() -> None:
    css = re.sub(r"/\*.*?\*/", "", fetch("components/icon.css").decode("utf-8"), flags=re.S)
    font = TTFont(io.BytesIO(fetch("themes/default/assets/fonts/icons.woff2")))
    glyphs, cmap, ascent = font.getGlyphSet(), font.getBestCmap(), font["hhea"].ascent
    icons: dict[str, tuple[int, str]] = {}
    for selectors, body in RULE.findall(css):
        content = re.search(r'content:\s*"\\?([0-9a-fA-F]+|[^"])"', body)
        if content is None or "font-family" in body:      # outline and brand icons name another font
            continue
        code = int(content[1], 16) if len(content[1]) > 1 else ord(content[1])
        if code not in cmap:
            continue
        glyph = glyphs[cmap[code]]
        pen = SVGPathPen(glyphs, ntos=lambda n: f"{n:.0f}")
        glyph.draw(TransformPen(pen, (1, 0, 0, -1, 0, ascent)))
        for selector in selectors.split(","):
            name = re.fullmatch(r"i\.icon\.([\w.\-]+)::?before", selector.strip())
            if name and pen.getCommands():
                icons.setdefault(name[1].replace(".", " "), (round(glyph.width), pen.getCommands()))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    height = ascent - font["hhea"].descent
    payload = json.dumps({"version": VERSION, "height": height, "icons": dict(sorted(icons.items()))}, separators=(",", ":"))
    OUT.write_bytes(gzip.compress(payload.encode("utf-8"), mtime=0))
    print(f"{len(icons)} icons, height {height}, {OUT.stat().st_size} bytes")


if __name__ == "__main__":
    main()
