"""A trait's polygenic scores as the chart the PRS tab draws, written into a report as a picture.

Anton, 2026-12-23, of a comparison's score table: "we need proper prs charts like in old ui, not disgraceful table".
The chart is just-prs's own (`just_prs.viz.plot_trait_scores`): the reference group's curve, each model's score as a
dot, and one marker per person at the middle of their models. It is rendered to SVG here with vl-convert, so the
report needs no chart library in the page and stays one file, and embedded as an image so the ids inside one SVG never meet
another's. The API's chart (`lite_mcp.cohort_prs.prs_chart`) builds the same spec for the app, which draws it live.
"""

from __future__ import annotations

import base64
import threading
from collections import Counter
from typing import Optional

import polars as pl
from eliot import log_message
from just_prs import resolve_cache_dir
from just_prs.enrich import SUPERPOPULATION_LABELS
from just_prs.prs_catalog import PRSCatalog
from just_prs.viz import plot_trait_scores

# vl-convert draws the chart. Imported as optional: while it was a development dependency only, every command of an
# install without it failed on this import (the container image, 2026-12-23). Without it there are no charts.
try:
    import vl_convert
except ImportError:
    vl_convert = None

REFERENCE_PANEL = "1000g"
_CODE_OF_LABEL: dict[str, str] = {label.lower(): code for code, label in SUPERPOPULATION_LABELS.items()}
_LOCK = threading.Lock()
_DISTRIBUTIONS: Optional[pl.DataFrame] = None


def reference_distributions() -> pl.DataFrame:
    """The reference panel's distribution per score and superpopulation, read once per process, never downloaded."""
    global _DISTRIBUTIONS
    with _LOCK:
        if _DISTRIBUTIONS is None:
            catalog = PRSCatalog(cache_dir=resolve_cache_dir())
            _DISTRIBUTIONS = catalog.reference_distributions(REFERENCE_PANEL, allow_network=False).collect()
        return _DISTRIBUTIONS


def panel_code(row: dict) -> str:
    """A scored row's reference superpopulation as its code (`EUR`), whether the row wrote the code or the name."""
    value = str(row.get("ancestry") or row.get("reference_panel_ancestry") or "").strip()
    return _CODE_OF_LABEL.get(value.lower(), value.upper() if value.upper() in SUPERPOPULATION_LABELS else value)


def chart_group(row: dict) -> str:
    """What scores are drawn together under: the curated concept, else the mapped trait, else the reported one (the
    PRS tab's By trait grouping), so three grip-strength scores share one chart."""
    return str(row.get("concept_label") or row.get("trait_efo") or row.get("trait_reported") or row.get("pgs_id") or "")


def trait_chart_spec(per_person: dict[str, list[dict]], distributions: pl.DataFrame) -> Optional[dict]:
    """just-prs's Vega-Lite spec for these people's scored rows (one trait's), or None when nothing can be drawn: no
    row has a score, or none of the scores has a reference curve in the group most people were placed among."""
    scored = {name: [r for r in rows if isinstance(r.get("score"), (int, float))] for name, rows in per_person.items()}
    scored = {name: rows for name, rows in scored.items() if rows}
    if not scored:
        return None
    panels = Counter(panel_code(r) for rows in scored.values() for r in rows if panel_code(r))
    primary = panels.most_common(1)[0][0] if panels else "EUR"
    wanted = sorted({r["pgs_id"] for rows in scored.values() for r in rows})
    drawn = set(distributions.filter(pl.col("pgs_id").is_in(wanted) & (pl.col("superpopulation") == primary))["pgs_id"])
    scored = {name: [r for r in rows if r["pgs_id"] in drawn] for name, rows in scored.items()}
    scored = {name: rows for name, rows in scored.items() if rows}
    if not scored:
        return None
    first = next(iter(scored))
    chart = plot_trait_scores(
        "", distributions, user_results=scored[first], ancestry=primary, ancestries=list(SUPERPOPULATION_LABELS),
        default_visible_ancestries=sorted(set(panels) or {primary}), width=520, height=240, show_table=False,
        max_scores=max(25, len(drawn)), model_scope="usable",
        multi_user_results=scored if len(scored) > 1 else None, sample_name=first, pgs_ids=sorted(drawn),
    )
    spec = chart.to_dict()
    # The figure's caption names the trait; just-prs's own title lists every model's trait and is cut off at the
    # picture's edge. Names in the legend are never cut.
    spec.pop("title", None)
    for layer in spec.get("vconcat", []) + spec.get("layer", []):
        layer.pop("title", None)
    spec.setdefault("config", {}).setdefault("legend", {})["labelLimit"] = 0
    _uncut_legends(spec)
    return spec


def _uncut_legends(node: object) -> None:
    """Every legend in the spec shows its labels whole (a person's name was cut at 12 letters)."""
    if isinstance(node, dict):
        legend = node.get("legend")
        if isinstance(legend, dict):
            legend["labelLimit"] = 0
        for value in node.values():
            _uncut_legends(value)
    elif isinstance(node, list):
        for value in node:
            _uncut_legends(value)


def svg_image_uri(spec: dict) -> str:
    """The spec drawn as SVG, as a ``data:`` address for an ``<img>``."""
    svg = vl_convert.vegalite_to_svg(spec)
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


def trait_charts(per_person: dict[str, list[dict]]) -> list[dict]:
    """One chart per trait over these people's scored rows (`module_prs` rows): ``{"trait", "pgs_ids", "image"}``,
    by trait. A trait with nothing to draw has no chart; a machine without the reference distributions has none at
    all, logged, and the report keeps its table."""
    groups: dict[str, dict[str, list[dict]]] = {}
    for name, rows in per_person.items():
        for row in rows:
            groups.setdefault(chart_group(row), {}).setdefault(name, []).append(row)
    if not groups:
        return []
    if vl_convert is None:
        log_message(message_type="score_chart:no_vl_convert")
        return []
    try:
        distributions = reference_distributions()
    except Exception as exc:  # noqa: BLE001 - a missing reference cache must not cost the reader the report
        log_message(message_type="score_chart:no_reference_distributions", error=f"{type(exc).__name__}: {exc}")
        return []
    charts = []
    for trait in sorted(groups, key=str.lower):
        spec = trait_chart_spec(groups[trait], distributions)
        if spec is not None:
            ids = sorted({r["pgs_id"] for rows in groups[trait].values() for r in rows})
            charts.append({"trait": trait, "pgs_ids": ids, "image": svg_image_uri(spec)})
    return charts
