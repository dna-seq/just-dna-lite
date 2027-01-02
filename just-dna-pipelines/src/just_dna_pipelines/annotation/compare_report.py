"""A report for several people: each sample's own report view model, joined position by position (RM20).

Anton, 2026-12-20 ("can you work on blockers" of docs/MULTI_SAMPLE_REPORT.md). Each sample's view model comes from
`report_logic.build_report_context`, the same one its single report renders, so a comparison drops no field: every
row keeps its genotype, finding, effect, evidence, details and AI links. Rows of one module are joined on their
position (`variant_key`, else rsID): each position shows one labelled row per person, and the first row of the group
says how they compare. Per-person blocks (summary, coverage, uncovered calls, At a glance) are shown for each person
in turn. A module whose version or digest differs between samples is refused, or flagged when asked. Longevity
Map's pathway tables are joined the same way, one group per pathway (`longevity_as_module`).
"""

from __future__ import annotations

import json
import re
from itertools import combinations
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

import polars as pl
from eliot import log_message, start_action
from just_dna_format.vrs import normalize_chrom

from just_dna_pipelines.annotation import report_logic
from just_dna_pipelines.annotation.action_steps import group_steps, medicine_test_limits, shared_limits, step_records
from just_dna_pipelines.annotation.ancestry_report import ancestry_models_view
from just_dna_pipelines.annotation.condition_facts import specific_finding
from just_dna_pipelines.annotation.glance_findings import glance_findings, glance_table
from just_dna_pipelines.annotation.grid_library import inline_grid_library
from just_dna_pipelines.annotation.medicine_answers import answer_key, merge_answers, short_result
from just_dna_pipelines.annotation.hf_modules import ModuleInfo, local_module_dir
from just_dna_pipelines.annotation.deferred_rows import defer_rows
from just_dna_pipelines.annotation.other_change import changes, other_change, tested_changes
from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME, absence_refusal, chip_refusal, read_unread_sites
from just_dna_pipelines.annotation.run_progress import report_progress
from just_dna_pipelines.annotation.run_manifest import _prediction_records, _variant_record, report_code_revision
from just_dna_pipelines.annotation.score_chart import score_charts
from just_dna_pipelines.annotation.site_genotypes import SiteGenotype, site_genotypes
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.kinship import stored_pair, with_labels
from just_dna_pipelines.lite_mcp import samples as sample_details
from just_dna_pipelines.annotation.age_risk import ages_view, birth_dates, known_sexes

# Pairs are ordered by what a reader compares first: a difference read from both files, then one resting on an
# inferred genotype, then a position read for only some people, then agreement.
COMPARE_ORDER = {"differ": 0, "differ-inf": 1, "one": 2, "same": 3}


def _key(v: dict) -> str:
    return str(v.get("merge_key") or v.get("variant_key") or v.get("rsid") or "")


def _same_genotype_key(genotype_str: str) -> tuple[str, ...]:
    """What makes two genotypes the same: their alleles, as many as there are, whatever the order or phase (A/T, T/A
    and A|T are one genotype; A and A/A are not). Display text decided it before (astra's review, 2026-12-22)."""
    return tuple(sorted(report_logic._genotype_alleles(genotype_str or "")))


def _genotype_identity(row: dict) -> tuple:
    """A row's genotype for comparing: its letters, and the reference letters they are written over where the file's
    record has others than the row (`SiteGenotype.other_ref`), since equal letters are then another change."""
    return _same_genotype_key(row.get("genotype_str") or ""), row.get("other_ref") or ""


def compare_kind(rows: list[Optional[dict]], labels: list[str], differently: tuple[str, ...] = ()) -> tuple[str, str]:
    """How the people's rows at one position compare, and its words: a missing row is "read for some only", equal
    genotypes "same" (noting an inferred one), else "different", split by whether every genotype was read.
    ``differently`` names those whose own result at the place stands in another row (`result_elsewhere`)."""
    only = f"; tested differently for {_join_words(list(differently))}" if differently else " only"
    present = [(r, label) for r, label in zip(rows, labels) if r is not None]
    if len(present) < len(rows):
        # "Read" names only genotypes read from the file; an inferred one is said apart (the lead, 2026-12-24: MAP3K11
        # said "Read for Mom only" over Mom's "A/A inferred", and a fold inferred for all said "Read for six people").
        read = [label for r, label in present if not r.get("restored")]
        inferred = [label for r, label in present if r.get("restored")]
        if not inferred:
            return "one", "Read for " + ", ".join(read) + only
        if not read:
            return "one", "Inferred for " + ", ".join(inferred) + only + ", read for no one"
        return "one", "Read for " + ", ".join(read) + only + "; inferred for " + ", ".join(inferred)
    genotypes = {_genotype_identity(r) for r, _ in present}
    all_read = not any(r.get("restored") for r, _ in present)
    if len(genotypes) == 1:
        none_read = all(r.get("restored") for r, _ in present)
        return "same", "Same genotype" + ("" if all_read else " (inferred for everyone)" if none_read else " (inferred for at least one)")
    # With more than two people, more than one genotype may be the inferred one.
    inferred = "Different, one inferred" if len(rows) == 2 else "Different, some inferred"
    return ("differ", "Different, all read") if all_read else ("differ-inf", inferred)


Site = tuple[str, int]


def _missing_words(row: dict, slot: int, label: str, unread: Optional[list[Optional[dict[Site, str]]]]) -> str:
    """Why one person has no row at a position another person's row stands at, in the single report's words."""
    reasons = unread[slot] if unread else None
    if reasons is None or not row.get("chrom") or row.get("start") is None:
        return f"{label}: not recorded why"
    reason = reasons.get((normalize_chrom(str(row["chrom"])), int(row["start"])))
    return f"{label}: {report_logic.coverage_reason_text(reason, person=True)}"


#: The longest list of names a comparison's heading spells out, in characters; a longer one is counted there.
HEADING_NAMES_MAX = 90
# At most this many positions are listed per module; a disease panel leaves tens of thousands without a result.
UNREAD_LISTED = 300


def unread_for_everyone(mods: list[dict], labels: list[str], unread: list[Optional[dict[Site, str]]],
                        places: list[dict], animals: bool = False) -> list[dict]:
    """The module's positions no person has a row at, strongest tier first, each with why for each person.

    The comparison's tables are built from people's rows, so such a position showed nowhere, and a reviewer took three
    tier A and B variants of Bones for dropped (the lead, 2026-12-25). A position some person's run does not record as
    unread is left out: it was read, and its row stands elsewhere (a combined result that replaces it)."""
    shown = {_site(v) for m in mods for v in m["variants"]}
    replaced = {rsid for m in mods for f in m.get("meta_findings") or [] for rsid in f.get("replaces") or []}
    found = []
    for place in places:
        site = _site(place)
        if site in shown or place["rsid"] in replaced or any(r is not None and site not in r for r in unread):
            continue
        why: dict[str, list[str]] = {}
        for label, reasons in zip(labels, unread):
            text = report_logic.coverage_reason_text(reasons[site] if reasons is not None else None, person=True)
            why.setdefault(text, []).append(label)
        found.append({**place, "why": [{"people": people, "text": text} for text, people in why.items()]})
    return sorted(found, key=lambda p: (report_logic._tier_rank(p["tier"], animals), p["gene"], p["rsid"], p["start"]))


def _site(row: dict) -> Optional[Site]:
    """A row's position as a module spells it, or ``None`` for a row without coordinates."""
    if not row.get("chrom") or row.get("start") is None:
        return None
    return normalize_chrom(str(row["chrom"])), int(row["start"])


def sites_without_rows(mods_by_module: list[list[dict]], people: int) -> list[dict[Site, str]]:
    """Per person, the positions another person's row stands at in a module and theirs does not, each with its
    reference allele: what `site_genotypes` reads from that person's file for the outer join."""
    wanted: list[dict[Site, str]] = [{} for _ in range(people)]
    for mods in mods_by_module:
        keyed = [{} for _ in mods]
        for slot, m in enumerate(mods):
            for v in m["variants"]:
                keyed[slot].setdefault(_key(v), v)
        for k in dict.fromkeys(k for kd in keyed for k in kd):
            have = [kd.get(k) for kd in keyed]
            site = _site(next(v for v in have if v is not None))
            if site is None:
                continue
            ref = next((v.get("ref") for v in have if v is not None and v.get("ref")), "")
            for slot, v in enumerate(have):
                if v is None:
                    wanted[slot][site] = ref
    return wanted


_WHOSE_LETTERS = re.compile(r"containing (?:your|this [^']+'s) DNA letters")


def _name_in_ai_links(links: list[dict] | None, label: str) -> None:
    """A comparison row's AI links send that person's letters: their tooltips say whose, never "your DNA letters"
    or, of an animal, "this dog's"."""
    for link in links or []:
        link["label"] = _WHOSE_LETTERS.sub(lambda _: f"containing {label}'s DNA letters", link["label"])


def _person_renames(ctx: dict, slot: int, shared: frozenset[str] = frozenset()) -> dict[str, str]:
    """The anchors of a person's own sections, which a comparison suffixes with their slot (Drug Response and the gene
    pairs are shown per person): old id to new, so their At a glance links still reach their own section. A
    drug-response module in ``shared`` is one table for everyone and keeps its id: suffixed, every drug link in At
    a glance led nowhere (Anton, 2026-12-24)."""
    renames = {f"module-{p['module_name']}": f"module-{p['module_name']}-{slot}" for p in ctx.get("pgx_modules") or []
               if p["module_name"] not in shared}
    for p in ctx.get("phenotype_modules") or []:
        old = p.get("anchor") or f"module-{p['module_name']}"
        renames[old] = f"{old}-{slot}"
    return renames


def _with_person_anchors(value: object, renames: dict[str, str]) -> object:
    """A copy of ``value`` with every ``anchor`` that ``renames`` names replaced."""
    if isinstance(value, dict):
        return {k: (renames.get(v, v) if k == "anchor" and isinstance(v, str) else _with_person_anchors(v, renames))
                for k, v in value.items()}
    if isinstance(value, list):
        return [_with_person_anchors(v, renames) for v in value]
    return value


_GLANCE_ROW_KINDS = ("clinvar", "strong", "inferred_strong", "steps")


def merged_rows(merged: list[dict]) -> dict[tuple[str, str], str]:
    """The comparison's own address of each person's row, by module name and the row's `row_anchor`."""
    return {(mod["module_name"], cell["row_anchor"]): pos["row_target"] for mod in merged for pos in mod["positions"]
            for cell in pos["cells"] if cell is not None and cell.get("row_anchor")}


def link_glance_to_rows(summaries: list[dict], merged: list[dict], pgx_compare: list[dict]) -> None:
    """Point each person's At a glance entries at the comparison's own rows, and say who else has each variant.

    A person's summary was built for their single report, whose rows have other ids: here a variant's row is the
    position's, shared by everyone. Each entry of a variant list gets ``row`` (the position's id, or None where the
    module is not merged) and ``also``, the other people whose summary names the same variant in the same list, each
    with the row to open (Livia, 2026-12-24: "who else has it ... for all variants in that table"). A drug's link
    leads to its first row in the one drug table (``drug_row``)."""
    row_of = merged_rows(merged)
    drug_row: dict[tuple[str, str], str] = {}
    for mod in pgx_compare:
        for answer in mod.get("answers") or []:
            drug_row.setdefault((f"module-{mod['module_name']}", answer["drug"].lower()), answer["row_target"])
        for pos in mod["positions"]:
            drug_row.setdefault((f"module-{mod['module_name']}", str(pos["lead"].get("trait_label") or "").lower()),
                                pos["row_target"])
    for kind in _GLANCE_ROW_KINDS:
        holders: dict[str, list[tuple[str, dict]]] = {}
        for summary in summaries:
            for entry in (summary.get("s") or {}).get(kind) or []:
                ref = entry.get("row_ref")
                entry["row"] = row_of.get(tuple(ref)) if ref else None
                holders.setdefault(str(entry.get("rsid") or entry.get("gene")), []).append((summary["label"], entry))
        for same in holders.values():
            for label, entry in same:
                entry["also"] = [{"label": other, "row": theirs["row"], "genotype_str": theirs["genotype_str"]}
                                 for other, theirs in same if other != label]
    for summary in summaries:
        for kind in ("drugs", "inferred_drugs"):
            for d in (summary.get("s") or {}).get(kind) or []:
                d["drug_anchor"] = None
                d["drug_row"] = drug_row.get((d["anchor"], str(d["drug"]).lower()))
        for step in (summary.get("s") or {}).get("steps") or []:
            if step.get("place"):
                step["row"] = drug_row.get((step["anchor"], step["drugs"].split(", ")[0].lower()))


def result_elsewhere(anchor: dict, own_rows: list[dict], fill: Optional[SiteGenotype]) -> Optional[dict]:
    """The person's own row at ``anchor``'s place when the module tests that place in two ways and their file fits the
    other one: a one-letter record is read by the row over G, a two-letter record by the row over GA. The row over the
    letters their file does not use said "no result in the module" beside a result two rows down, each row for the
    other cat (Cat traits 0.1.2, the model reviewer, 2026-12-29). None where the file was read over these letters."""
    if fill is not None and fill.status != "none" and not fill.other_ref:
        return None
    site, ref = _site(anchor), anchor.get("ref")
    if site is None or not ref:
        return None
    return next((r for r in own_rows if not r.get("restored") and r.get("ref") and r["ref"] != ref and _site(r) == site), None)


def merge_module(mods: list[dict], labels: list[str],
                 unread: Optional[list[Optional[dict[Site, str]]]] = None,
                 fills: Optional[list[dict[Site, SiteGenotype]]] = None,
                 module_info: Optional[ModuleInfo] = None) -> dict:
    """One module's section across people: rows grouped by position, each row labelled, groups ordered by how they
    compare (`COMPARE_ORDER`) and otherwise in the first person's order; groups rebuilt by category with each
    group's description and heritability carried over; per-person view models kept under ``people``."""
    by_person = []
    order: list[str] = []
    for m in mods:
        grouped: dict[str, list[dict]] = {}
        for v in m["variants"]:
            k = _key(v)
            grouped.setdefault(k, []).append(v)
            if k not in order:
                order.append(k)
        by_person.append(grouped)
    tested = tested_changes(str(mods[0].get("module_name") or ""), module_info,
                            {site for each in fills or [] for site, g in each.items() if g.status == "called"})
    blocks = []
    for k in order:
        rows_each = [grouped.get(k, []) for grouped in by_person]
        anchor = next(r[0] for r in rows_each if r)
        # The outer join (Anton, 2026-12-22): a person without a row here gets what their own file says at the
        # position, read or inferred (`site_genotypes`), and is compared on it; only a position their file gives no
        # reading at stays "read for some only".
        site = _site(anchor)
        filled: dict[int, dict] = {}
        no_reading: dict[int, str] = {}
        elsewhere: dict[int, dict] = {}
        for slot, rows in enumerate(rows_each):
            own = None if rows else result_elsewhere(anchor, mods[slot]["variants"], (fills[slot] if fills else {}).get(site))
            if own is not None:
                elsewhere[slot] = {"finding": "; ".join(specific_finding(own)) or own.get("phenotype") or own.get("genotype_str") or "",
                                   "own": id(own), "row_target": None}
                continue
            if rows or not fills or site is None or site not in fills[slot]:
                continue
            g = fills[slot][site]
            if g.status == "none":
                no_reading[slot] = g.reason
            else:
                filled[slot] = {"genotype_str": g.genotype_str, "restored": g.status == "inferred", "status": g.status}
                if g.other_ref and not g.respelled:
                    filled[slot]["other_ref"] = g.other_ref
                if g.status == "called":
                    # Another change than the one tested is named as that: its letters can be a pair the module lists.
                    ref = anchor.get("ref") if g.respelled else g.other_ref or anchor.get("ref")
                    named = other_change(changes(ref, g.genotype_str), tested.get(site, []))
                    if named:
                        filled[slot]["other_change"] = named
        kind, text = compare_kind([r[0] if r else filled.get(slot) for slot, r in enumerate(rows_each)], labels,
                                  tuple(labels[slot] for slot in elsewhere))
        missing: dict[int, str] = {}
        if kind == "one":
            # Why the others have no reading here (MULTI_SAMPLE_REPORT blocker 3): their file's own answer where it
            # was read, else their run's record.
            missing = {slot: (f"{labels[slot]}: {report_logic.coverage_reason_text(no_reading[slot], person=True)}"
                              if slot in no_reading else _missing_words(anchor, slot, labels[slot], unread))
                       for slot, rows in enumerate(rows_each) if not rows and slot not in filled}
            missing.update({slot: f"{labels[slot]}: tested differently, see the other row for this place: {e['finding']}"
                            for slot, e in elsewhere.items()})
            text += ". " + "; ".join(missing.values())
        group = [(row, slot, labels[slot]) for slot, rows in enumerate(rows_each) for row in rows]
        inline = not all(row.get("restored") for row, _, _ in group)
        line_of = {id(row): line for rows in rows_each for line, row in enumerate(rows)}
        for n, (row, slot, label) in enumerate(group):
            row.update(sample_label=label, sample_slot=slot, pair_inline=inline, pair_first=n == 0,
                       compare_kind=kind, compare_label=text if n == 0 else "", compare_text=text,
                       compare_key=f"{k}#{line_of[id(row)]}", compare_missing=missing, compare_filled=filled,
                       compare_elsewhere=elsewhere)
        blocks.append((COMPARE_ORDER[kind], group))
    blocks.sort(key=lambda b: b[0])
    merged = [row for _, group in blocks for row, _, _ in group]
    # One effect scale across people (MULTI_SAMPLE_REPORT blocker 6): each person's bars were scaled to the largest
    # effect among their own rows, so equal bars in two columns could mean different sizes.
    report_logic.apply_effect_bars(merged)
    # A row in a comparison is about a named person, never "you" (the genotype-model bar text, 2026-12-21).
    for v in merged:
        bar = v.get("effect_bar")
        if bar and bar.get("text"):
            bar["text"] = bar["text"].replace("You carry", f"{v['sample_label']} carries").replace(
                ", like you", f", like {v['sample_label']}")
        _name_in_ai_links(v.get("ai_explain_links"), v["sample_label"])
    # Each person's risk anchors were numbered in their own report, so two people shared ids; one anchor per position
    # now, the row every person's higher-risk chip at that position opens.
    positions = compare_positions(merged, len(labels), labels)
    module_slug = report_logic._SLUG_SAFE.sub("-", str(mods[0].get("module_name") or "m"))
    for n, pos in enumerate(p for p in positions if p["higher_risk"]):
        pos["risk_anchor"] = f"risk-{module_slug}-{n + 1}"
        for cell in pos["cells"]:
            if cell is not None and cell.get("higher_risk"):
                cell["risk_anchor"] = pos["risk_anchor"]
    # Every position has an address of its own, the one At a glance links each person's result to.
    used: dict[str, int] = {}
    for pos in positions:
        base = f"row-{module_slug}-{report_logic._SLUG_SAFE.sub('-', _key(pos['lead']))}"
        used[base] = used.get(base, 0) + 1
        pos["row_target"] = pos.get("risk_anchor") or (base if used[base] == 1 else f"{base}-{used[base]}")
        # Kept on each person's row too: a module shown as one table per category builds its positions again from
        # these rows (`compare_positions`), and a position without its id is a link that leads nowhere.
        for cell in pos["cells"]:
            if cell is not None:
                cell["row_target"] = pos["row_target"]
    # A result in another row of the same place is linked, once every row has its address.
    address = {id(cell): pos["row_target"] for pos in positions for cell in pos["cells"] if cell is not None}
    for pos in positions:
        for e in pos["elsewhere"].values():
            e["row_target"] = address.get(e["own"])
    # A trait none of whose positions gave anyone a result still gets its place in the index.
    absent = unread_for_everyone(mods, labels, unread or [None] * len(labels),
                                 report_logic.module_places(str(mods[0].get("module_name")), module_info),
                                 report_logic.about_animals(module_info))
    report_logic.apply_trait_labels(absent, str(mods[0].get("display_name") or mods[0].get("module_name") or ""))
    listed = absent[:UNREAD_LISTED]
    groups = report_logic.group_by_category(merged + absent)
    module_dir = local_module_dir(module_info)
    old = {g.get("category") or g["title"]: g for m in mods for g in (m.get("groups") or [])}
    for g in groups or []:
        no_row = [v for v in g["variants"] if "why" in v]
        g["variants"] = [v for v in g["variants"] if "why" not in v]
        g["unread_count"] = len(no_row)
        g["unread"] = [p for p in listed if (p["category"] or None) == g.get("category")]
        src = old.get(g.get("category") or g["title"]) or report_logic.describe_groups([dict(g)], module_dir)[0]
        g["title"] = src.get("title", g["title"])
        g["description"] = src.get("description", [])
        g["heritability"] = src.get("heritability", {"found": False})
        g["commonness"] = src.get("commonness")
        g["positions"] = compare_positions(g["variants"], len(labels), labels)
    people = [{"label": label, "mod": {**m, "coverage_key": f"{m['module_name']}@{label}"}}
              for m, label in zip(mods, labels)]
    pgs = [{**s, "name": f"{s.get('name') or s.get('pgs_id')} · {label}"}
           for m, label in zip(mods, labels) for s in (m.get("pgs_scores") or [])]
    scores = compare_scores([m.get("pgs_scores") or [] for m in mods])
    # The PRS tab's distribution chart, one per score, each person a marker (Anton, 2026-12-23: "proper prs charts
    # like in old ui"; 2026-12-24: larger, "one score per row"); only rows shown as assessed are drawn.
    charts = score_charts({label: [s["scored"] for s in m.get("pgs_scores") or []
                                   if s.get("status") == "assessed" and s.get("scored")]
                           for m, label in zip(mods, labels)})
    # Each person's own link was made to their own report's section; here the shared table's sections.
    for g in groups or []:
        g["scores"] = []
    for record in scores:
        report_logic.link_scores_to_sections(str(mods[0].get("module_name")), groups, [record["lead"]])
        record["ratings"] = list(dict.fromkeys(c["quality_text"] for c in record["cells"] if c and c.get("quality_text")))
        record["chart"] = charts.get(record["pgs_id"])
    return {**mods[0], "variants": merged, "positions": positions, "groups": groups, "people": people,
            "only_section": None if groups else report_logic.only_section(merged + absent, module_dir)
            or next((m["only_section"] for m in mods if m.get("only_section")), None),
            "unread": listed, "unread_count": len(absent),
            "uncovered": None, "pgs_scores": pgs, "pgs_compare": scores, "score_summaries": report_logic.score_summaries([m.get("pgs_scores") or [] for m in mods], labels),
            "risk_rows": [v for v in merged if v.get("higher_risk")]}


def _first_sentence(text: object) -> str:
    """A conclusion's first sentence, for the collapsed row; the whole text is in the row's details."""
    words = " ".join(str(text or "").split())
    cut = words.find(". ")
    return words if cut == -1 else words[:cut + 1]


def merge_drug_response(mods: list[dict], labels: list[str],
                        unread: Optional[list[Optional[dict[Site, str]]]] = None) -> dict:
    """One person-against-person table for a drug-response module (Anton, 2026-12-23: "why in a cohort report I see
    Anton Kulaga only instead of proper comparative table on drugs"): every person's rows of every drug go through
    `merge_module`, a row being one drug, position, kind of effect and evidence level, so a position ClinPGx
    annotates several times for one drug keeps each annotation apart. The drug stands in the row's own column with
    the kind of effect and the evidence in words under it; each person's finding is the module's own short line, else
    the conclusion's first sentence. Where a module words its places shortly, ``answers`` holds one row per medicine
    and gene (`medicine_answers`), and the places it joins stand apart in ``places`` (the lead, 2026-12-30).
    ``unread`` is each person's record of why a place gave no result.
    ``mods`` are each person's section (`report_logic`'s pgx view model), in label order."""
    flat = []
    for mod in mods:
        rows = []
        for drug in mod.get("drugs") or []:
            for v in drug["variants"]:
                level = str(v.get("evidence_level") or "").upper()
                kind = str(v.get("phenotype_category") or "").strip()
                note = " · ".join(x for x in (kind.capitalize(), report_logic.pgx_evidence_label(level)) if x)
                rows.append({**v, "merge_key": "|".join((str(drug["drug"]), _key(v), kind, level)),
                             "trait_label": str(drug["drug"]).capitalize(), "trait_note": note,
                             "trait_note_hint": report_logic.pgx_evidence_hint(level),
                             "phenotype": v.get("phenotype") or short_result(v.get("conclusion_concise"), str(drug["drug"]))
                             or _first_sentence(v.get("conclusion"))})
        flat.append({**mod, "variants": rows, "groups": None, "pgs_scores": []})
    merged = merge_module(flat, labels, unread)
    answers = merge_answers([mod.get("answers") or [] for mod in mods],
                            report_logic._SLUG_SAFE.sub("-", str(mods[0]["module_name"])))
    joined = {(a["drug"], a["gene"], a["kind"], a["level"]) for a in answers}
    row_of = {(answer_key(p["lead"]), _site(p["lead"])): p["row_target"] for p in merged["positions"]}
    for answer in answers:
        for cell in answer["cells"]:
            for place in (cell or {}).get("places") or []:
                place["why"] = report_logic.about_person(place["why"])
                place["row"] = row_of.get(((answer["drug"], answer["gene"], answer["kind"], answer["level"]), place["site"]))
    return {**merged, "module_name": mods[0]["module_name"], "display_name": mods[0]["display_name"], "answers": answers,
            "places": [p for p in merged["positions"] if answer_key(p["lead"]) in joined],
            "single": [p for p in merged["positions"] if answer_key(p["lead"]) not in joined],
            "drugs": len({v["trait_label"] for v in merged["variants"]})}


def _pair_headline(gene: dict) -> str:
    """A gene's combined result in a few words (the section's own headline, `phenotype_section.html.j2`)."""
    status = gene.get("status")
    if status == "called" and gene.get("tested_change_found") is False:
        return f"No tested change found in {gene.get('gene')}"
    if status == "called":
        return str(gene.get("phenotype") or "")
    return {"ambiguous": "More than one result fits", "unknown": "Function unknown",
            "not_assessable": "This file cannot tell"}.get(status, "A combination the module does not list")


def _pair_cell(gene: Optional[dict], anchor: str) -> Optional[dict]:
    if gene is None:
        return None
    called = gene.get("status") == "called"
    lines = gene.get("pair_lines") or []
    pairs = list(dict.fromkeys(f"{x['haplotype_a']}/{x['haplotype_b']}" for x in lines
                               if x.get("haplotype_a") and x.get("haplotype_b")))
    headline = _pair_headline(gene)
    # The pair beside the result, unless the result's own name already holds it ("APOE ε2/ε4").
    pair = pairs[0] if called and len(pairs) == 1 and pairs[0] not in headline else ""
    plain = str(gene.get("plain") or "") if called else ""
    # Several results fit: every one of them, never the first alone (the module seat's statin review, 2026-12-25: a
    # person whose file fits "works at the usual rate" and "cannot be classed" was shown the first only).
    # A pair has a row per medicine and only its own row carries the plain line, so each pair's first plain line counts.
    plain_of: dict[tuple, str] = {}
    for x in [] if called else [*(gene.get("candidates") or []), *lines]:
        if not x.get("not_assessable"):
            pair_key = (x.get("haplotype_a"), x.get("haplotype_b"), x.get("phenotype"))
            plain_of[pair_key] = plain_of.get(pair_key) or str(x.get("conclusion_concise") or "").strip()
    fitting = list(dict.fromkeys(said or str(key[2] or "").strip() for key, said in plain_of.items()))
    fitting = [f for f in fitting if f]
    return {"headline": plain or headline, "term": headline if plain else "", "called": called, "pair": pair,
            "concise": "" if plain or len(fitting) > 1 else str(gene.get("concise") or ""),
            "fitting": fitting if len(fitting) > 1 else [], "in_common": gene.get("in_common") or "", "anchor": anchor,
            **report_logic.positions_assumed(gene)}


def _pair_anchor(module: dict, gene: Optional[dict]) -> str:
    """Where "NAME's result in full" goes: that gene's own block (`phenotype_section.html.j2` gives it this id). Both
    genes' links went to the top of the person's results, where another gene stands first (the module seat)."""
    return f"phenotype-{gene['gene']}-{module['person_slot']}" if gene else module["anchor"]


def compare_gene_pairs(modules_each: list[list[dict]], labels: list[str]) -> list[dict]:
    """Every person's combined results side by side (Anton, 2026-12-23: "combined results are a mess, instead of
    Anton vs Livia we have a shit where I see anton only"): per module a row for each gene with each person's
    result, then a row for each medicine and clinical setting the module's rules name for that gene, with each
    person's response, or the module's short line where it states no response. The setting stays in the row: CPIC scopes clopidogrel differently after a heart attack,
    after a stroke and otherwise, and one row for all three would be wrong for two of them (just-dna-curation's
    lead). A person whose gene is not called has no response; a setting row no one has a text for is left out (the short line was not read until drug_response 0.2.0, which
    fills no response for six of its seven medicines: the table showed one; 2026-12-27).
    ``modules_each`` are each person's phenotype modules (`person_slot` and ``anchor`` set), in label order."""
    names = list(dict.fromkeys(m["module_name"] for mods in modules_each for m in mods))
    tables = []
    for name in names:
        each = [next((m for m in mods if m["module_name"] == name), None) for mods in modules_each]
        first = next(m for m in each if m is not None)
        genes = list(dict.fromkeys(g["gene"] for m in each if m for g in m.get("genes") or []))
        rows = []
        for symbol in genes:
            per = [next((g for g in (m.get("genes") or []) if g["gene"] == symbol), None) if m else None for m in each]
            rows.append({"gene": symbol, "medicine": "", "setting": "", "kind": "gene",
                         "cells": [_pair_cell(g, _pair_anchor(m, g)) if m else None for g, m in zip(per, each)]})
            settings = list(dict.fromkeys((r["drug"], r.get("clinical_context") or "", r.get("context_words") or "")
                                          for g in per if g for r in g.get("drug_rows") or []))
            settings.sort(key=lambda s: str(s[0]))                  # by medicine; a medicine's settings keep their order
            for drug, context, words in settings:
                cells = []
                for g, m in zip(per, each):
                    row = next((r for r in (g or {}).get("drug_rows") or []
                                if r["drug"] == drug and (r.get("clinical_context") or "") == context), None)
                    cells.append({"response": str(row.get("answer") or row.get("response") or "") if row and g.get("status") == "called" else "",
                                  "strength": str(row.get("recommendation_strength") or "").replace("_", " ") if row else "",
                                  "anchor": _pair_anchor(m, g) if m else "",
                                  "called": bool(g and g.get("status") == "called")} if g is not None else None)
                if any(c and c["response"] for c in cells):
                    rows.append({"gene": symbol, "medicine": str(drug).capitalize(), "kind": "medicine",
                                 "setting": "" if words in ("", "general") else words, "code": context, "cells": cells})
        # What each section of these pairs is about stands above the table, where everyone's results are: above the first
        # person's block, the other people's links landed far below it (the module seat, statins, 2026-12-26).
        sections = list({s["title"]: s for m in each if m for s in m.get("sections") or []}.values())
        # The versions a medicine gene's test knows stand above the table too: each person's block, which says them, is
        # folded in a comparison (the model reviewer, 2026-12-28).
        limits = medicine_test_limits([m for m in each if m])
        tables.append({"module_name": name, "title": str(first["display_name"]).rsplit(" · ", 1)[0], "rows": rows,
                       "sections": sections, "limits": limits})
    return tables


def compare_scores(scores_each: list[list[dict]]) -> list[dict]:
    """Each person's polygenic-score rows as one record per score, a cell per person (``None`` where that person has
    no row for it): what a score is stands once (trait, what a higher score means, who it was trained in) and each
    person's percentile in their own column (Anton, 2026-12-22, of a section listing every score once per person
    with the person in its name: "21 unnamed rows"). Ordered by trait, then id.

    A row's reason was worded for the reader of a single report ("your file is not a whole genome"); under a
    person's name it is about them (`report_logic.about_person`)."""
    merged: dict[str, dict] = {}
    for slot, rows in enumerate(scores_each):
        for row in rows:
            pgs_id = str(row.get("pgs_id") or "").strip()
            if not pgs_id:
                continue
            if row.get("reason"):
                row = {**row, "reason": report_logic.about_person(str(row["reason"]))}
            record = merged.setdefault(pgs_id, {"pgs_id": pgs_id, "lead": row, "cells": [None] * len(scores_each)})
            record["cells"][slot] = row
    return sorted(merged.values(), key=lambda r: (str(r["lead"].get("trait") or "").lower(), r["pgs_id"]))


_LABEL_FIGURE = re.compile(r"\s*\((\d+(?:\.\d+)?)×[^()]*\b(?:odds|risk)\b[^()]*\)$")


def _position_name(p: dict) -> str:
    return p["rsid"] or (f"chr{p['chrom']}:{p['start']}" if p["chrom"] else "a position the module did not place")


def _model_person(model: Optional[dict], ran: bool, label: str, superpopulation: Optional[str]) -> dict:
    """One person's column of a model's table: whether it gave a result, why not, and how its positions were read."""
    if model is None:
        why = "the version of the module read for this file has no such model" if ran else "this module was not run for this file"
        return {"label": label, "status": "not_run", "reason": why, "sites": 0, "read": 0, "assumed": 0, "partial": "",
                "assumed_names": [], "failed_quality": [], "not_read": [],
                "reference_lines": [], "ancestry_apart": ""}
    assessed = model["status"] != "not_assessed"
    codes = {c.upper() for c in model["training_ancestry"] if c}
    apart = assessed and superpopulation and codes and "MULTI" not in codes and superpopulation.upper() not in codes
    unread = [p for p in model["positions"] if not p["observed"]]
    return {"label": label, "status": model["status"],
            # Two cases a reader must not mix up (the module's reviewer, 2027-01-01): a position the file does not list,
            # taken as the reference letter, and one whose reading failed the quality check, which is never assumed.
            "assumed_names": [_position_name(p) for p in model["positions"] if p["evidence"] == report_logic.EVIDENCE_RESTORED],
            "failed_quality": [_position_name(p) for p in unread if p["unread_reason"] == "quality_filtered"],
            "not_read": [{"name": _position_name(p), "why": report_logic.coverage_reason_text(p["unread_reason"], person=True)}
                         for p in unread if p["unread_reason"] != "quality_filtered"],
            "reason": "" if assessed else report_logic.about_person(model["reason"] or "not recorded"),
            "sites": model["sites"], "read": model["sites_called"], "assumed": model["sites_inferred"],
            "partial": _join_words(model["missing_sites"]) if assessed and model["missing_sites"] else "",
            "reference_lines": [line.replace("your score is", "the score is") for line in model["reference_lines"]],
            "ancestry_apart": (f"{label}'s DNA looks closest to the {report_logic.ancestry_text(superpopulation)} reference "
                               "group, which the model was not built from, so it may be less accurate there.") if apart else ""}


def compare_models(entries_each: list[list[dict]], labels: list[str],
                   superpopulations: Optional[list[Optional[str]]] = None) -> list[dict]:
    """Each module's prediction models side by side (`model_compare.html.j2`): one table per model, a row per outcome
    in the module's order, a cell per person. Everyone has a column, one without a result too: the first person's
    section alone stood here, addressed as "you", and six of seven people were missing without a word (the lead,
    2027-01-01). No outcome is named as anyone's result."""
    supers = superpopulations or [None] * len(labels)
    by_module = [{e["module_name"]: e for e in entries} for entries in entries_each]
    compared = []
    for name in dict.fromkeys(n for each in by_module for n in each):
        entries = [each.get(name) for each in by_module]
        models = []
        for handle in dict.fromkeys(m["model"] for e in entries if e for m in e["models"]):
            each = [next((m for m in e["models"] if m["model"] == handle), None) if e else None for e in entries]
            held = [m for m in each if m]
            people = [_model_person(m, e is not None, label, s) for m, e, label, s in zip(each, entries, labels, supers)]
            if held[0]["link"] == "identity":
                rows = [{"outcome": "score", "label": "Score", "cells": [
                    {"probability": None, "percent": None, "text": m["score_text"]} if m and m["score_text"] is not None else None
                    for m in each]}]
            else:
                rows = [{"outcome": o, "label": o, "cells": [
                    next((x for x in m["outcomes"] if x["label"] == o), None) if m else None for m in each]}
                    for o in dict.fromkeys(o for m in held for o in m["outcome_order"])]
            places: dict[tuple, dict] = {}
            for slot, m in enumerate(each):
                for p in m["positions"] if m else []:
                    place = places.setdefault((p["rsid"], p["chrom"], p["start"], p["effect_allele"]), {
                        **{k: p[k] for k in ("rsid", "chrom", "start", "gene", "effect_allele")}, "cells": [None] * len(labels)})
                    place["cells"][slot] = {"observed": p["observed"], "evidence": p["evidence"],
                                            "failed_quality": p["unread_reason"] == "quality_filtered"}
            words = handle.replace("_", " ").strip()
            # The format names a model by its handle alone; the outcomes beside it say what it predicts.
            if held[0]["link"] != "identity":
                words += ": " + " or ".join([x for x in (", ".join(r["label"] for r in rows[:-1]), rows[-1]["label"]) if x])
            models.append({"model": handle, "link": held[0]["link"], "title": words[:1].upper() + words[1:],
                           "sites": max(m["sites"] for m in held), "people": people, "rows": rows,
                           "positions": list(places.values()), "any_assumed": any(p["assumed"] for p in people),
                           "any_failed": any(p["failed_quality"] for p in people), "any_not_read": any(p["not_read"] for p in people),
                           "ancestry_note": report_logic.model_ancestry_note(held[0]["training_ancestry"], None),
                           "pmid": held[0]["pmid"]})
        compared.append({**next(e for e in entries if e), "models": models})
    return compared


def model_records(entries_each: list[list[dict]], labels: list[str]) -> list[dict]:
    """Each person's own record of each prediction model (`run_manifest._prediction_records`), for check-report; None
    for a person the model was not run for."""
    records = [{(r["module"], r["model"]): r for e in entries for r in _prediction_records(e)} for entries in entries_each]
    return [{"module": module, "model": model, "people": {label: each.get((module, model)) for label, each in zip(labels, records)}}
            for module, model in dict.fromkeys(k for each in records for k in each)]


def finding_beside_the_measure(variant: dict) -> str:
    """A person's Finding without the study's figure at its end ("Prostate cancer: 2 G (1.13× odds/copy)") where the
    position's *How it was measured* already gives it: the figure stood once more in every person's cell, 170 times on
    one page (just-dna-curation's model reviewer, 2026-12-28). Only a row asking for the study's figure only, and only
    where the label's number is the row's own size rounded; anything else stays as the module wrote it."""
    text = str(variant.get("phenotype") or "")
    found, note = _LABEL_FIGURE.search(text), variant.get("measure_note") or {}
    size = variant.get("effect_size")
    if not found or not variant.get("study_only") or not (note.get("stated") and note.get("ratio")) \
            or not isinstance(size, (int, float)):
        return text
    digits = len(found.group(1).partition(".")[2])
    same = abs(float(found.group(1)) - float(size)) <= 0.5 * 10 ** -digits + 1e-9
    return text[:found.start()] if same and found.start() else text


def compare_positions(variants: list[dict], people: int, labels: Optional[list[str]] = None) -> list[dict]:
    """The merged rows as one record per position, a cell per person (``None`` where that person has no row), for the
    comparison table: shared columns once, a column group per person (the maintainer, 2026-12-21: "I assume we have
    column groups by anton and livia"). Keeps the rows' order; ``all_inferred`` says the position goes under the
    inferred fold (every row there inferred), ``lead`` is the first person's row with one, for the shared columns."""
    positions: dict[str, dict] = {}
    for v in variants:
        pos = positions.get(v["compare_key"])
        if pos is None:
            pos = positions[v["compare_key"]] = {"key": v["compare_key"], "cells": [None] * people, "lead": v,
                                                 "kind": v["compare_kind"], "label": v["compare_text"],
                                                 "missing": v.get("compare_missing") or {},
                                                 "filled": v.get("compare_filled") or {},
                                                 "elsewhere": v.get("compare_elsewhere") or {}}
        v["finding_shown"] = finding_beside_the_measure(v)
        pos["cells"][v["sample_slot"]] = v
    for pos in positions.values():
        present = [c for c in pos["cells"] if c is not None]
        pos["lead"] = present[0]
        pos["all_inferred"] = all(c.get("restored") for c in present)
        pos["higher_risk"] = any(c.get("higher_risk") for c in present)
        pos["carrier"] = not pos["higher_risk"] and any(c.get("carrier") for c in present)
        # Green only where someone carries the protective version and no one the higher-risk one: red wins a row.
        pos["lower_risk"] = not pos["higher_risk"] and not pos["carrier"] and any(c.get("lower_risk") for c in present)
        pos["risk_anchor"] = next((c["risk_anchor"] for c in present if c.get("risk_anchor")), None)
        pos["row_target"] = next((c["row_target"] for c in present if c.get("row_target")), None)
        pos["detail_groups"] = detail_groups(pos, labels or [])
        # The studies belong to the position, not to a person: shown once under the row (Anton, 2026-12-22).
        pos["studies_cell"] = next((c for c in present if c.get("studies")), None)
        # Not the same for everyone where another build of the module read someone's result: named for the others.
        pos["studies_for"] = _join_words([str(c.get("sample_label") or "") for c in present if not c.get("texts_withheld")]) \
            if pos["studies_cell"] and any(c.get("texts_withheld") for c in present) else ""
    return list(positions.values())


def detail_groups(pos: dict, labels: list[str]) -> list[dict]:
    """What the opened row says, once per genotype: the people who share a genotype and the module's text for it are
    one group (Anton, 2026-12-22, of seven people's identical conclusions each written out: the same text once, with
    the names sharing it). ``kind`` is ``row`` (the module has an entry: ``cell`` is the first such person's row),
    ``filled`` (their own file's genotype, no module entry) or ``missing`` (no reading, ``text`` saying why)."""
    groups: dict[tuple, dict] = {}
    for slot, cell in enumerate(pos["cells"]):
        label = (cell or {}).get("sample_label") or (labels[slot] if slot < len(labels) else f"Person {slot + 1}")
        fill = (pos.get("filled") or {}).get(slot)
        other = (pos.get("elsewhere") or {}).get(slot)
        if cell is not None:
            key: tuple = ("row", cell.get("genotype_str"), bool(cell.get("restored")), cell.get("conclusion"),
                          cell.get("phenotype"), cell.get("effect_copies"), cell.get("direction"), bool(cell.get("texts_withheld")),
                          cell.get("one_sex"), cell.get("other_sex"))
            made = {"kind": "row", "cell": cell, "higher_risk": bool(cell.get("higher_risk")), "carrier": bool(cell.get("carrier")),
                    "lower_risk": bool(cell.get("lower_risk"))}
        elif fill:
            key = ("filled", fill.get("genotype_str"), bool(fill.get("restored")), fill.get("other_ref"))
            made = {"kind": "filled", "fill": fill}
        elif other:
            key = ("elsewhere", other["finding"], other["row_target"])
            made = {"kind": "elsewhere", "elsewhere": other}
        else:
            text = (pos.get("missing") or {}).get(slot) or f"No result for {label}"
            # The reason without the name it opens with, so people with one reason share a line.
            reason = text.split(": ", 1)[1] if text.startswith(f"{label}: ") else text
            key = ("missing", reason)
            made = {"kind": "missing", "text": reason}
        group = groups.setdefault(key, {**made, "labels": [], "slots": [], "callers": []})
        if cell is not None:
            # Each person's own numbers from the caller: people share a block, never a reading.
            group["callers"].append({"label": label, "caller": cell.get("caller")})
        group["labels"].append(label)
        group["slots"].append(slot)
    out = list(groups.values())
    for g in out:
        g["names"] = _join_words(g["labels"])
        g["shared"] = len(g["labels"]) > 1
        bar = (g.get("cell") or {}).get("effect_bar") or {}
        first = g["labels"][0]
        # The bar's sentence names the first person (`merge_module`); a shared one names everyone it is about.
        g["effect_text"] = (bar.get("text") or "").replace(f"{first} carries", f"{g['names']} carr{'y' if g['shared'] else 'ies'}") \
            .replace(f", like {first}", f", like {g['names']}")
    return out


def longevity_as_module(longevity: dict, display_name: str) -> dict:
    """Longevity Map's pathway view model in the shape of any other module's, so a comparison joins it the same way.

    Its single report draws one table per pathway (`build_longevity_report_data`); here each pathway becomes a
    category group with its own title and description, and every table keeps the module's one heritability label.
    Rows keep the order and the higher-risk marks the pathway tables gave them.
    """
    cats = longevity["categories"]
    variants = [v for c in cats.values() for v in c["variants"]]
    groups = [{"category": key, "title": c["title"], "description": [c["description"]] if c.get("description") else [],
               "heritability": longevity.get("heritability", {"found": False}), "commonness": longevity.get("commonness"),
               "variants": c["variants"]}
              for key, c in cats.items() if c["variants"]]
    summary = {**longevity["summary"], "risk_authored": any(v.get("direction") == "risk" for v in variants),
               "clinvar_panel_positions": None}
    return {**longevity, "display_name": display_name, "variants": variants, "groups": groups, "summary": summary,
            "uncovered": None}


def genes_across_modules(modules: list[dict], pairs: list[dict], people: int) -> list[dict]:
    """What every module says about one gene, for each gene two or more modules read (Livia, 2026-12-24, expected the
    tab of genes read from several positions to be this). ``modules`` are the merged modules, ``pairs`` the tables of
    `compare_gene_pairs`; the gene is the name each module gives, matched exactly. Nothing is added up or judged: each
    line is one module's own row, linked to it, with each person's genotype and finding there. A position two modules
    both read says so (``shared``), since those two lines rest on one DNA change. Most modules first, then most lines."""
    genes: dict[str, dict] = {}

    def add(gene: object, name: str, title: str, line: dict) -> None:
        symbol = str(gene or "").strip()
        if symbol:
            record = genes.setdefault(symbol, {"gene": symbol, "modules": {}, "lines": []})
            record["modules"][name] = title
            record["lines"].append({**line, "module_name": name, "module": title})

    for table in pairs:
        for row in table["rows"]:
            if row["kind"] == "gene":
                add(row["gene"], table["module_name"], table["title"], {
                    "kind": "pair", "site": None, "rsid": "", "trait": "", "tier": "", "row": None,
                    "cells": [c and {"genotype": c["pair"], "finding": c["headline"], "anchor": c["anchor"]}
                              for c in row["cells"]]})
    for mod in modules:
        tables = [g.get("positions") or [] for g in mod["groups"]] if mod.get("groups") else [mod.get("positions") or []]
        for pos in (p for positions in tables for p in positions):
            lead = pos["lead"]
            cells = []
            for slot in range(people):
                c, filled = pos["cells"][slot], pos["filled"].get(slot)
                cells.append({"genotype": c["genotype_str"], "finding": "; ".join(specific_finding(c)) or c.get("phenotype") or "", "restored": bool(c.get("restored")),
                              "higher_risk": bool(c.get("higher_risk")), "carrier": bool(c.get("carrier")), "lower_risk": bool(c.get("lower_risk"))} if c is not None
                             else {"genotype": filled["genotype_str"], "finding": "", "restored": bool(filled.get("restored")),
                                   "no_entry": True, **({"other_change": filled["other_change"]} if filled.get("other_change") else {})} if filled else None)
            trait = str(lead.get("trait_label") or "")
            add(lead.get("gene"), mod["module_name"], mod["display_name"], {
                "kind": "position", "site": _site(lead), "rsid": lead.get("rsid") or "", "tier": lead.get("tier") or "",
                "trait": "" if trait == mod["display_name"] else trait, "row": pos["row_target"], "cells": cells})
    shared = [g for g in genes.values() if len(g["modules"]) > 1]
    for g in shared:
        readers: dict[Site, set[str]] = {}
        for line in g["lines"]:
            if line["site"]:
                readers.setdefault(line["site"], set()).add(line["module_name"])
        for line in g["lines"]:
            line["shared"] = len(readers.get(line["site"], ())) if line["site"] else 0
        g["lines"].sort(key=lambda x: (x["kind"] != "pair", x["site"] is None, x["site"] or ("", 0), x["module"], x["trait"]))
        g["module_titles"] = sorted(set(g["modules"].values()), key=str.lower)
        g["positions"] = len({x["site"] or x["rsid"] for x in g["lines"] if x["kind"] == "position"})
    return sorted(shared, key=lambda g: (-len(g["modules"]), -len(g["lines"]), g["gene"].lower()))


def _other_modules(ctx: dict) -> list[dict]:
    """A sample's modules in the generic shape, Longevity Map's pathway section included (RM20 step 2)."""
    longevity = ctx.get("longevity")
    if not longevity:
        return list(ctx["other_modules"])
    name = longevity["module_name"]
    display = (ctx.get("module_display_names") or {}).get(name, "Longevity Variants")
    return [longevity_as_module(longevity, display), *ctx["other_modules"]]


def _join_words(names: list[str]) -> str:
    """``a``, ``a and b``, ``a, b and c``."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def moved_texts(builts: list[dict], labels: list[str]) -> dict[str, list[dict]]:
    """Every person's results that another build of the module read than the one the page's texts come from, by the
    module's name, and by the name of a drug section kept per person (``name-slot``)."""
    moved: dict[str, list[dict]] = {}
    for slot, (built, label) in enumerate(zip(builts, labels)):
        for name, said in report_logic.texts_of_another_build(built["module_provenance"], label).items():
            moved.setdefault(name, []).extend(said)
            moved[f"{name}-{slot}"] = said
    return moved


def check_module_versions(builts: list[dict], labels: list[str]) -> dict[str, dict[str, tuple]]:
    """Each module's (version, digest) per person, for the modules whose versions or digests differ."""
    seen: dict[str, dict[str, tuple]] = {}
    for built, label in zip(builts, labels):
        for p in built["module_provenance"]:
            seen.setdefault(p["name"], {})[label] = (p.get("version"), p.get("digest"))
    return {name: per for name, per in seen.items() if len(set(per.values())) > 1}


# A file whose typical depth is under this is marked in its column head: half of its positions have fewer reads.
LOW_TYPICAL_DEPTH = 20
SAMPLE_QC_NAME = "sample_qc.json"


#: just-vcf's callset types that are not a whole genome, as a column head names them. A genotyping chip (`array`)
#: is named by the chip rule further down, from the record's `input_kind`.
FILE_KIND_WORDS: dict[str, str] = {"wes": "an exome", "panel": "a gene panel or a region", "imputed": "an imputed file"}


def sample_facts(sample_dir: Path) -> dict:
    """What a reader should know of one person's file before comparing columns (Anton through the lead,
    2026-12-24): typical depth, the share of records the quality filter set aside, whether the file was lifted from
    GRCh37, and whether inferred results are switched off with the reason.

    Read from what is already beside the sample, never computed here: the cached quality record (`SAMPLE_QC_NAME`,
    written by the app's Sequencing quality view) and just-vcf's facet record. ``short`` is the column head's line,
    ``lines`` the hover's, ``warn`` the reasons for a warning sign (a low typical depth under `LOW_TYPICAL_DEPTH`, a
    lifted file, inferred results off). A fact with no record is left out, never guessed.
    """
    qc_path, facet_path = sample_dir / SAMPLE_QC_NAME, sample_dir / VCF_FACET_NAME
    qc = (json.loads(qc_path.read_text(encoding="utf-8")).get("qc") or {}) if qc_path.exists() else {}
    facet = json.loads(facet_path.read_text(encoding="utf-8")) if facet_path.exists() else {}
    short: list[str] = []
    lines: list[str] = []
    warn: list[str] = []
    # just-vcf's reading of the file's kind: said first, since an exome or a panel reads a small part of every
    # module and nothing is inferred for it (docs/EXOMES.md).
    origin = report_logic.file_origin(sample_dir)
    kind = FILE_KIND_WORDS.get(str(facet.get("callset_type") or ""))
    if kind:
        short.append(kind)
        lines.append(f"The file is {kind}: " + ("many of its genotypes may have been calculated from the DNA around them, not measured"
                     if origin["imputed"] else "it holds results only where it was sequenced"))
        if origin["imputed"]:
            warn.append("an imputed file: many genotypes may be calculated, not measured")
    depth = (qc.get("depth") or {}).get("median")
    if depth is not None:
        spread = qc["depth"]
        short.append(f"typical depth {depth:.0f}")
        lines.append(f"Typical depth: {depth:.0f} reads at a position (1 position in 10 has under {spread['p10']:.0f}, "
                     f"1 in 10 over {spread['p90']:.0f})")
        if depth < LOW_TYPICAL_DEPTH:
            warn.append(f"low typical depth ({depth:.0f} reads, under {LOW_TYPICAL_DEPTH})")
    total, dropped = qc.get("records_in_vcf"), qc.get("records_dropped")
    if total and dropped is not None:
        short.append(f"{round(100 * dropped / total)}% of records set aside")
        lines.append(f"Set aside by the quality filter: {dropped:,} of {total:,} records in the file "
                     f"({round(100 * dropped / total)}%); they are not read as results")
    caller = " ".join(str(x) for x in (facet.get("caller"), facet.get("caller_version")) if x)
    if caller:
        lines.append(f"Variant caller: {caller}")
    lifted = facet.get("lifted_from") or qc.get("lifted_from")
    # A person's file is lifted to GRCh38, an animal's to its species' own assembly: the record names it.
    lifted_to = facet.get("assembly_label") or "GRCh38"
    if lifted:
        short.append(f"lifted from {lifted}")
        warn.append(f"lifted from {lifted} to {lifted_to}: positions the lift could not carry are missing")
    chip = chip_refusal(facet_path)
    if chip:
        # A chip export: nothing is inferred, and a position it does not list was not tested.
        short.append("genotyping chip")
        warn.append("a genotyping chip: a position it does not test is missing from the file, and nothing is inferred there")
    refusal = "" if chip else absence_refusal(facet_path)
    scope = None if chip else qc.get("callset_scope")
    if refusal:
        warn.append(f"inferred results are switched off: {refusal}")
    elif scope and scope != "wgs":
        warn.append(f"inferred results are switched off: the file is not a whole genome ({qc.get('callset_scope_reason') or scope})")
    if refusal or (scope and scope != "wgs"):
        short.append("no inferred results")
    return {"short": " · ".join(short), "lines": lines + [w[:1].upper() + w[1:] for w in warn], "warn": warn, "imputed": origin["imputed"]}


def relatedness(sample_dirs: list[Path], labels: list[str]) -> Optional[dict]:
    """How the people of a comparison are related, by their DNA, beside what their family labels say.

    **Read from what is stored beside the samples, never estimated here** (`kinship.stored_pair`): a report must
    not wait for relatedness (reading a genome for it takes about ten seconds) nor fail for it. A pair nobody has
    estimated for these files shows as not estimated; `pipelines kinship pairs` or the cohort's Relatedness run
    fills it. The family labels are those saved in each sample's details; a folder that is no sample of this
    installation has none. ``disagreements`` name the pairs whose labels and estimate differ, for the warning at
    the top of the page. None when there is nothing to show: no pair estimated and no label.
    """
    resolved = [d.resolve() for d in sample_dirs]
    pairs = [stored_pair(resolved[i], resolved[j], labels[i], labels[j])
             for i, j in combinations(range(len(resolved)), 2)]
    installed = all(d.parent.parent == get_user_output_dir().resolve() for d in resolved)
    ids = [f"{d.parent.name}/{d.name}" for d in resolved]
    family = ({i: details.family() for i, details in sample_details.read_details_many(ids).items()}
              if installed else {})
    shown = with_labels(pairs, ids, family)
    if not any(p.status == "computed" or p.expected_relation for p in shown):
        return None
    return {
        "pairs": [p.model_dump() for p in shown],
        "labelled": any(p.expected_relation for p in shown),
        "disagreements": [f"{p.a} and {p.b}: {p.agreement_words}" for p in shown if p.agreement == "disagrees"],
        "notes": list(dict.fromkeys(n for p in shown for n in p.notes)),
    }


def relatedness_or_nothing(sample_dirs: list[Path], labels: list[str]) -> Optional[dict]:
    """`relatedness`, and nothing when it cannot be read: the comparison is the report's subject, relatedness a
    check beside it, and no fault in a stored pair or a label may cost the report."""
    try:
        return relatedness(sample_dirs, labels)
    except Exception as exc:  # whatever it is, the report is written without the table
        log_message(message_type="compare_report:relatedness_unavailable", reason=f"{type(exc).__name__}: {exc}")
        return None


def comparison_overview(other: list[dict], summaries: list[dict], ctxs: list[dict], labels: list[str],
                        sample_dirs: list[Path]) -> dict:
    """The comparison's first screen (Anton, 2026-12-22: "it should mention which samples went to report and how do
    they compare while you give anton kulaga stats with no Livia"): who is compared, from which file and with which
    inferred ancestry; then per section how the positions compare (``COMPARE_ORDER``'s kinds, counted once per
    position) beside each person's read and inferred counts, the numbers each person's single report gives. A section
    shown per person (Drug Response, gene pairs) has no merged positions, so its kinds are ``None``."""
    people = []
    for d, c, label in zip(sample_dirs, ctxs, labels):
        record = c.get("sample_ancestry")

        def field(name):
            return record.get(name) if isinstance(record, dict) else getattr(record, name, None)

        broad = c.get("sample_superpopulation")
        people.append({"label": label, "sample": d.name, "facts": sample_facts(d), "superpopulation": broad,
                       "words": c.get("sample_ancestry_words") or "", "confidence": field("confidence") or 0})
    panels_each = [{p["display_name"]: p for p in (s.get("s") or {}).get("panels") or []} for s in summaries]
    sections = []
    for m in other:
        kinds = {k: sum(1 for pos in m["positions"] if pos["kind"] == k) for k in COMPARE_ORDER}
        sections.append({"display_name": m["display_name"], "anchor": f"module-{m['module_name']}",
                         "positions": len(m["positions"]), "kinds": kinds,
                         "read_differences": read_differences(m, len(labels)),
                         "people": [panels.get(m["display_name"]) for panels in panels_each],
                         "heat": section_heat(m, len(labels))})
    merged = {m["display_name"] for m in other}
    for name in dict.fromkeys(n for panels in panels_each for n in panels if n not in merged):
        cells = [panels.get(name) for panels in panels_each]
        first = next(c for c in cells if c)
        sections.append({"display_name": name, "anchor": first["anchor"], "positions": None, "kinds": None,
                         "people": cells})
    return {"people": people, "sections": sections, "pairwise": pairwise_differences(other, len(labels)),
            "relatedness": relatedness_or_nothing(sample_dirs, labels),
            "risk_key": heat_key(RISK_SCALE), "difference_key": heat_key(DIFFERENCE_SCALE)}


# Many-colour scales for the two heat maps (Livia, 2026-12-24: one red and one blue, light to dark, made neighbouring
# cells hard to tell apart). Stops from ColorBrewer's YlOrRd and from viridis, light to dark, both readable by people
# who do not see red and green apart.
RISK_SCALE = ("#ffffcc", "#fed976", "#fd8d3c", "#e31a1c", "#800026")
DIFFERENCE_SCALE = ("#fde725", "#7ad151", "#22a884", "#2a788e", "#414487", "#440154")


def heat_colour(share: float, scale: tuple[str, ...]) -> dict:
    """The cell colour at ``share`` (0 to 1) along ``scale``, interpolated between its stops, and whether text on
    it must be white (``dark``, by the colour's luminance)."""
    t = min(max(share, 0.0), 1.0) * (len(scale) - 1)
    low = min(int(t), len(scale) - 2)
    a, b = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in scale[low:low + 2])
    rgb = tuple(round(x + (y - x) * (t - low)) for x, y in zip(a, b))
    luminance = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255
    return {"colour": "#%02x%02x%02x" % rgb, "dark": luminance < 0.5}


def heat_key(scale: tuple[str, ...]) -> list[str]:
    """Eleven swatches along ``scale``, the legend drawn under a heat map."""
    return [heat_colour(n / 10, scale)["colour"] for n in range(11)]


def section_heat(module: dict, people: int) -> list[dict]:
    """One module's row of the first page's heat map (Anton, 2026-12-23: "an advanced heatmap for comparison of
    samples in the first page ... instead of hard to read table"): per person the results read from their file and,
    of them, the higher-risk ones, with ``share`` (0 to 1) for the cell's colour. A module that marks no direction
    has no higher-risk count (``risk`` None): its cell is shaded by nothing and says only how much was read."""
    directional = bool((module.get("summary") or {}).get("directional"))
    cells = []
    for slot in range(people):
        mine = [pos["cells"][slot] for pos in module["positions"] if pos["cells"][slot] is not None]
        read = [c for c in mine if not c.get("restored")]
        risk = sum(1 for c in read if c.get("higher_risk")) if directional else None
        share = (risk / len(read)) if risk is not None and read else 0.0
        # Nothing read from this file is no "0 higher risk": the cell stays neutral, like a module with no direction.
        tone = heat_colour(share, RISK_SCALE) if risk is not None and read else {"colour": None, "dark": False}
        cells.append({"read": len(read), "risk": risk, "share": share, **tone})
    return cells


def read_genotype(pos: dict, slot: int) -> Optional[tuple]:
    """One person's genotype at a position as their file reads it: their row, else their file's own genotype where
    the module has no entry for it; None when it is inferred or not read. An assumed genotype is no measurement."""
    cell = pos["cells"][slot] or (pos.get("filled") or {}).get(slot)
    if not cell or cell.get("restored"):
        return None
    return _genotype_identity(cell)


def read_differences(module: dict, people: int) -> dict:
    """A module's positions where the genotypes read from the files differ, out of those read from at least two
    files (``differ``, ``comparable``): the overview's "They differ at", counted the way `pairwise_differences`
    counts a pair, so the two never disagree (the module seat's reviewer, 2026-12-24: "They differ at 0 of 9" over a
    pairs table of 50 % and 100 %; the row had counted only positions where every person has a module entry)."""
    differ = comparable = 0
    for pos in module["positions"]:
        read = [g for g in (read_genotype(pos, slot) for slot in range(people)) if g is not None]
        if len(read) >= 2:
            comparable += 1
            differ += len(set(read)) > 1
    return {"differ": differ, "comparable": comparable}


def pairwise_differences(modules: list[dict], people: int) -> list[list[Optional[dict]]]:
    """How much any two people differ, over every compared module: of the positions read from both files, at how
    many their genotypes differ. A matrix, people by people; the diagonal is None. A position inferred for either
    person is not counted (`read_genotype`). A pair with no position read from both is unknown, never 0 %."""
    matrix: list[list[Optional[dict]]] = [[None] * people for _ in range(people)]
    for a in range(people):
        for b in range(a + 1, people):
            both = differ = 0
            for module in modules:
                for pos in module["positions"]:
                    ga, gb = read_genotype(pos, a), read_genotype(pos, b)
                    if ga is None or gb is None:
                        continue
                    both += 1
                    differ += ga != gb
            cell = {"both": both, "differ": differ, "share": differ / both if both else 0.0}
            matrix[a][b] = matrix[b][a] = cell
    # The colour runs from the least to the most different pair of this comparison (``tone`` 0 to 1): on the
    # share itself a family's cells, 21 % to 44 %, were all one blue.
    shares = [cell["share"] for row in matrix for cell in row if cell and cell["both"]]
    low, high = (min(shares), max(shares)) if shares else (0.0, 0.0)
    for row in matrix:
        for cell in row:
            if cell is not None:
                cell["tone"] = (cell["share"] - low) / (high - low) if high > low and cell["both"] else 0.0
                cell.update(heat_colour(cell["tone"], DIFFERENCE_SCALE) if cell["both"] else {"colour": None, "dark": False})
    return matrix


def build_comparison(sample_dirs: list[Path], labels: list[str], user_name: str = "",
                     pgs_ids: Optional[list[str]] = None) -> dict:
    """The template context for a comparison of ``sample_dirs`` (each holding ``modules/``), plus what was compared.
    A module whose version differs between them is compared and its section says so; bringing everyone to one version
    first is the caller's (``lite_mcp.version_settling``).

    ``pgs_ids`` are PGS Catalog scores to compute for everyone, shown in the polygenic scores section (as a single
    run's ``--pgs``; Anton, 2026-12-25: intelligence scores beside a module that declares none). The scores each
    person's own run was asked for are shown as saved, an outdated one scored again (2027-01-02: 69 scores computed for each of
    23 people stood in none of the comparison's columns)."""
    if len(sample_dirs) < 2 or len(sample_dirs) != len(labels):
        raise ValueError("a comparison needs two or more samples, one label each")
    builts = []
    sexes = known_sexes(sample_dirs, sample_details)
    for d, label, sex in zip(sample_dirs, labels, sexes):
        report_progress(len(builts), len(labels), "people", label)
        builts.append(report_logic.build_report_context(d / "modules", user_name=user_name, sample_name=label, pgs_ids=pgs_ids,
                                                          sex=sex, saved_scores=True))
    report_progress(len(labels), len(labels), "people", "putting them side by side")
    mismatched = check_module_versions(builts, labels)
    moved = moved_texts(builts, labels)
    ctxs = [b["context"] for b in builts]
    mods_each = [_other_modules(c) for c in ctxs]
    names_each = [{m["module_name"] for m in mods} for mods in mods_each]
    common = set.intersection(*names_each)
    first = {m["module_name"]: m for m in mods_each[0]}
    names = [name for name in first if name in common]
    mods_by_module = [[next(m for m in mods if m["module_name"] == name) for mods in mods_each] for name in names]
    # Each person's own file at the positions only others have a row at, read once per person for every module.
    fills = [site_genotypes(d, wanted) for d, wanted in zip(sample_dirs, sites_without_rows(mods_by_module, len(labels)))]
    other = [merge_module(mods, labels, [read_unread_sites(d / "modules", name) for d in sample_dirs], fills,
                          (builts[0].get("module_infos") or {}).get(name))
             for name, mods in zip(names, mods_by_module)]
    facts = [sample_facts(d) for d in sample_dirs]
    for mod in other:
        for person, fact in zip(mod["people"], facts):
            person["facts"] = fact
    for mod in other:
        for person, c in zip(mod["people"], ctxs):
            person["superpopulation"] = c.get("sample_superpopulation")
            # Each person's block reads their own ancestry, never the first person's (the report-wide one).
            record = c.get("sample_ancestry")
            confidence = record.get("confidence") if isinstance(record, dict) else getattr(record, "confidence", None)
            person["ancestry"] = {"superpopulation": c.get("sample_superpopulation"),
                                  "words": c.get("sample_ancestry_words") or "", "confidence": confidence or 0}
        if mod["module_name"] in mismatched:
            mod["version_note"] = "versions differ: " + ", ".join(
                f"{label} {v}" for label, (v, _) in mismatched[mod["module_name"]].items())
    not_compared = sorted(set.union(*names_each) - common)
    # Each person's note names them, and its reasons say "their", never "your" (the lead, 2026-12-24).
    coverage = {f"{name}@{label}": {**note, "person": label,
                                    "reasons": [{**r, "text": report_logic.about_person(r["text"])}
                                                for r in note.get("reasons") or []],
                                    "places": [{**p, "why": report_logic.about_person(p["why"])}
                                               for p in note.get("places") or []]}
                for c, label in zip(ctxs, labels)
                for name, note in (c.get("coverage_notes") or {}).items()}
    # Each person's gene pairs speak of that person's file, and their result anchors carry the person's slot so two
    # people's APOE results are two ids (`phenotype_section.html.j2`).
    for c, label in zip(ctxs, labels):
        for p in c.get("phenotype_modules") or []:
            for g in p.get("genes") or []:
                _name_in_ai_links(g.get("ai_explain_links"), label)
    phenotype = [{**p, "display_name": f"{p['display_name']} · {label}", "person_label": label, "person_slot": slot,
                  "anchor": f"{p.get('anchor') or 'module-' + p['module_name']}-{slot}"}
                 for slot, (c, label) in enumerate(zip(ctxs, labels)) for p in c.get("phenotype_modules") or []]
    # One Drug Response tab for everyone: each person's section keeps its heading, the tab label is shared.
    # A drug-response module every person ran is one table, a column per person; one only some ran keeps its
    # per-person sections.
    pgx_each = [{p["module_name"]: p for p in c.get("pgx_modules") or []} for c in ctxs]
    pgx_shared = [name for name in pgx_each[0] if all(name in each for each in pgx_each)]
    pgx_compare = [merge_drug_response([each[name] for each in pgx_each], labels,
                                       [read_unread_sites(d / "modules", name) for d in sample_dirs]) for name in pgx_shared]
    for mod in pgx_compare:
        for person, c in zip(mod["people"], ctxs):
            person["superpopulation"] = c.get("sample_superpopulation")
    pgx = [{**p, "module_name": f"{p['module_name']}-{slot}", "display_name": f"{p['display_name']} · {label}",
            "tab_label": p["display_name"], "person_label": label}
           for slot, (c, label) in enumerate(zip(ctxs, labels)) for p in c.get("pgx_modules") or []
           if p["module_name"] not in pgx_shared]
    # The same results in one table, a column per person, above each person's own blocks.
    combined = compare_gene_pairs([[p for p in phenotype if p["person_slot"] == slot] for slot in range(len(labels))],
                                  labels)
    by_gene = genes_across_modules(other + pgx_compare, combined, len(labels))
    models_each = [c.get("model_modules") or [] for c in ctxs]
    models = compare_models(models_each, labels, [c.get("sample_superpopulation") for c in ctxs])
    for mod in models:
        if mod["module_name"] in mismatched:
            mod["version_note"] = "Versions differ: " + ", ".join(
                f"{label} {v}" for label, (v, _) in mismatched[mod["module_name"]].items()) + "."
    # A module of prediction models alone has no variant table that already counts it.
    model_only = [m for m in models if m["module_name"] not in names]
    who = _join_words(labels)
    # Any member of another species makes the page one about animals, without human identifier links.
    other_species = next((c["other_species"] for c in ctxs if c.get("other_species")), {})
    subj = report_logic.subject_words(other_species)
    # Drug Response and the gene-pair callers are read per person, not merged: say so with the count, so "17
    # modules" beside a sample's 18 does not read as one lost (astra's round 2, 2026-12-22).
    # A module's gene pairs (Combined results) are per person too, though its variant table may be merged, so they
    # are named as one item, never as the module.
    separate = sorted({p["display_name"] for c in ctxs for p in c.get("pgx_modules") or []
                       if p["module_name"] not in pgx_shared})
    if any(c.get("phenotype_modules") for c in ctxs):
        separate.append(report_logic.GENE_RESULTS_TITLE)
    compared = len(other) + len(pgx_compare) + len(model_only)
    # None compared is not counted: "0 modules compared side by side" headed a page of gene types (2026-12-25).
    count = "; ".join(([f"{compared} {'module' if compared == 1 else 'modules'} compared side by side"] if compared else [])
                      + ([f"{_join_words(separate)} shown separately for each {subj['one']}"] if separate else []))
    shown = [m["display_name"] for m in other] + [m["display_name"] for m in pgx_compare + model_only]
    # Sixteen dogs' names filled the first screen in the heading's type (2026-12-30); "Samples" under it names everyone.
    heading_names = who if len(who) <= HEADING_NAMES_MAX else f"{len(labels)} {subj['many']}"
    # Its own gene pairs, shown per person under their own heading, are still that one module's.
    only_module = shown[0] if len(shown) == 1 and set(separate) <= {report_logic.GENE_RESULTS_TITLE} else ""
    # How to read a row sits beside each table (`compare_table_shell`), so the header stays one line.
    description = f"{count}." if compared else f"Each {subj['one']}'s results for the same genes, side by side."
    if not_compared:
        description += f" Not compared here: {', '.join(not_compared)}."
    summaries = [{"label": label, "s": _with_person_anchors(c.get("opening_summary"),
                                                           _person_renames(c, slot, frozenset(pgx_shared)))}
                 for slot, (c, label) in enumerate(zip(ctxs, labels))]
    link_glance_to_rows(summaries, other, pgx_compare)
    confirm_first = group_steps(summaries)
    # Each person's own rows, as their single report has them, never the merged ones.
    ages = None if other_species else ages_view(
        list(zip(labels, [c.get("other_modules") or [] for c in ctxs], birth_dates(sample_dirs, sample_details))), date.today(),
        merged_rows(other), sexes)
    # The scores computed for each sample, one row per score and a column per person: the first person's section
    # alone stood here, headed "Your percentile" (found 2026-12-23).
    traits = sorted({t["trait"] for c in ctxs for t in c.get("prs_traits") or []}, key=str.lower)
    prs = [{"trait": trait, "scores": compare_scores(
        [next((t["scores"] for t in c.get("prs_traits") or [] if t["trait"] == trait), []) for c in ctxs])}
        for trait in traits]
    context = {**ctxs[0], "other_modules": other, "phenotype_modules": phenotype, "pgx_modules": pgx,
               "longevity": None, "coverage_notes": coverage, "prs_traits": [], "prs_compare": prs,
               "pgx_compare": pgx_compare,
               "model_modules": [], "model_compare": models,
               "has_score_charts": any(r.get("chart") for m in other for r in m.get("pgs_compare") or []),
               "expression_shown": any(c.get("expression_shown") for c in ctxs),
               "combined_compare": combined,
               "by_gene": by_gene,
               "ages": ages,
               "opening_summaries": summaries,
               "glance_table": glance_table(glance_findings(summaries)),
               "glance_findings": glance_findings(summaries),
               "glance_limits": shared_limits(summaries),
               "confirm_first": confirm_first,
               "comparison_overview": comparison_overview(other, summaries, ctxs, labels, sample_dirs),
               # Each person's stored ancestry answers side by side, one colour per group for everyone (Anton, 2026-12-24).
               "ancestry_models": ancestry_models_view([(label, d, c.get("run_species"))
                                                        for d, c, label in zip(sample_dirs, ctxs, labels)]),
               # One module compared: the heading and the tab's title name it, not only the people (the module seat's
               # reviewer, 2026-12-24, of a page headed by seven names and no trait).
               "sample_name": who, "report_title": (f"{only_module}: " if only_module else "") + f"{heading_names}, side by side",
               "report_description": description,
               # The people compared, so shared text speaks of their files, never of "your file" (astra's round 2).
               "comparison_labels": labels,
               "file_origin": {},
               "imputed_people": [label for label, d in zip(labels, sample_dirs) if report_logic.file_origin(d)["imputed"]],
               "texts_moved": moved,
               "other_species": other_species,
               "module_exclusions": [e for c in ctxs for e in c.get("module_exclusions") or []]}
    return {"context": context, "labels": labels, "mismatched": mismatched, "texts_moved": moved, "not_compared": not_compared,
            "modules": [m["module_name"] for m in other + pgx_compare + model_only], "per_person": separate,
            "rows": manifest_rows(other + pgx_compare, labels),
            "predictions": model_records(models_each, labels),
            "confirm_first": step_records(confirm_first),
            "by_gene": [{"gene": g["gene"], "modules": sorted(g["modules"]),
                         "rows": [x["row"] for x in g["lines"] if x["row"]]} for g in by_gene],
            "unread": {m["module_name"]: {"count": m["unread_count"], "listed": m["unread"]} for m in other},
            "counts": {m["module_name"]: {k: sum(1 for v in m["variants"] if v.get("pair_first") and v["compare_kind"] == k)
                                          for k in COMPARE_ORDER} for m in other}}


def manifest_rows(modules: list[dict], labels: list[str]) -> list[dict]:
    """One record per compared position, as the page shows it, for check-report (the lead, 2026-12-24: a comparison's
    bars and study figures were not checked at all). Each person's row is the single report's own record
    (`run_manifest._variant_record`) or None, with why there is none; the page's cell carries the same `row_target`
    as `data-row` and the label as `data-person`. Modules shown one table per trait are walked per trait, as rendered."""
    rows: list[dict] = []
    for mod in modules:
        tables = ([(g.get("title"), g.get("positions") or []) for g in mod["groups"]] if mod.get("groups")
                  else [(None, mod.get("positions") or [])])
        for group, positions in tables:
            for pos in positions:
                people: dict[str, Optional[dict]] = {}
                why: dict[str, str] = {}
                for slot, label in enumerate(labels):
                    cell = pos["cells"][slot]
                    people[label] = _variant_record(mod["module_name"], cell) if cell is not None else None
                    if cell is None:
                        filled = (pos.get("filled") or {}).get(slot)
                        why[label] = ("another change than the module tests here" if filled and filled.get("other_change")
                                      else "a genotype the module gives no result for" if filled
                                      else (pos.get("missing") or {}).get(slot) or "no result")
                rows.append({"module": mod["module_name"], "group": group, "row_target": pos.get("row_target"),
                             "people": people, "why_none": why})
    return rows


#: What a file name cannot hold on Linux, macOS or Windows; a slash in a name led the path into a missing folder.
_NOT_IN_FILE_NAMES = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_FILE_WORDS_BYTES = 150


def _file_words(labels: list[str]) -> str:
    """The people's names as part of a file name, cut where many long names would pass a file system's 255 bytes."""
    words = _NOT_IN_FILE_NAMES.sub("-", "_".join(labels)).encode("utf-8")
    return words[:_FILE_WORDS_BYTES].decode("utf-8", "ignore").rstrip(" .")


def write_comparison(sample_dirs: list[Path], labels: list[str], out_dir: Path, user_name: str = "",
                     pgs_ids: Optional[list[str]] = None) -> Path:
    """Render the comparison into ``out_dir`` (a user's folder, never a sample's) with a manifest beside it."""
    with start_action(action_type="write_comparison", samples=[str(d) for d in sample_dirs]):
        built = build_comparison(sample_dirs, labels, user_name, pgs_ids)
        environment = report_logic.report_environment(human_links=not built["context"].get("other_species"))
        html = environment.get_template("longevity_report.html.j2").render(**built["context"])
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        path = out_dir / f"comparison_{_file_words(labels)}_{stamp}.html"
        # Each row's details and each table's rows past its preview go into compressed blocks the page decodes on
        # demand: seven people's comparison was 367 MB and over 30 s to open, 29 MB with this (2026-12-22).
        path.write_text(inline_grid_library(defer_rows(report_logic.strip_indentation(html))), encoding="utf-8")
        manifest = {"kind": "comparison", "samples": [str(d) for d in sample_dirs], "labels": labels,
                    "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "report_code": report_code_revision(),
                    "modules": built["modules"], "not_compared": built["not_compared"],
                    "per_person": built["per_person"],
                    "versions_differ": {k: {label: list(v) for label, v in per.items()}
                                        for k, per in built["mismatched"].items()},
                    # Whose results another build of a module read than the one the page's texts come from.
                    "texts_moved": built["texts_moved"],
                    "counts": built["counts"],
                    # Each person's row at each compared position, for check-report; a manifest without this key
                    # predates it.
                    "rows_recorded": True, "rows": built["rows"],
                    # Each person's record of each prediction model shown.
                    "predictions": built["predictions"],
                    # The By gene tab: each gene two or more modules read, with the rows it lists.
                    "by_gene": built["by_gene"],
                    # The results that would call for a step, as listed under the warning.
                    "confirm_first": built["confirm_first"],
                    # Each module's positions no one has a row at: how many, and those the page lists, with why.
                    "unread_by_everyone": built["unread"]}
        path.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        return path
