"""A module's own icon, drawn into the report (Anton, 2026-12-25: each module's icon in the report as well as in its tab).

A module's manifest names an icon and a colour (``display.icon``, ``display.color``). The web UI draws it from Fomantic's
icon font, which a report cannot count on: it is one file that opens offline. ``icons/fomantic_solid.json.gz`` holds
every solid icon as an SVG path (`scripts/build_icon_paths.py`), and a page carries only the few it shows.
"""

from __future__ import annotations

import base64
import gzip
import io
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

import yaml
from PIL import Image

from just_dna_pipelines.module_config import DEFAULT_ICON, _default_config_path, get_module_meta

ICON_PATHS = Path(__file__).parent / "icons" / "fomantic_solid.json.gz"
SPECIES_ICONS = Path(__file__).parent / "icons" / "species.json"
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


@lru_cache(maxsize=1)
def _shipped_metadata() -> dict:
    """The `module_metadata` of the modules.yaml this app ships, apart from the working copy: installing a module writes
    an entry of its own there, without an icon when the manifest names none, and that entry replaces the shipped one."""
    path = _default_config_path()
    return ((yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("module_metadata") or {}) if path else {}


def chosen_icon(module_name: str, icon: Optional[str], colour: Optional[str]) -> tuple[str, str]:
    """A module's icon, by Fomantic's name, and its colour: its manifest's own, else the one modules.yaml gives it (by
    the name the module is found by, which for a store module is its install key), else a plain grey helix, so that no
    module stands without one (Anton, 2026-12-25: "some modules lack icons").

    The format's default (a database cylinder) says nothing about a module that chose no icon, so it is not shown."""
    meta = get_module_meta(module_name)
    shipped = _shipped_metadata().get(module_name) or {}
    for name, of in ((icon, colour), (meta.icon, meta.color), (shipped.get("icon"), shipped.get("color"))):
        if name and name != DEFAULT_ICON and (drawn := draw_icon(name, of)):
            return drawn["name"], drawn["colour"]
    return "dna", _PLAIN_COLOUR


def module_icon(module_name: str, icon: Optional[str], colour: Optional[str]) -> dict:
    """The drawing of a module's icon (`chosen_icon`)."""
    return draw_icon(*chosen_icon(module_name, icon, colour))


def manifest_display(module_dir: Optional[Path]) -> dict:
    """What a module's own manifest says of its looks (title, icon, colour), as written; empty without a manifest."""
    manifest = module_dir / "manifest.json" if module_dir is not None else None
    if manifest is None or not manifest.exists():
        return {}
    return json.loads(manifest.read_text(encoding="utf-8")).get("display") or {}


def manifest_icon(module_dir: Optional[Path]) -> tuple[Optional[str], Optional[str]]:
    """The icon and colour a module's own manifest names."""
    display = manifest_display(module_dir)
    return display.get("icon"), display.get("color")


LOGO_NAMES = ("logo.png", "logo.jpg", "logo.jpeg")          # beside the manifest, as discovery looks for it
_LOGO_PIXELS = 112                                          # twice the size a heading shows it at


@lru_cache(maxsize=256)
def _logo_address(path: Path, size: int, mtime_ns: int) -> str:
    """The logo, scaled down, as a data address: about 12 kB instead of the file's 80 to 400."""
    out = io.BytesIO()
    with Image.open(path) as image:
        small = image.convert("RGBA")
        small.thumbnail((_LOGO_PIXELS, _LOGO_PIXELS))
        small.save(out, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def module_logo(module_dir: Optional[Path]) -> Optional[str]:
    """The module's own logo as a data address (just-dna-curation, 2026-12-25: that file is a module's icon in the
    report), None without one or when the file is no picture: the drawn icon stands in."""
    path = next((module_dir / n for n in LOGO_NAMES if (module_dir / n).is_file()), None) if module_dir is not None else None
    if path is None:
        return None
    stat = path.stat()
    try:
        return _logo_address(path, stat.st_size, stat.st_mtime_ns)
    except (OSError, Image.DecompressionBombError):
        return None


# The tabs that are no module's.
SECTION_ICONS: dict[str, tuple[str, str]] = {
    "overview": ("clipboard list", "#0a6e69"), "gene_types": ("puzzle piece", "#0a6e69"),
    "by_gene": ("layer group", "#0a6e69"), "ages": ("clock", "#0a6e69"),
    "ancestry": ("globe", "#0a6e69"), "scores": ("chart bar", "#0a6e69"),
}


@lru_cache(maxsize=1)
def _species_drawings() -> dict:
    """One icon per species id, the same file the web UI draws from (`ui/src/components/SpeciesIcon.tsx`)."""
    return json.loads(SPECIES_ICONS.read_text(encoding="utf-8"))


def made_for(species: str, assembly: str) -> dict:
    """The species a module is for, as its icon and name, and the reference genome its positions are on (Anton,
    2026-12-26: "modules should have an icon of the species"). A species the app does not know has no drawing."""
    drawing = _species_drawings().get(species) or {"name": species or "Species not known"}
    return {**drawing, "assembly": assembly}


def section_icons() -> dict[str, dict]:
    """The drawings beside the headings, and in the tabs, of the report's own sections."""
    return {key: draw_icon(*of) for key, of in SECTION_ICONS.items()}
