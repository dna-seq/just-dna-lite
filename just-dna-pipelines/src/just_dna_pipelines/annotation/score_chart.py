"""A polygenic score as the chart the PRS tab draws, written into a report as a picture and as its Vega-Lite spec.

Anton, 2026-12-23, of a comparison's score table: "we need proper prs charts like in old ui, not disgraceful table";
2026-12-24, of the first charts: "the prs scores are too small. Also, they are not interactive like in old ui ...
have one score per row". The chart is just-prs's own (`just_prs.viz.plot_trait_scores`): the reference group's
curve and one marker per person. One chart per score, since seven people's markers for four scores did not fit one
picture. It is rendered to SVG here with vl-convert and embedded as an image, so the report shows it with no network
and the ids inside one SVG never meet another's; the spec is written beside it, and the page draws it live over the
picture when it can load the chart library (`setupScoreCharts` in the report template). The API's chart
(`lite_mcp.cohort_prs.prs_chart`) builds the same spec for the app.
"""

from __future__ import annotations

import base64
import copy
import json
import threading
from collections import Counter
from collections.abc import Iterator
from typing import Optional

import polars as pl
from eliot import log_message
from just_prs import resolve_cache_dir
from just_prs.enrich import SUPERPOPULATION_LABELS
from just_prs.prs_catalog import PRSCatalog
from just_prs.viz import plot_trait_scores

from just_dna_pipelines.prs_files import shared_catalog

# vl-convert draws the chart. Imported as optional: while it was a development dependency only, every command of an
# install without it failed on this import (the container image, 2026-12-23). Without it there are no charts.
try:
    import vl_convert
except ImportError:
    vl_convert = None

REFERENCE_PANEL = "1000g"
# The picture's size in px (it scales to the page's width); drawn live, the chart takes its container's width.
PICTURE_WIDTH = 1040
CHART_HEIGHT = 300
_CODE_OF_LABEL: dict[str, str] = {label.lower(): code for code, label in SUPERPOPULATION_LABELS.items()}
_LOCK = threading.Lock()
_DISTRIBUTIONS: Optional[pl.DataFrame] = None


def reference_distributions() -> pl.DataFrame:
    """The reference panel's distribution per score and superpopulation, read once per process, never downloaded."""
    global _DISTRIBUTIONS
    with _LOCK:
        if _DISTRIBUTIONS is None:
            catalog = shared_catalog(PRSCatalog, resolve_cache_dir())
            _DISTRIBUTIONS = catalog.reference_distributions(REFERENCE_PANEL, allow_network=False).collect()
        return _DISTRIBUTIONS


def panel_code(row: dict) -> str:
    """A scored row's reference superpopulation as its code (`EUR`), whether the row wrote the code or the name."""
    value = str(row.get("ancestry") or row.get("reference_panel_ancestry") or "").strip()
    return _CODE_OF_LABEL.get(value.lower(), value.upper() if value.upper() in SUPERPOPULATION_LABELS else value)


def chart_group(row: dict) -> str:
    """The trait a score's chart is named after: the curated concept, else the mapped trait, else the reported one
    (the PRS tab's By trait grouping)."""
    return str(row.get("concept_label") or row.get("trait_efo") or row.get("trait_reported") or row.get("pgs_id") or "")


def chart_spec(per_person: dict[str, list[dict]], distributions: pl.DataFrame) -> Optional[dict]:
    """just-prs's Vega-Lite spec for these people's scored rows (one score's, or several drawn together), or None
    when nothing can be drawn: no row has a score, or none of the scores has a reference curve in the group most
    people were placed among."""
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
        default_visible_ancestries=sorted(set(panels) or {primary}), width=PICTURE_WIDTH, height=CHART_HEIGHT,
        show_table=False,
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
    # Room at the right edge: the picture cut the last letter of the longest name in the legend.
    spec["padding"] = {"left": 5, "top": 5, "right": 40, "bottom": 5}
    _uncut_legends(spec)
    _plain_titles(spec)
    if len(drawn) == 1:
        _drop_score_numbers(spec)
        _same_rounding(spec, {name: rows[0].get("percentile") for name, rows in scored.items()})
    _percentile_labels_on_top(spec)
    people_labels_in_rows(spec)
    none_below_zero(spec)
    return spec


def none_below_zero(node: object) -> None:
    """The axis starts at zero and a dot below it stands on it: just-prs shifts the scores' dots up and down at random,
    which put some at the tails under zero and began the axis at -0.05 (the paper's LDL picture, 2026-12-25)."""
    if isinstance(node, dict):
        y = node["encoding"].get("y") if isinstance(node.get("encoding"), dict) else None
        if isinstance(y, dict) and y.get("field") == "density":
            y["scale"] = {**(y.get("scale") or {}), "domainMin": 0, "clamp": True}
        for value in node.values():
            none_below_zero(value)
    elif isinstance(node, list):
        for value in node:
            none_below_zero(value)


# just-prs's axis, legend and pointer titles in words a reader knows (the module seat's review, 2026-12-25).
_PLAIN_TITLES = {
    "Z-Score (each model independently normalized)":
        "Distance from the reference group's average (0 is average; most people are between -2 and 2)",
    "Density": "How common a score is",
    "Population": "Reference group",
    "Sample": "Person",
    "PGS ID": "Score",
    "Variants": "Positions in the score",
    "AUROC": "Published test (AUROC: 0.5 is chance, 1 is perfect)",
    "Z-score": "Distance from the average",
}


def _plain_titles(node: object) -> None:
    if isinstance(node, dict):
        if isinstance(node.get("title"), str):
            node["title"] = _PLAIN_TITLES.get(node["title"], node["title"])
        for value in node.values():
            _plain_titles(value)
    elif isinstance(node, list):
        for value in node:
            _plain_titles(value)


def _ordinal(value: float) -> str:
    n = round(value)
    return f"{n}{'th' if 11 <= n % 100 <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _same_rounding(node: object, percentiles: dict[str, object]) -> None:
    """A person's label at the percentile the table shows: just-prs cuts the decimals off, the table rounds, and one
    person read "94th" in the chart over 95 in the table (the same review). Only the label's words change."""
    if isinstance(node, dict):
        name = node.get("median_for")
        value = percentiles.get(name) if isinstance(name, str) else None
        if isinstance(node.get("label"), str) and isinstance(value, (int, float)):
            node["label"] = f"{name}: {_ordinal(value)}"
        for child in node.values():
            _same_rounding(child, percentiles)
    elif isinstance(node, list):
        for child in node:
            _same_rounding(child, percentiles)


def _drop_score_numbers(node: object) -> None:
    """The score's own short number ("1232") off a chart of one score: its caption names the score, and the number
    stood on the person's line (Anton's intelligence charts, 2026-12-25)."""
    if isinstance(node, dict):
        if isinstance(node.get("layer"), list):
            node["layer"] = [layer for layer in node["layer"]
                             if layer.get("encoding", {}).get("text", {}).get("field") != "short_id"]
        for value in node.values():
            _drop_score_numbers(value)
    elif isinstance(node, list):
        for value in node:
            _drop_score_numbers(value)


def _percentile_labels_on_top(node: object) -> None:
    """The reference percentiles' labels ("5th", "50th") at the plot's top edge. just-prs leaves them without a y,
    which puts them halfway up, where a person's label at a middling density wrote over "50th" and "75th" (Livia's
    47th, 2026-12-24). A person's label keeps its own y."""
    if isinstance(node, dict):
        mark, encoding = node.get("mark"), node.get("encoding")
        if isinstance(mark, dict) and mark.get("type") == "text" and isinstance(encoding, dict) and "y" not in encoding:
            encoding["y"] = {"value": 0}
            mark.update(dy=2, baseline="top")
        for value in node.values():
            _percentile_labels_on_top(value)
    elif isinstance(node, list):
        for value in node:
            _percentile_labels_on_top(value)


#: A person's label: its first row in px (under the reference percentiles' labels, `_percentile_labels_on_top`), and
#: the most a row takes.
_FIRST_LABEL_ROW, _LABEL_ROW = 30, 19
#: From this distance above the average a person's label stands left of their line, or the plot's edge cuts it.
_LABEL_LEFT_FROM, _PHONE_LABEL_LEFT_FROM = 1.5, 0.0


def _people_labels(node: object) -> Iterator[tuple[dict, dict]]:
    """Each person's label layer in drawing order, with its one value (just-prs tags it `median_for`)."""
    if isinstance(node, dict):
        mark, values = node.get("mark"), (node.get("data") or {}).get("values") if isinstance(node.get("data"), dict) else None
        if isinstance(mark, dict) and mark.get("type") == "text" and values and "median_for" in values[0]:
            yield node, values[0]
        for value in node.values():
            yield from _people_labels(value)
    elif isinstance(node, list):
        for value in node:
            yield from _people_labels(value)


def people_labels_in_rows(spec: dict, phone: bool = False) -> None:
    """Each person's label in a row of its own, in px from the plot's top. just-prs steps them down in the density's
    own unit, so the first wrote over "50th" and from the fourth person on they stood below zero and stretched the
    axis ("How common a score is") to -0.6 (the module seat's review of coronary 2.4.8, 2026-12-25)."""
    labels = list(_people_labels(spec))
    step = min(_LABEL_ROW, (CHART_HEIGHT - _FIRST_LABEL_ROW - 10) / max(1, len(labels)))
    left_from = _PHONE_LABEL_LEFT_FROM if phone else _LABEL_LEFT_FROM
    for i, (layer, value) in enumerate(labels):
        layer["encoding"]["y"] = {"value": round(_FIRST_LABEL_ROW + i * step, 1)}
        left = value.get("z_score", 0) > left_from
        layer["mark"].update(align="right" if left else "left", dx=-5 if left else 5)
    _labels_over_lines(spec)


_HALO = "white"


def _labels_over_lines(node: object) -> None:
    """The people's labels drawn after everyone's lines, each over a white edge: on a phone's narrow picture the other
    people's lines ran through the names. Run again it replaces the edges it drew."""
    if isinstance(node, dict):
        layers = node.get("layer")
        if isinstance(layers, list):
            labels = [layer for layer, _ in (pair for item in layers if "layer" not in item for pair in _people_labels(item))]
            if labels:
                rest = [x for x in layers if not any(x is label for label in labels)
                        and not (isinstance(x.get("mark"), dict) and x["mark"].get("stroke") == _HALO and x["mark"].get("type") == "text")]
                edges = []
                for label in labels:
                    edge = copy.deepcopy(label)
                    edge["mark"].update(stroke=_HALO, strokeWidth=4, color=_HALO)
                    edge["data"]["values"][0].pop("median_for")
                    edges.append(edge)
                node["layer"] = [*rest, *edges, *labels]
        for value in node.values():
            _labels_over_lines(value)
    elif isinstance(node, list):
        for value in node:
            _labels_over_lines(value)


# A phone's picture: narrower, its legend under the plot, so the same chart is read at a phone's width without a
# sideways drag (the 1,040 px picture shrank to a stamp at 390 px, 2026-12-24).
PHONE_PICTURE_WIDTH = 330


def phone_spec(spec: dict) -> dict:
    """The picture's spec at a phone's width, the legend below the plot."""
    phone = copy.deepcopy(spec)
    phone["width"] = PHONE_PICTURE_WIDTH
    for layer in phone.get("vconcat", []):
        if isinstance(layer, dict) and "width" in layer:
            layer["width"] = PHONE_PICTURE_WIDTH
    phone.setdefault("config", {}).setdefault("legend", {}).update(orient="bottom", direction="vertical")
    phone["padding"] = {"left": 5, "top": 5, "right": 10, "bottom": 5}
    # At 330 px the percentile labels ran together and the axis title was cut: smaller type on the phone's picture.
    phone["config"].setdefault("axis", {}).update(labelFontSize=11, titleFontSize=11)
    _shrink_percentile_labels(phone)
    people_labels_in_rows(phone, phone=True)
    _phone_titles(phone)
    return phone


# Titles too wide for the phone's picture: the axis title on two lines, the legend's in one word.
_PHONE_TITLES: dict[str, object] = {
    _PLAIN_TITLES["Z-Score (each model independently normalized)"]:
        ["Distance from the group's average", "(most people: -2 to 2)"],
    "Reference group": "Reference",
}


def _phone_titles(node: object) -> None:
    if isinstance(node, dict):
        if isinstance(node.get("title"), str):
            node["title"] = _PHONE_TITLES.get(node["title"], node["title"])
        for value in node.values():
            _phone_titles(value)
    elif isinstance(node, list):
        for value in node:
            _phone_titles(value)


def _shrink_percentile_labels(node: object) -> None:
    """The reference percentiles' labels (text marks pinned to the top edge by `_percentile_labels_on_top`) in 10 px."""
    if isinstance(node, dict):
        mark, encoding = node.get("mark"), node.get("encoding")
        if isinstance(mark, dict) and mark.get("type") == "text" and isinstance(encoding, dict) \
                and encoding.get("y") == {"value": 0}:
            mark["fontSize"] = 10
        for value in node.values():
            _shrink_percentile_labels(value)
    elif isinstance(node, list):
        for value in node:
            _shrink_percentile_labels(value)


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


def live_spec(spec: dict) -> str:
    """The spec as JSON for a `<script type="application/json">`, as wide as the element it is drawn in. "</" is
    written "<\\/" so no text inside the spec can end the script element."""
    live = copy.deepcopy(spec)
    live["width"] = "container"
    live["autosize"] = {"type": "fit-x", "contains": "padding"}
    return json.dumps(live, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")


def score_charts(per_person: dict[str, list[dict]]) -> dict[str, dict]:
    """One chart per score over these people's scored rows (`module_prs` rows), by score id: ``{"trait", "image",
    "spec"}``, the picture and the spec the page draws live. A score with nothing to draw has no entry; a machine
    without the reference distributions has none at all, logged, and the report keeps its numbers."""
    by_score: dict[str, dict[str, list[dict]]] = {}
    for name, rows in per_person.items():
        for row in rows:
            by_score.setdefault(str(row["pgs_id"]), {}).setdefault(name, []).append(row)
    if not by_score:
        return {}
    if vl_convert is None:
        log_message(message_type="score_chart:no_vl_convert")
        return {}
    try:
        distributions = reference_distributions()
    except Exception as exc:  # noqa: BLE001 - a missing reference cache must not cost the reader the report
        log_message(message_type="score_chart:no_reference_distributions", error=f"{type(exc).__name__}: {exc}")
        return {}
    charts: dict[str, dict] = {}
    for pgs_id in sorted(by_score):
        spec = chart_spec(by_score[pgs_id], distributions)
        if spec is not None:
            first = next(iter(by_score[pgs_id].values()))[0]
            charts[pgs_id] = {"trait": chart_group(first), "image": svg_image_uri(spec),
                              "phone_image": svg_image_uri(phone_spec(spec)), "spec": live_spec(spec)}
    return charts
