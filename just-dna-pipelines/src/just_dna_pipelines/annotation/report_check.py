"""Checks on a rendered report against its run manifest, so a review runs code, not a script (RM18).

Anton, 2026-12-14, through just-dna-curation: "to avoid any throw-away scripting". Each check reads the HTML
the reader gets and compares it with the manifest written beside it (`run_manifest.py`) and with itself.
A finding names the module, the row and the check. Three outcomes per check: passed, failed, or
not_assessed with the reason (never silence), as the MCP server's findings are.

- ``evidence``: the Evidence cell's paper and analysis counts equal the expanded studies table, and its
  population line is consistent with that table (text it quotes is in the table; "not specified" only
  when the table names no population);
- ``columns``: the shared column set (just-dna-curation docs/FORMATS.md) is present where the rows carry
  its data;
- ``bars``: a bar only on a row the manifest records as per copy, both ends labelled, each sign held to
  its word;
- ``ancestry``: the row's ancestry mark is the manifest's match for it;
- ``prediction``: a prediction model's percentages are its probabilities' own and add up to one, the outcome
  named most likely has the largest, and status, probabilities and inferred marks equal the manifest's (RM24);
- ``layout``: no variant table wider than its container at 1366, 1500 and 1920 px, by headless Chromium;
  not_assessed where Chromium is missing.
"""

import json
import math
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional

from just_dna_pipelines.annotation.deferred_rows import restore_rows
from just_dna_pipelines.annotation.grid_library import without_grid_library
from just_dna_pipelines.annotation.run_manifest import run_manifest_path

LAYOUT_WIDTHS = (1366, 1500, 1920)
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_ANCESTRY_MARKS = {
    "included": "✓ studies include your ancestry",
    "not_included": "⚠ no study in your ancestry",
    "no_match_coded": "no match among coded studies",
    "unknown": "? ancestry match unknown",
}


@dataclass
class Node:
    tag: str
    attrs: dict
    children: list = field(default_factory=list)
    parent: Optional["Node"] = None

    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def text(self) -> str:
        return "".join(c if isinstance(c, str) else c.text() for c in self.children)

    def elements(self) -> list["Node"]:
        return [c for c in self.children if isinstance(c, Node)]

    def find_all(self, tag: Optional[str] = None, cls: Optional[str] = None) -> list["Node"]:
        found = []
        for c in self.elements():
            if (tag is None or c.tag == tag) and (cls is None or cls in c.classes()):
                found.append(c)
            found.extend(c.find_all(tag, cls))
        return found


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("document", {})
        self.current = self.root

    def handle_starttag(self, tag: str, attrs: list) -> None:
        node = Node(tag, dict(attrs), parent=self.current)
        self.current.children.append(node)
        if tag not in _VOID:
            self.current = node

    def handle_endtag(self, tag: str) -> None:
        node = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        self.current.children.append(data)


def parse_html(html: str) -> Node:
    builder = _TreeBuilder()
    builder.feed(html)
    return builder.root


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Finding:
    check: str
    outcome: str  # passed | failed | not_assessed
    where: str
    detail: str


def _record_for(tr: Node, cells: list[Node], rsid: str, genotype: str,
                by_module: dict[tuple[str, str, str], list[dict]],
                by_key: dict[tuple[str, str], list[dict]]) -> Optional[dict]:
    """The manifest's record of a page row: its module's (named by the section's id, ``module-<name>``), then the
    one whose result is the row's Finding; a row outside any module section, or one its module does not record,
    falls back to the rsID and genotype."""
    section = _section_of(tr)
    module = (section.attrs.get("id") or "").removeprefix("module-") if section is not None else ""
    candidates = by_module.get((module, rsid, genotype)) if module else None
    if not candidates:
        same = by_key.get((rsid, genotype)) or []
        return same[-1] if same else None
    if len(candidates) == 1:
        return candidates[0]
    finding = next((_squash(c.text()) for c in cells if "finding-cell" in c.classes()), "").removeprefix("If assumed: ")
    # A comparison's cell leaves out a figure the position's own column gives (`compare_report.finding_beside_the_measure`).
    return next((r for r in candidates if (r.get("result") or "") == finding),
                next((r for r in candidates if finding and (r.get("result") or "").startswith(f"{finding} (")), candidates[0]))


def _row_key(cells: list[Node]) -> tuple[str, str]:
    """(rsID, genotype) of a summary row: the Gene cell's link text, the genotype cell's first line."""
    rsid = ""
    for link in cells[1].find_all("a") if len(cells) > 1 else []:
        if re.fullmatch(r"rs\d+", _squash(link.text())):
            rsid = _squash(link.text())
    if not rsid and len(cells) > 1:
        small = cells[1].find_all("small")
        rsid = _squash(small[0].text()) if small else ""
    genotype = ""
    # A comparison's row has a genotype cell per person after the shared Evidence: the row is named by the first.
    marked = [c for c in cells if "genotype-cell" in c.classes()]
    cell = marked[0] if marked else (cells[2] if len(cells) > 2 else None)
    if cell is not None:
        m = re.match(r"\s*([A-Za-z*\-]+(?:[/|][A-Za-z*\-]+)?)", cell.text())
        genotype = m.group(1) if m else ""
        genotype = re.sub(r"(read|inferred)$", "", genotype)
    return rsid, genotype


def _studies(detail: Node) -> list[dict]:
    """The expanded row's Supporting studies table: PubMed id and population per analysis (a line standing for
    several analyses with the same details, `data-analyses`, counts that many times)."""
    found = []
    for table in detail.find_all("table"):
        heads = [c for c in table.elements() if c.tag == "thead"]
        if not heads:
            continue  # the detail table itself: its row labels are not a studies header
        head = [_squash(th.text()) for th in heads[0].find_all("th")]
        if "PubMed ID" not in head or "Population" not in head:
            continue
        pi, po = head.index("PubMed ID"), head.index("Population")
        for tr in table.find_all("tbody")[0].find_all("tr") if table.find_all("tbody") else []:
            tds = [c for c in tr.elements() if c.tag == "td"]
            if len(tds) > max(pi, po):
                # The link's own text: the cell goes on with "2 analyses with the same details", which ran into the id
                # (34887591 read as 348875912, a second paper; the cohort report of 2026-12-25).
                links = tds[pi].find_all("a")
                pmid = _squash((links[0] if links else tds[pi]).text())
                found.extend([{"pmid": pmid, "population": _squash(tds[po].text())}] * int(tr.attrs.get("data-analyses") or 1))
    return found


def _person_cols(node: Node) -> list[Node]:
    """A comparison's blocks of one named person (`div.person-col`, headed by `.person-head`), outermost only."""
    found = []
    for el in node.elements():
        if el.tag == "div" and "person-col" in el.classes():
            found.append(el)
        else:
            found.extend(_person_cols(el))
    return found


def _person_label(col: Node) -> str:
    heads = [h for h in col.elements() if "person-head" in h.classes()]
    return _squash(heads[0].text()) if heads else ""


def _check_evidence(where: str, cell: Node, studies: list[dict], record: Optional[dict] = None) -> list[Finding]:
    text = _squash(cell.text())
    if text in ("", "–"):
        return [Finding("evidence", "passed" if not studies else "failed", where,
                        "no Evidence and no studies" if not studies else f"{len(studies)} studies, no Evidence")]
    out = []
    papers = len({s["pmid"] for s in studies if s["pmid"]})
    m = re.search(r"(\d+) papers?(?:, (\d+) analyses)?", text)
    if m is None:
        out.append(Finding("evidence", "failed", where, f"no paper count in {text!r}"))
    else:
        shown_papers, shown_analyses = int(m.group(1)), int(m.group(2) or m.group(1))
        ok = shown_papers == papers and shown_analyses == len(studies)
        out.append(Finding("evidence", "passed" if ok else "failed", where,
                           f"cell {shown_papers} papers / {shown_analyses} analyses; table {papers} / {len(studies)}"))
    populations = [s["population"] for s in studies if s["population"]]
    if "Population not specified" in text:
        out.append(Finding("evidence", "failed" if populations else "passed", where,
                           "'not specified' while the studies table names a population" if populations
                           else "not specified, and the table names none"))
    elif "(population not coded)" in text or ((record or {}).get("evidence") or {}).get("population_coverage") == "text":
        # An animal's report names the breed without the note (`_evidence_summary`), so the manifest says it is words.
        quoted = re.split(r"\s*\(population not coded\)|\s\d+ papers?\b", text)[0]
        first = quoted.split(";")[0].strip().rstrip("…").strip()
        ok = any(first[:20] in p for p in populations) if first else False
        out.append(Finding("evidence", "passed" if ok else "failed", where,
                           f"uncoded population {first!r} {'found' if ok else 'not found'} in the studies table"))
    return out


def _check_bar(where: str, row: Node, record: Optional[dict]) -> list[Finding]:
    bars = row.find_all("span", "effect-bar")
    if not bars:
        return []
    out = []
    model = ((record or {}).get("effect") or {}).get("model")
    if record is None:
        out.append(Finding("bars", "not_assessed", where, "row not in the manifest"))
    else:
        # `genotype`: a carrier estimate drawn for the reader's own genotype (issue 47), never multiplied.
        out.append(Finding("bars", "passed" if model in ("per_copy", "genotype") else "failed", where,
                           f"bar drawn; manifest model {model!r}"))
    # Each bar's ends are the ones in its own cell: a comparison row holds one effect cell per person, and a
    # study dot's numbered axis beside another person's bar is not that bar's.
    for cell in row.find_all("div", "effect-bar-cell"):
        ends = cell.find_all("span", "effect-bar-ends")
        labels = [_squash(s.text()) for s in ends[0].elements()] if ends else []
        raw = [s.text() for s in ends[0].elements()] if ends else []
        ok = (len(labels) == 2 and labels[0].startswith("−") and labels[1].startswith("+")
              and all(" " in r[:3] for r in raw))
        out.append(Finding("bars", "passed" if ok else "failed", where,
                           f"ends {labels!r}{'' if ok else ' (need − and + labels, each sign held by a no-break space)'}"))
    return out


def _check_weak_reading(where: str, row: Node, record: Optional[dict]) -> list[Finding]:
    """A row is marked a weak reading exactly where the run's own record of the caller's numbers gives a reason
    (`report_logic.caller_confidence`); not judged for a row the manifest does not hold (a comparison's)."""
    if record is None or "caller" not in record:
        return []
    marked = bool(row.find_all("span", "weak-call"))
    reasons = (record.get("caller") or {}).get("weak") or []
    ok = marked is bool(reasons)
    return [Finding("weak_reading", "passed" if ok else "failed", where,
                    f"marked weak: {marked}; the run records {len(reasons)} reason(s)" + (f": {'; '.join(reasons)}" if reasons else ""))]


_PER_COPY_WORDS = re.compile(r"/\s*copy\b|per copy\b", re.I)


def _check_per_copy_agreement(where: str, record: Optional[dict]) -> list[Finding]:
    """A read row whose Finding states a per-copy estimate must show it per copy, never "as reported" for want of a
    per-copy unit (coronary 2.4.1, MECOM rs11721038: "OR 0.956/copy" over "as reported", the model reviewer,
    2026-12-18). An inferred row is shown as reported on purpose, and is not judged."""
    if record is None or record.get("call_status") != "called" or not _PER_COPY_WORDS.search(record.get("result") or ""):
        return []
    effect = record.get("effect") or {}
    # Only a missing per-copy unit contradicts the Finding; a module's own flag (strand_unconfirmed,
    # dosage_model_poor) withholds the bar on purpose and is the module's to reconcile with its wording.
    ok = effect.get("model") != "as_reported" or "effect_unit" not in (effect.get("missing") or "")
    return [Finding("per_copy", "passed" if ok else "failed", where,
                    f"Finding says per copy; effect {effect.get('model')!r}"
                    + ("" if ok else f" ({effect.get('missing') or 'no reason'})"))]


@dataclass
class _PersonCells:
    """One person's cells of a comparison row (`data-row`, `data-person`), read where a single report's row is
    read: the checks ask it for the same marks. It has no expanded row of its own, since a comparison's holds
    everyone's side by side, so what is read from an expanded row is not judged per person."""

    cells: list[Node]
    parent: Optional[Node] = None

    def find_all(self, tag: Optional[str] = None, cls: Optional[str] = None) -> list[Node]:
        found = []
        for cell in self.cells:
            if (tag is None or cell.tag == tag) and (cls is None or cls in cell.classes()):
                found.append(cell)
            found.extend(cell.find_all(tag, cls))
        return found


def _recorded_people(manifest: dict) -> dict[tuple[str, str], Optional[dict]]:
    """A comparison manifest's rows (`rows_recorded`): each person's record at each position, by the row's target on
    the page and the person's label; None where that person has no row there."""
    return {(row["row_target"], label): record
            for row in manifest.get("rows") or [] for label, record in (row.get("people") or {}).items()}


def _check_comparison_row(where: str, tr: Node, people: dict[tuple[str, str], Optional[dict]]) -> list[Finding]:
    """Each person's cells of one comparison row against that person's own record, as a single report's row is."""
    by_person: dict[tuple[str, str], list[Node]] = {}
    for cell in tr.find_all():
        if "data-row" in cell.attrs and "data-person" in cell.attrs:
            by_person.setdefault((cell.attrs["data-row"], cell.attrs["data-person"]), []).append(cell)
    out: list[Finding] = []
    if not by_person:
        return [Finding("cohort", "not_assessed", where, "the row's cells name no person; the page predates the record")]
    for (target, label), cells in by_person.items():
        mine = f"{where} · {label}"
        if (target, label) not in people:
            out.append(Finding("cohort", "failed", mine, f"the page shows a cell the manifest has no entry for ({target})"))
            continue
        record = people[(target, label)]
        own = _PersonCells(cells)
        shows_result = bool(own.find_all("span", "effect-bar") or own.find_all("div", "study-estimate"))
        if record is None:
            # No row for this person at the position: no bar and no study figure may be theirs. Their own reading
            # may still be shown (a genotype the module gives no result for is said, not hidden).
            out.append(Finding("cohort", "failed" if shows_result else "passed", mine,
                               "an effect is shown where the run has no row" if shows_result else "no row, and no effect shown"))
            continue
        out.extend(_check_bar(mine, own, record))
        out.extend(_check_weak_reading(mine, own, record))
        out.extend(_check_per_copy_agreement(mine, record))
        out.extend(_check_study_estimate(mine, own, record))
    return out


def _detail_row(row: Node) -> Optional[Node]:
    """The expanded row right after a summary row, or None."""
    if isinstance(row, _PersonCells) or row.parent is None:
        return None
    siblings = row.parent.elements()
    i = siblings.index(row)
    nxt = siblings[i + 1] if i + 1 < len(siblings) else None
    return nxt if nxt is not None and "variant-detail" in nxt.classes() else None


def _check_study_estimate(where: str, row: Node, record: Optional[dict]) -> list[Finding]:
    """A row drawn without a bar shows the run's kind of study estimate (the model reviewer, 2026-12-18), and an
    unresolved allele says nothing about the reader: no dot, no allele count."""
    shown = [d for d in row.find_all("div", "study-estimate")]
    if not shown:
        return []
    kind = shown[0].attrs.get("data-kind")
    recorded = ((record or {}).get("effect") or {}).get("study") if record else None
    bad = []
    if record is not None and "study" in (record.get("effect") or {}) and recorded != kind:
        bad.append(f"shows {kind!r}; the run recorded {recorded!r}")
    text = _squash(shown[0].text())
    if kind == "unresolved" and (shown[0].find_all("span", "effect-dot") or "You carry" in text or "Inferred, not read:" in text):
        bad.append("an unresolved allele shows a dot or the reader's allele count")
    if kind == "unresolved":
        # Read from the page alone, never from the manifest's effect_copies (the model reviewer, 2026-12-19): the
        # genotype cell marks no letter as the study's, and the expanded row counts no copies.
        if row.find_all("strong", "effect-allele"):
            bad.append("an unresolved allele is marked on the reader's genotype")
        detail = _detail_row(row)
        if detail is not None and "Copies of the version the study measured" in _squash(detail.text()):
            bad.append("an unresolved allele has its copies counted")
    if kind == "dot" and not shown[0].find_all("span", "effect-dot"):
        bad.append("a study dot without its mark")
    # "per A" claims a per-copy model; beside "did not specify how the effect changes with each copy" it
    # contradicts itself (the model reviewer, 2026-12-19: 266 such findings across eyes, gut, skin and lipid).
    if "did not specify how the effect changes with each copy" in f"{text} {shown[0].attrs.get('title') or ''}" and re.search(r"\bper [ACGT]+\b", text):
        bad.append("says 'per <allele>' while the study states no per-copy model")
    if record is None:
        return [Finding("study", "not_assessed", where, "row not in the manifest")]
    return [Finding("study", "failed" if bad else "passed", where, "; ".join(bad) or f"{kind} as recorded")]


def _check_ancestry(where: str, cell: Node, record: Optional[dict]) -> list[Finding]:
    if record is None:
        return []
    if "ancestry_match" not in record:
        return [Finding("ancestry", "not_assessed", where, "the manifest predates ancestry matching")]
    match = record.get("ancestry_match")
    text = _squash(cell.text())
    if match is None:
        shown = [k for k, mark in _ANCESTRY_MARKS.items() if mark in text]
        return [Finding("ancestry", "failed" if shown else "passed", where,
                        f"mark {shown} shown with no match recorded" if shown else "no match recorded, none shown")]
    mark = _ANCESTRY_MARKS[match]
    others = [k for k, m in _ANCESTRY_MARKS.items() if k != match and m in text]
    ok = mark in text and not others
    return [Finding("ancestry", "passed" if ok else "failed", where, f"manifest {match!r}; cell {text[-80:]!r}")]


def _check_columns(module_rows: list[dict], tables: list[Node]) -> list[Finding]:
    out = []
    for i, table in enumerate(tables, 1):
        # A header's name is its own text before any child element: the Effect header carries its scale line
        # after a <br>, which joined to the name read "Effectpoints on a self-rated...".
        head = {_squash(next((c for c in th.children if isinstance(c, str) and c.strip()), ""))
                for th in table.find_all("thead")[0].find_all("th")} if table.find_all("thead") else set()
        # One rsID can stand in several tables of a module, one per trait, each with its own effect: a row is
        # matched by its rsID and its Finding text, never by the rsID alone.
        rows_here = set()
        for tr in table.find_all("tr", "variant-summary"):
            cells = [c for c in tr.elements() if c.tag == "td"]
            finding = next((_squash(c.text()) for c in cells if "finding-cell" in c.classes()), "")
            rows_here.add((_row_key(cells)[0], finding.removeprefix("If assumed: ")))
        relevant = [r for r in module_rows if (r.get("rsid"), r.get("result") or "") in rows_here]
        # A report about one animal heads the column "The dog's genotype" (`subject_words`).
        need = {"Gene", next((h for h in head if re.fullmatch(r"The .+'s genotype", h)), "Your genotype")}
        if any(r.get("result") for r in relevant):
            need.add("Finding")
        if any(r.get("evidence") for r in relevant):
            need.add("Evidence")
        if any((r.get("effect") or {}).get("model") for r in relevant):
            need.add("Effect")
        missing = sorted(need - head)
        out.append(Finding("columns", "failed" if missing else "passed", f"table {i}",
                           f"missing {missing}" if missing else f"has {sorted(need)}"))
    return out


def _enclosing_person(node: Node) -> Optional[str]:
    """The label of the comparison person-block holding a node, or None outside one."""
    up = node.parent
    while up is not None:
        if up.tag == "div" and "person-col" in up.classes():
            return _person_label(up)
        up = up.parent
    return None


def _names_in(mark: str, lead: str, tail: str) -> list[str]:
    """The people a comparison's ancestry mark names: "✓ includes Anton and Livia's ancestry (EUR)" → both."""
    if not mark.startswith(lead) or tail not in mark:
        return []
    return mark[len(lead):mark.index(tail)].split(" and ")


def _person_marks(rows: list[Node], label: str, slot: int) -> tuple[int, int]:
    """In a comparison, how many rows read for `label` (their genotype cell, `person-<slot>`, not inferred) mark the
    studies as including that person's ancestry, and how many as not. A comparison shows only those two marks per
    person (`compare_ancestry_note`), and its sentence counts the person's read rows only."""
    included = not_included = 0
    for tr in rows:
        own = [c for c in tr.find_all("td", "genotype-cell") if f"person-{slot}" in c.classes()]
        if not own or "inferred" in _squash(own[0].text()).lower():
            continue
        marks = [_squash(m.text()) for c in tr.find_all("td", "evidence-cell") for m in c.find_all("small", "ancestry-match")]
        # Three or more people who all share it read "✓ includes everyone's ancestry" (seven names made the column
        # a word per line).
        included += any(
            label in names or names == ["everyone"] for names in (_names_in(m, "✓ includes ", "'s ancestry") for m in marks)
        )
        not_included += any(label in _names_in(m, "⚠ no study in ", "'s ancestry") for m in marks)
    return included, not_included


def _check_ancestry_summaries(root: Node) -> list[Finding]:
    """A section's ancestry sentence agrees with its rows (the model reviewer, 2026-12-14): it never says no
    population is given, or that no codes exist, while a row of the section shows a population or a mark. In a
    comparison each person's sentence is held to the marks that name that person."""
    out = []
    for i, summary in enumerate(root.find_all("p", "ancestry-summary"), 1):
        section = summary.parent
        while section is not None and "report-section" not in section.classes() and section.tag != "section":
            section = section.parent
        if section is None:
            continue
        # Read rows only: rows inferred for everyone, folded or greyed in a short table, are never counted in the sentence.
        read_rows = [tr for tr in section.find_all("tr", "variant-summary")
                     if "all-inferred" not in tr.classes() and not any("Inferred" in (a.parent.attrs.get("id") or "") for a in [tr] if a.parent)]
        cell_nodes = [c for tr in read_rows for c in tr.find_all("td", "evidence-cell")]
        cells = [_squash(c.text()) for c in cell_nodes]
        text = _squash(summary.text())
        person = _enclosing_person(summary)
        where = f"section summary {i}" + (f" ({person})" if person else "")
        named = [c for c in cells if c not in ("", "–") and "Population not specified" not in c]
        if person:
            labels = [_person_label(c) for c in _person_cols(section)]
            slot = labels.index(person) if person in labels else -1
            included, not_included = _person_marks(read_rows, person, slot)
            coded = included + not_included  # a lower bound: "no match among coded studies" is not shown per person
        else:
            included = sum("✓ studies include" in c for c in cells)
            coded = sum(("✓ studies include" in c) or ("⚠ no study" in c) or ("no match among coded" in c)
                        for c in cells)
        bad = []
        if ("No study of these results gives a population" in text or "no study names its ancestry" in text.lower()
                or "do not say which population they studied" in text) \
                and named:
            bad.append(f"says no study gives a population or names its ancestry; {len(named)} rows name one")
        if "no ancestry codes are available" in text and coded:
            bad.append(f"says no codes are available; {coded} rows are matched")
        stated = re.search(r"Of the (\d+) results read from (?:your|.+?'s) file whose studies carry ancestry codes, "
                           r"(\d+) include", text)
        if stated:
            said = (int(stated.group(1)), int(stated.group(2)))
            if person and (said[1] != included or coded > said[0]):
                bad.append(f"says {said[1]} of {said[0]}; the rows mark {included} included, {not_included} not")
            elif not person and said != (coded, included):
                bad.append(f"says {said[1]} of {said[0]}; the rows show {included} of {coded}")
        if person and re.search(r"\byour (file|ancestry)\b", text):
            bad.append("a comparison's sentence says 'your' instead of naming the person")
        out.append(Finding("ancestry", "failed" if bad else "passed", where, "; ".join(bad) or "agrees with its rows"))
    return out


#: Words an empty display must not use: a file that lists only differences cannot prove an absence.
_ALL_CLEAR_WORDS = ("reassuring", "all clear", "all-clear", "nothing to worry")


def _section_of(node: Node) -> Optional[Node]:
    section = node.parent
    while section is not None and section.tag != "section":
        section = section.parent
    return section


def _check_empty_displays(root: Node, manifest: Optional[dict]) -> list[Finding]:
    """A section that shows "none found" (the model reviewer, 2026-12-18: the checker ran no check on them):
    it has no rows in the page or the manifest, says no all-clear, and its count of positions with a clear
    result is the run's own, within the panel's positions."""
    out = []
    rows = (manifest or {}).get("rows") or []
    coverage = {m.get("name"): m.get("coverage") for m in (manifest or {}).get("modules") or []}
    for empty in root.find_all("p", "no-results"):
        section = _section_of(empty)
        if section is None:
            continue
        module = (section.attrs.get("id") or "").removeprefix("module-")
        where = f"empty section {module or '?'}"
        text = _squash(section.text()).lower()
        bad = []
        shown = section.find_all("tr", "variant-summary")
        if shown:
            bad.append(f"says none found beside {len(shown)} rows")
        recorded = [r for r in rows if r.get("module") == module and r.get("call_status") != "uncovered"]
        if manifest is not None and recorded:
            bad.append(f"says none found; the manifest records {len(recorded)} rows")
        bad.extend(f"says {w!r}" for w in _ALL_CLEAR_WORDS if w in text)
        for calls in section.find_all("p", "panel-calls"):
            called, sites = int(calls.attrs.get("data-called", -1)), int(calls.attrs.get("data-sites", -1))
            cov = coverage.get(module)
            if not 0 <= called <= sites:
                bad.append(f"says {called} of {sites} positions")
            if manifest is not None and cov is not None and (cov.get("called"), cov.get("sites")) != (called, sites):
                bad.append(f"says {called} of {sites}; the run counted {cov.get('called')} of {cov.get('sites')}")
            if manifest is not None and cov is None:
                out.append(Finding("empty", "not_assessed", where, "the manifest predates per-module coverage"))
        out.append(Finding("empty", "failed" if bad else "passed", where, "; ".join(bad) or "no rows, no all-clear"))
    return out


def _check_confirm_first(root: Node, manifest: Optional[dict]) -> list[Finding]:
    """The list of results that would call for a step never stands without its warning, open and before the first
    step, and holds the manifest's lines (Anton, 2026-12-26). A manifest without the key predates the list."""
    recorded = (manifest or {}).get("confirm_first")
    section = next((s for s in root.find_all("section") if s.attrs.get("id") == "confirm-first"), None)
    expected = [sum(len(line["people"]) for line in recorded[kind]) for kind in ("steps", "open_steps")] if recorded else None
    if section is None:
        return ([Finding("steps", "failed", "confirm-first", f"{sum(expected)} recorded result(s) are not on the page")]
                if expected and sum(expected) else [])
    bad = []
    warnings = section.find_all("p", "confirm-warning")
    text = _squash(section.text())
    if len(warnings) != 1 or "Confirm with a medical lab or a doctor first" not in _squash(warnings[0].text()):
        bad.append("the warning to confirm the result first is missing")
    elif any(fold.find_all("p", "confirm-warning") or fold.find_all("tr") for fold in section.find_all("details")):
        bad.append("the warning or a result is folded away")
    elif section.find_all("table") and text.index("Confirm with a medical lab") > text.index(_squash(section.find_all("table")[0].text())[:40]):
        bad.append("a step stands above the warning")
    shown = [sum(len(row.find_all("li")) for row in section.find_all("tr") if key in row.attrs)
             for key in ("data-step", "data-open-step")]
    if expected is not None and shown != expected:
        bad.append(f"shows {shown} results; the manifest records {expected}")
    return [Finding("steps", "failed" if bad else "passed", "confirm-first", "; ".join(bad) or "the warning stands above the steps")]


def _percent_words(probability: float) -> str:
    percent = probability * 100
    return "under 1%" if percent < 1 else "over 99%" if percent > 99 else f"{round(percent)}%"


_YOU = re.compile(r"\byou(?:r|rs)?\b", re.I)


def _check_model_comparison(root: Node, manifest: Optional[dict]) -> list[Finding]:
    """Prediction models on a page for several people: everyone on the page has a column in each model's table, and
    it holds that person's own probabilities, or "no result" with its reason; "you" stands nowhere in it. A page of
    seven people showed the first one's alone, as "you", and passed 8,901 checks (the lead, 2027-01-01)."""
    out = [Finding("prediction", "failed", f"prediction {b.attrs.get('data-module')}/{b.attrs.get('data-model')}",
                   "one person's prediction stands on a page for several people") for b in root.find_all("article", "model-prediction")]
    blocks = {(b.attrs.get("data-module") or "", b.attrs.get("data-model") or ""): b for b in root.find_all("article", "model-compare")}
    labels = list((manifest or {}).get("labels") or [])
    recorded = (manifest or {}).get("predictions")
    records = {(r["module"], r["model"]): r["people"] for r in recorded or []}
    for module, model in sorted(set(records) - set(blocks)):
        out.append(Finding("prediction", "failed", f"prediction {module}/{model}", "recorded, and not on the page"))
    for key, block in blocks.items():
        where, bad = f"prediction {key[0]}/{key[1]}", []
        heads = [th for table in block.find_all("table", "model-people") for th in table.find_all("th", "score-person")]
        columns = [th.attrs.get("data-person") or "" for th in heads]
        if labels and columns != labels:
            bad.append(f"{len(columns)} of the page's {len(labels)} people have a column ({', '.join(columns) or 'none'})")
        if (said := _YOU.search(_squash(" ".join(_visible_text(block))))) is not None:
            bad.append(f"says {said.group(0)!r} to several people")
        reasons = {p.attrs.get("data-person") for p in block.find_all("p", "model-no-result")}
        cells = block.find_all("td", "model-cell")
        for th, person in zip(heads, columns):
            own = [c for c in cells if c.attrs.get("data-person") == person]
            shown = {c.attrs.get("data-outcome") or "": float(c.attrs["data-probability"]) for c in own if "data-probability" in c.attrs}
            status = th.attrs.get("data-status") or ""
            for c in own:
                if "data-probability" in c.attrs:
                    text, value = _squash(c.text()), float(c.attrs["data-probability"])
                    if text != _percent_words(value):
                        bad.append(f"{person}, {c.attrs.get('data-outcome')}: shows {text!r} for {value:.4f}")
            if status in ("not_assessed", "not_run"):
                if shown or any(_squash(c.text()) != "no result" for c in own):
                    bad.append(f"{person} has no result, yet the column shows one")
                if person not in reasons:
                    bad.append(f"{person} has no result and no reason is given")
            elif block.attrs.get("data-link") == "multinomial_logit" and abs(sum(shown.values()) - 1) > 1e-6:
                bad.append(f"{person}: probabilities add up to {sum(shown.values()):.6f}, not 1")
            if key not in records:
                continue
            record = records[key].get(person)
            if (record or {}).get("status", "not_run") != status:
                bad.append(f"{person}: shows status {status}; the manifest records {(record or {}).get('status', 'not_run')}")
            theirs = {o["outcome"]: o["probability"] for o in (record or {}).get("outcomes") or []}
            if set(theirs) != set(shown) or any(abs(theirs[k] - shown[k]) > 1e-9 for k in theirs):
                bad.append(f"{person}: the probabilities shown differ from the manifest's")
            counts = (str((record or {}).get("sites_called", 0)), str((record or {}).get("sites_inferred", 0)))
            if counts != (th.attrs.get("data-sites-called"), th.attrs.get("data-sites-inferred")):
                bad.append(f"{person}: the positions read and assumed differ from the manifest's")
        if recorded is not None and key not in records:
            bad.append("the manifest records no such prediction")
        if bad:
            out.append(Finding("prediction", "failed", where, "; ".join(bad)))
        elif recorded is None:
            out.append(Finding("prediction", "not_assessed", where, "no record of the predictions to hold the page to"))
        else:
            out.append(Finding("prediction", "passed", where, f"all {len(labels)} people, as recorded"))
    return out


def _check_predictions(root: Node, manifest: Optional[dict]) -> list[Finding]:
    """Each prediction model shown (RM24): the percentages are its probabilities' own, they add up to one, the
    outcome named most likely has the largest, one that was not assessed shows no probability, the inferred
    marks equal the count the section states, and all of it equals the run manifest's record."""
    out = []
    recorded = {(r.get("module"), r.get("model")): r for r in (manifest or {}).get("predictions") or []}
    for block in root.find_all("article", "model-prediction"):
        module, model = block.attrs.get("data-module") or "", block.attrs.get("data-model") or ""
        status = block.attrs.get("data-status") or ""
        where = f"prediction {module}/{model}"
        bad = []
        shown = [(o.attrs.get("data-outcome") or "", float(o.attrs.get("data-probability") or "nan"),
                  _squash("".join(n.text() for n in o.find_all("span", "model-pct"))))
                 for o in block.find_all("li", "model-outcome")]
        if status == "not_assessed" and shown:
            bad.append(f"not assessed, yet shows {len(shown)} probabilities")
        if status != "not_assessed" and block.attrs.get("data-link") == "multinomial_logit":
            total = sum(p for _o, p, _t in shown)
            if not shown or abs(total - 1) > 1e-6:
                bad.append(f"probabilities add up to {total:.6f}, not 1")
            for outcome, probability, text in shown:
                if text != _percent_words(probability):
                    bad.append(f"{outcome}: shows {text!r} for {probability:.4f}")
            named = block.attrs.get("data-most-likely") or ""
            if shown:
                top = max(p for _o, p, _t in shown)
                leaders = [o for o, p, _t in shown if math.isclose(p, top, rel_tol=1e-9)]
                threshold = float(block.attrs.get("data-calling-threshold") or 0)
                # An outcome is named only when it alone is largest and reaches the module's threshold.
                expected_name = leaders[0] if len(leaders) == 1 and top >= threshold else ""
                if named != expected_name and len(leaders) > 1:
                    bad.append(f"names {named!r} most likely; {' and '.join(leaders)} are level")
                elif named != expected_name and top < threshold:
                    bad.append(f"names {named!r} most likely; the largest probability {top:.4f} is under the "
                               f"module's threshold {threshold:g}")
                elif named != expected_name:
                    bad.append(f"names {named!r} most likely; the largest is {expected_name!r}")
        marks = [tr.attrs.get("data-evidence") for tr in block.find_all("tr", "model-position")]
        stated = int(block.attrs.get("data-sites-inferred") or 0)
        if marks.count("restored_hom_ref") != stated:
            bad.append(f"states {stated} inferred positions; the table marks {marks.count('restored_hom_ref')}")
        if len(marks) != int(block.attrs.get("data-sites") or 0):
            bad.append(f"states {block.attrs.get('data-sites')} positions; the table lists {len(marks)}")
        record = recorded.get((module, model))
        if manifest is not None and record is None:
            bad.append("the manifest records no such prediction")
        if record is not None:
            if record.get("status") != status:
                bad.append(f"shows status {status}; the manifest records {record.get('status')}")
            theirs = {o["outcome"]: o["probability"] for o in record.get("outcomes") or []}
            ours = {o: p for o, p, _t in shown}
            if set(theirs) != set(ours) or any(abs(theirs[k] - ours[k]) > 1e-9 for k in theirs):
                bad.append("the probabilities shown differ from the manifest's")
            if (record.get("most_likely") or "") != (block.attrs.get("data-most-likely") or ""):
                bad.append(f"names {block.attrs.get('data-most-likely')!r} most likely; the manifest records "
                           f"{record.get('most_likely')!r}")
        # One finding per prediction: what is wrong on the page itself fails with or without a manifest; a page
        # that is consistent in itself, with no manifest to hold it to, is not assessed, never passed.
        if bad:
            out.append(Finding("prediction", "failed", where, "; ".join(bad)))
        elif manifest is None:
            out.append(Finding("prediction", "not_assessed", where, "no run manifest to hold the page to"))
        else:
            out.append(Finding("prediction", "passed", where, "as recorded"))
    return out


# A tag a reader can see as text: markup that was escaped where it should have been rendered. Only real HTML tag
# names count, so a symbolic allele (`<DEL:1>`) or "p < 0.05" is no finding.
_SHOWN_TAG = re.compile(
    r"</?(?:span|div|a|b|i|em|strong|p|br|td|tr|th|table|small|code|ul|ol|li|sup|sub|details|summary|abbr)\b[^<>]*>",
    re.I)


# A program's own record printed as text, as Python writes one: {'label': 'Dad', 'row': None}.
_SHOWN_RECORD = re.compile(r"\{'\w+': [^{}]*\}|<[\w.]+ object at 0x")


def _visible_text(node: Node) -> list[str]:
    """Every text node a reader can see: not a script's, a style's or a template's."""
    found = []
    for child in node.children:
        if isinstance(child, str):
            found.append(child)
        elif child.tag not in ("script", "style", "template"):
            found.extend(_visible_text(child))
    return found


def _check_shown_markup(root: Node) -> list[Finding]:
    """No text on the page shows an HTML tag: the caller-confidence line of 332 rows read
    `<span title="…">35 reads here</span>` on two renders before a reviewer saw it (2026-12-24). Nor a program's own record: a medicine's advice was followed by
    `{'label': 'Dad', 'row': None}` on a full page this check passed (2026-12-28)."""
    hits = [m.group(0) for text in _visible_text(root) for m in _SHOWN_TAG.finditer(text)]
    records = [m.group(0) for text in _visible_text(root) for m in _SHOWN_RECORD.finditer(text)]
    if records:
        return [Finding("markup", "failed", "report", f"{len(records)} program record(s) shown as text, first {records[0][:60]!r}")]
    if not hits:
        return [Finding("markup", "passed", "report", "no HTML tag is shown as text")]
    return [Finding("markup", "failed", "report", f"{len(hits)} HTML tag(s) shown as text, first {hits[0][:60]!r}")]


#: The report's own wordings that address a reader as "your" (coverage reasons, the coverage note, the effect-bar
#: key). A comparison speaks of several people, so none may stand there, in a cell or a fold (the lead, 2026-12-24:
#: "Son 2: your DNA was read here..."). Module-authored text is the module's and is not matched.
_REPORT_YOUR = re.compile(
    r"\byour (?:DNA (?:was read here|has a version)|test (?:gave|did not)|file has more than one result"
    r"|own copies move)|\b(?:in|not in) your report\b|times the copies you have\b"
)


def _check_comparison_your(root: Node) -> list[Finding]:
    hits = [m.group(0) for text in _visible_text(root) for m in _REPORT_YOUR.finditer(text)]
    hits += [m.group(0) for n in root.find_all() for name in ("title", "aria-label") if name in n.attrs
             for m in _REPORT_YOUR.finditer(n.attrs[name] or "")]
    if not hits:
        return [Finding("cohort", "passed", "report", "no sentence of the report's own says 'your' to several people")]
    return [Finding("cohort", "failed", "report",
                    f"{len(hits)} sentence(s) of the report's own say 'your' on a comparison, first {hits[0]!r}")]


def _chromium() -> Optional[str]:
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        found = shutil.which(name)
        if found:
            return found
    return None


_LAYOUT_PROBE = """<script>window.addEventListener('load',function(){var out=[];
document.querySelectorAll('.table-scroll').forEach(function(s,i){var t=s.querySelector('table.variants');
if(t){out.push([i,s.clientWidth,t.scrollWidth]);}});
var p=document.createElement('pre');p.id='report-check-layout';p.textContent=JSON.stringify(out);
document.body.appendChild(p);});</script>"""


def _check_layout(html: str) -> list[Finding]:
    browser = _chromium()
    if browser is None:
        return [Finding("layout", "not_assessed", "report", "no Chromium on this machine")]
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "report.html"
        page.write_text(html.replace("</body>", _LAYOUT_PROBE + "</body>"), encoding="utf-8")
        for width in LAYOUT_WIDTHS:
            done = subprocess.run(
                [browser, "--headless=new", "--disable-gpu", "--no-sandbox", f"--window-size={width},900",
                 "--virtual-time-budget=5000", "--dump-dom", page.as_uri()],
                capture_output=True, text=True, timeout=120,
            )
            m = re.search(r'<pre id="report-check-layout">(.*?)</pre>', done.stdout, re.S)
            if m is None:
                out.append(Finding("layout", "not_assessed", f"{width}px", "the probe did not run"))
                continue
            for index, container, table in json.loads(m.group(1)):
                ok = table <= container + 1
                out.append(Finding("layout", "passed" if ok else "failed", f"{width}px table {index + 1}",
                                   f"table {table}px in a {container}px container"))
    return out


def check_report(report: Path, layout: bool = True) -> list[Finding]:
    """Every finding for one rendered report and the manifest beside it, read as rendered: rows a large report
    keeps compressed (``deferred_rows``) are put back first."""
    # As the template rendered it: a comparison's rows out of their blocks, without the grid library's own text.
    html = restore_rows(without_grid_library(report.read_text(encoding="utf-8")))
    manifest_file = run_manifest_path(report)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8")) if manifest_file.exists() else None
    findings: list[Finding] = []
    people: Optional[dict[tuple[str, str], Optional[dict]]] = None
    recorded = manifest    # both kinds record the list of results to confirm
    comparison = (manifest is not None and manifest.get("kind") == "comparison") or re.search(r'<table[^>]*class="[^"]*\bcompare-table\b', html) is not None
    if manifest is not None and manifest.get("kind") == "comparison":
        # A comparison's manifest is its own kind (people, module names, no coverage). Since `rows_recorded` it
        # holds each person's row at each position, and each person's cells are checked against their own; one
        # written before that names no rows, and every check against a run's records is said not assessed.
        if manifest.get("rows_recorded"):
            people = _recorded_people(manifest)
        else:
            findings.append(Finding("manifest", "not_assessed", str(report.name),
                                    "a comparison's manifest records no rows; checks against a run's rows not run"))
        manifest = None
    elif manifest is None:
        findings.append(Finding("manifest", "not_assessed", str(report.name), "no run manifest beside the report"))
    rows = (manifest or {}).get("rows") or []
    # A variant several modules list has a row in each, with each module's own effect and evidence: a page row is
    # matched within its module (the section it stands in), and within a module by its Finding where one rsID stands
    # in several trait tables. Keyed by (rsID, genotype) alone, 50 rows of a report of every module were held to
    # another module's record (rs429358, rs7412, rs10455872, rs738408; 2026-12-24).
    by_key: dict[tuple[str, str], list[dict]] = {}
    by_module: dict[tuple[str, str, str], list[dict]] = {}
    for r in rows:
        by_key.setdefault((r.get("rsid") or "", r.get("genotype") or ""), []).append(r)
        by_module.setdefault((r.get("module") or "", r.get("rsid") or "", r.get("genotype") or ""), []).append(r)
    root = parse_html(html)
    tables = [t for t in root.find_all("table", "variants")]
    for table in tables:
        for tr in table.find_all("tr", "variant-summary"):
            cells = [c for c in tr.elements() if c.tag == "td"]
            rsid, genotype = _row_key(cells)
            where = f"{rsid} {genotype}"
            record = _record_for(tr, cells, rsid, genotype, by_module, by_key)
            detail = tr.parent.elements()[tr.parent.elements().index(tr) + 1] if tr.parent else None
            detail = detail if detail is not None and "variant-detail" in detail.classes() else None
            evidence = [c for c in cells if "evidence-cell" in c.classes()]
            if evidence:
                # A comparison shows a position's studies once, under everyone's results, like a single report's row.
                findings.extend(_check_evidence(where, evidence[0], _studies(detail) if detail is not None else [], record))
                findings.extend(_check_ancestry(where, evidence[0], record))
            if people is not None:
                findings.extend(_check_comparison_row(where, tr, people))
                continue
            findings.extend(_check_bar(where, tr, record))
            findings.extend(_check_weak_reading(where, tr, record))
            findings.extend(_check_per_copy_agreement(where, record))
            findings.extend(_check_study_estimate(where, tr, record))
    if people is not None:
        shown = {(c.attrs["data-row"], c.attrs["data-person"]) for c in root.find_all()
                 if "data-row" in c.attrs and "data-person" in c.attrs}
        absent = sorted(set(people) - shown)
        findings.append(Finding("cohort", "failed" if absent else "passed", str(report.name),
                                f"{len(absent)} recorded cell(s) are not on the page, first {absent[0]}" if absent
                                else f"every recorded cell is on the page ({len(people)})"))
    if manifest is not None and tables:
        findings.extend(_check_columns(rows, tables))
    findings.extend(_check_shown_markup(root))
    if comparison:
        findings.extend(_check_comparison_your(root))
    findings.extend(_check_ancestry_summaries(root))
    findings.extend(_check_empty_displays(root, manifest))
    findings.extend(_check_confirm_first(root, recorded))
    findings.extend(_check_model_comparison(root, recorded) if comparison else _check_predictions(root, manifest))
    if layout:
        findings.extend(_check_layout(html))
    return findings


def exit_code(findings: list[Finding]) -> int:
    """0 when everything passed, 1 on any failure, 4 when nothing failed but something was not assessed."""
    if any(f.outcome == "failed" for f in findings):
        return 1
    if any(f.outcome == "not_assessed" for f in findings):
        return 4
    return 0
