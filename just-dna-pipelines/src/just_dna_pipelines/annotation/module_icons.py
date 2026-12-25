"""A module's own icon, drawn into the report (Anton, 2026-12-25: each module's icon in the report as well as in its tab).

A module's manifest names an icon and a colour (``display.icon``, ``display.color``). The web UI draws it from Fomantic's
icon font, which a report cannot count on: it is one file that opens offline. ``icons/fomantic_solid.json.gz`` holds
every solid icon as an SVG path (`scripts/build_icon_paths.py`), and a page carries only the few it shows.
"""

from __future__ import annotations

import gzip
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

from just_dna_pipelines.module_config import DEFAULT_ICON, get_module_meta

ICON_PATHS = Path(__file__).parent / "icons" / "fomantic_solid.json.gz"
# Names modules and modules.yaml use that Fomantic spells otherwise (the web UI's `fomantic_icon` maps them too).
_OTHER_SPELLINGS: dict[str, str] = {"droplets": "tint", "heart-pulse": "heartbeat", "activity": "heartbeat", "zap": "bolt",
                                    "pill": "pills", "scale": "balance scale", "paw-print": "paw",
                                    "circle-alert": "exclamation circle"}
_COLOUR = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
_PLAIN_COLOUR = "#486581"


@lru_cache(maxsize=1)
def _drawings() -> dict:
    return json.loads(gzip.decompress(ICON_PATHS.read_bytes()))


def draw_icon(name: Optional[str], colour: Optional[str]) -> Optional[dict]:
    """The icon as an SVG's numbers and path, or None for a name Fomantic does not have: no icon, never another one."""
    wanted = str(name or "").strip()
    wanted = _OTHER_SPELLINGS.get(wanted, wanted).replace("-", " ")
    drawings = _drawings()
    drawing = drawings["icons"].get(wanted)
    if drawing is None:
        return None
    width, path = drawing
    return {"name": wanted, "width": width, "height": drawings["height"], "path": path,
            "colour": colour if _COLOUR.fullmatch(str(colour or "")) else _PLAIN_COLOUR}


def module_icon(module_name: str, icon: Optional[str], colour: Optional[str]) -> Optional[dict]:
    """The module's icon: its manifest's own, else the one modules.yaml gives it, else none.

    The format's default (a database cylinder) says nothing about a module that chose no icon, so it is not drawn."""
    if icon and icon != DEFAULT_ICON and (own := draw_icon(icon, colour)):
        return own
    meta = get_module_meta(module_name)
    return draw_icon(meta.icon, meta.color) if meta.icon and meta.icon != DEFAULT_ICON else None
