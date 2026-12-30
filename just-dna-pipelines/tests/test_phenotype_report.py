"""The report's phenotype sections, rendered end to end.

A phenotype module is run through the real engine on a small synthetic callset, and the real report
generator renders the result. The assertions are about what a reader sees: the status, the diplotype
and its conclusion, the per-site evidence (phase, indel spelling, inference), and the coverage line.
The layout follows docs/REPORT_VOICE.md: a plain headline and conclusion, and the evidence under
"More details".
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import polars as pl
import pytest

from phenotype_fixtures import compile_fixture, probe_local

from just_dna_pipelines.annotation import hf_logic, hf_modules, report_logic
from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig
from just_dna_pipelines.annotation.report_logic import generate_longevity_report


def _callset(path: Path, records: list[tuple[str, int, str, str, str, int | None]]) -> Path:
    rows = []
    for chrom, start, ref, alt, gt, ps in records:
        pool = [ref] + alt.split(",")
        rows.append({"chrom": chrom, "start": start, "rsid": None, "ref": ref, "alt": alt, "filter": "PASS",
                     "GT": gt, "PS": ps,
                     "genotype": sorted(pool[int(i)] for i in re.split(r"[/|]", gt))})
    pl.DataFrame(rows, schema_overrides={"start": pl.UInt32, "PS": pl.Int32,
                                         "genotype": pl.List(pl.String)}).write_parquet(path)
    return path


def _run(tmp_path: Path, monkeypatch, modules: list[str], records) -> str:
    infos = {m: probe_local(compile_fixture(m, tmp_path / "compiled" / m), m) for m in modules}
    for name, info in infos.items():
        monkeypatch.setitem(hf_logic.MODULE_INFOS, name, info)
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [*hf_modules.DISCOVERED_MODULES, *modules])
    monkeypatch.setattr(report_logic, "discover_hf_modules", lambda: {**hf_logic.MODULE_INFOS, **infos})
    normalized = _callset(tmp_path / "sample.parquet", records)
    out_dir = tmp_path / "modules"
    config = HfModuleAnnotationConfig(vcf_path=str(normalized), user_name="t", modules=modules,
                                      output_dir=str(out_dir))
    hf_logic.annotate_vcf_with_all_modules(logging.getLogger("t"), normalized, config, "t", "sample", normalized)
    report = generate_longevity_report(out_dir, tmp_path / "report.html", module_names=modules)
    return report.read_text()


def _members(html: str, module: str) -> str:
    """A module's positions table: what the file showed at each position and how it was read."""
    start = html.index(f'id="{module}MembersTBody"')
    return html[start:html.index("</tbody>", start)]


def _card(html: str, gene: str) -> str:
    """One result block, from its opening tag (which carries the status class) to its end."""
    start = html.rindex("<article", 0, html.index(f'id="phenotype-{gene}"'))
    return html[start:html.index("</article>", start)]


class TestPhenotypeSection:
    def test_a_phased_trans_hfe_call_renders_its_diplotype_and_phase(self, tmp_path, monkeypatch) -> None:
        html = _run(tmp_path, monkeypatch, ["hfe_compound_het"], [
            ("6", 26092913, "G", "A", "0|1", 26090951),
            ("6", 26090951, "C", "G", "1|0", 26090951),
        ])
        # A single-module report: the module is its own section and the page header names it.
        assert 'id="module-hfe_compound_het"' in html
        card = _card(html, "HFE")
        assert "trait-called" in card
        assert "One C282Y and one H63D change, on different copies" in card
        assert "<code>C282Y / H63D</code>" in card
        # The authored conclusion reaches the reader, not just the phenotype label.
        assert "the other carries H63D, which changes the protein only slightly" in card
        # Per-position evidence lives in the module's positions table, one row per defining site.
        assert _members(html, "hfe_compound_het").count("phase set 26090951") == 2
        assert "C282Y, C282Y-H63D, H63D, wt." in card and "Gene versions this module knows for" in card
        # The served report's "Local model" button attaches to this container and sends the
        # question the container carries once, URL-encoded, in `data-q` (just_dna_lite.local_llm); each
        # link's href is only its assistant's base URL, completed by JS on use (RM14 item 10).
        links = card[card.index('<span class="ai-explain-links"'):]
        assert re.match(r'<span class="ai-explain-links" data-q="[^"]*HFE[^"]*">', links)
        assert re.search(r'<a class="ai-explain-link [a-z]+" href="[^"]+\?q="', links)

    def test_an_unphased_double_het_is_ambiguous_and_says_phase_would_decide(self, tmp_path, monkeypatch) -> None:
        html = _run(tmp_path, monkeypatch, ["hfe_compound_het"], [
            ("6", 26092913, "G", "A", "0/1", None),
            ("6", 26090951, "C", "G", "0/1", None),
        ])
        card = _card(html, "HFE")
        assert "trait-ambiguous" in card
        assert "exactly what would decide" in card
        assert "<code>C282Y / H63D</code>" in card and "<code>C282Y-H63D / wt</code>" in card
        assert "phase set" not in _members(html, "hfe_compound_het")

    def test_an_indel_window_match_and_an_activity_score_are_labelled(self, tmp_path, monkeypatch) -> None:
        html = _run(tmp_path, monkeypatch, ["abo_phenotype", "fut2_secretor"], [
            ("9", 133255928, "C", "G", "0/1", None),
            ("9", 133255935, "G", "T", "0/1", None),
            ("9", 133257520, "G", "GC", "0/1", None),  # Ensembl's spelling of the 261 insertion
            ("19", 48703417, "G", "A", "1/1", None),   # se428 homozygous
            ("19", 48703374, "A", "T", "0/0", None),
        ])
        abo = _card(html, "ABO")
        assert "<h4>Blood group B (III)</h4>" in abo
        assert "at a nearby position" in _members(html, "abo_phenotype")
        fut2 = _card(html, "FUT2")
        assert "<h4>Non-secretor</h4>" in fut2
        assert "activity score 0.0" in fut2

    def test_a_gene_pair_s_section_is_introduced_once_from_the_module_s_own_words(self, tmp_path, monkeypatch) -> None:
        """The module seat's statin review: "Fluvastatin: how quickly your body clears it", its introduction and its
        "not applicable" heritability reached no reader. The section is the pair table's own `category`; one of a gene
        not shown, or one the README says nothing of, adds nothing."""
        module_dir = tmp_path / "authored"
        module_dir.mkdir()
        pl.DataFrame({"gene": ["HFE", "HFE", "HFE", "ABO"],
                      "category": ["Iron: how much you take up", None, "Unexplained", "Blood group"]}
                     ).write_parquet(module_dir / "diplotypes.parquet")
        (module_dir / "README.md").write_text(
            "# M\n\n## What each section is\n\n- **Iron: how much you take up:** the gene HFE sets\n  how much iron is taken up.\n"
            "- **Blood group:** the gene ABO.\n\n## How heritable is it\n\n"
            "| Report section | Genes overall (twin or family studies) | Common DNA spots | What it means |\n|---|---|---|---|\n"
            "| Iron: how much you take up | not applicable | not applicable | This section reads a pair |\n")
        sections = report_logic.gene_pair_sections(module_dir, ["HFE"])
        assert [(s["title"], s["genes"], s["description"]) for s in sections] == [
            ("Iron: how much you take up", ["HFE"], ["The gene HFE sets how much iron is taken up."])]
        assert report_logic.gene_pair_sections(None, ["HFE"]) == []
        monkeypatch.setattr(report_logic, "local_module_dir", lambda info: module_dir)
        html = _run(tmp_path, monkeypatch, ["hfe_compound_het"], [("6", 26092913, "G", "A", "0/1", None),
                                                                  ("6", 26090951, "C", "G", "0/0", None)])
        assert html.count("The gene HFE sets how much iron is taken up.") == 1
        assert html.index("The gene HFE sets") < html.index('id="phenotype-HFE"')
        # The question does not apply, so it is said once in words and no empty bar is drawn.
        assert "<strong>Heritability does not apply to this section.</strong> This section reads a pair." in html
        assert 'class="her-row' not in html
        assert "Unexplained" not in html and "the gene ABO" not in html

    def test_no_phenotype_module_means_no_section(self, tmp_path) -> None:
        template = (Path(report_logic.__file__).parent / "templates" / "longevity_report.html.j2").read_text()
        assert "{% if phenotype_modules %}" in template
        assert report_logic.build_phenotype_report_data(None, tmp_path) == []


class TestDeletionReadingOnTheCard:
    """RHD's deletion allele, read from coverage on a (forced) whole-genome callset."""

    SPAN = (25284732, 25352894)

    def _run_rhd(self, tmp_path, monkeypatch, positions: list[int]) -> str:
        from just_prs.prs import GenotypeInputMode

        from just_dna_pipelines.annotation.restoration import CallsetScope, RestorationContext

        def forced(vcf_lf, max_flank_bp, *_filtered_out):
            called = vcf_lf.select("chrom", "start").unique().sort(["chrom", "start"]).collect()
            mask = pl.DataFrame({"chrom": ["22"], "region_start": [0], "region_end": [1]},
                                schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})
            return RestorationContext(called_sites=called, mode=GenotypeInputMode.VARIANT_ONLY,
                                      scope=CallsetScope.WGS, scope_reason="forced", max_flank_bp=max_flank_bp,
                                      hard_regions=mask, hard_regions_reason="test mask")

        monkeypatch.setattr(hf_logic, "build_restoration_context", forced)
        records = [("1", p, "A", "G", "0/1", None) for p in positions]
        return _run(tmp_path, monkeypatch, ["rhd_deletion"], records)

    def test_calls_across_the_span_call_rhd_positive_and_say_why(self, tmp_path, monkeypatch) -> None:
        positions = list(range(self.SPAN[0] - 20_000, self.SPAN[1] + 20_000, 4_000))
        card = _card(self._run_rhd(tmp_path, monkeypatch, positions), "RHD")
        assert "RhD positive" in card
        assert "Missing stretches of DNA, read from coverage" in card
        assert "At least one copy is there." in card

    def test_an_empty_flanked_span_calls_rhd_negative_as_inferred(self, tmp_path, monkeypatch) -> None:
        positions = [p for p in range(self.SPAN[0] - 20_000, self.SPAN[1] + 20_000, 4_000)
                     if not (self.SPAN[0] <= p <= self.SPAN[1])]
        card = _card(self._run_rhd(tmp_path, monkeypatch, positions), "RHD")
        assert "RhD negative" in card
        assert "inferred" in card
        assert "Read as missing on both copies." in card


_TPMT = {"*1": "normal_function", "*3A": "no_function", "*3B": "no_function", "*3C": "no_function", "*8": "uncertain_function",
         "*9": "decreased_function"}


@pytest.mark.parametrize(("pairs", "expected"), [
    ([("*1", "*3A"), ("*3B", "*3C")], "Every pair of versions that fits has at least one copy of TPMT that does not work."),
    ([("*3A", "*3A"), ("*3B", "*3C")], "Every pair of versions that fits has two copies of TPMT that do not work."),
    ([("*1", "*3A"), ("*1", "*9")], "Every pair of versions that fits has at least one copy of TPMT that works less than usual or not at all."),
    ([("*1", "*1"), ("*1", "*3C")], ""),        # one fitting pair is the usual one: nothing in common to warn of
    ([("*1", "*3A"), ("*1", "*8")], ""),        # an uncertain version is not a lowered one
    ([("*1", "*3A"), ("*1", "*77")], ""),       # the module says nothing of *77
], ids=["one-copy", "two-copies", "lowered", "usual-pair-fits", "uncertain", "unstated"])
def test_an_undecided_gene_says_what_every_fitting_pair_has_in_common(pairs, expected) -> None:
    gene = {"gene": "TPMT", "status": "ambiguous", "candidates": [{"haplotype_a": a, "haplotype_b": b} for a, b in pairs]}
    assert report_logic.shared_by_every_pair(gene, _TPMT) == expected
    # Not said of a decided gene, nor while a version is unplaced or not assessable: more pairs may fit then.
    assert report_logic.shared_by_every_pair({**gene, "status": "called"}, _TPMT) == ""
    assert report_logic.shared_by_every_pair({**gene, "unpaired_haplotypes": ["*41"]}, _TPMT) == ""
    assert report_logic.shared_by_every_pair({**gene, "alleles_not_assessable": ["*5"]}, _TPMT) == ""


def _version(name: str, *defined: tuple[int, str]) -> dict:
    return {"name": name, "defined_by": [{"chrom": "6", "start": start, "allele": allele} for start, allele in defined]}


def test_only_positions_that_tell_versions_apart_count_as_assumed() -> None:
    """TPMT's usual version is spelled out at 44 places and three tell its versions apart: the page said "34 of 44
    positions assumed" where one of three was (the module seat, 2026-12-28)."""
    sites = [{"chrom": "6", "start": 10, "ref": "T", "evidence": "called"}, {"chrom": "6", "start": 20, "ref": "C", "evidence": "restored_hom_ref"},
             {"chrom": "6", "start": 30, "ref": "A", "evidence": "restored_hom_ref"}, {"chrom": "6", "start": 40, "ref": "G", "evidence": "no_call"}]
    gene = {"gene": "TPMT", "sites": sites}
    alleles = [_version("*1", (10, "T"), (20, "C"), (30, "A"), (40, "G")), _version("*3C", (10, "C")), _version("*3B", (20, "T"))]
    gene["telling_sites"] = report_logic.telling_sites(gene, alleles)
    assert [s["start"] for s in gene["telling_sites"]] == [10, 20]
    assert report_logic.positions_assumed(gene) == {"assumed": 1, "unread": 0, "positions": 2}
    # Rules that name no difference hide nothing: every position counts, as before.
    assert report_logic.telling_sites(gene, []) == sites and report_logic.telling_sites(gene, alleles[:1]) == sites


def test_each_paragraph_of_a_possible_result_names_its_medicine_and_equal_ones_are_said_once() -> None:
    drugs = ("azathioprine", "mercaptopurine", "thioguanine")
    advice = {"azathioprine": "It is strong.", "mercaptopurine": "It is moderate.", "thioguanine": "It is moderate."}
    candidates = [{"haplotype_a": a, "haplotype_b": b, "phenotype": label, "conclusion": f"{d.capitalize()} is a medicine. {label} here. {advice[d]}"}
                  for a, b, label in (("*1", "*3A", "Reduced"), ("*3B", "*3C", "None")) for d in drugs]
    gene = {"gene": "TPMT", "candidates": candidates, "readings": report_logic.phenotype_readings(candidates, "TPMT"),
            "rules": {"medicine_texts": {c["conclusion"]: [d] for c, d in zip(candidates, drugs * 2)}}}
    # The naming sentence and the advice are shared by both possibilities, so only "Reduced here." is left of each text.
    report_logic.factor_shared_sentences(gene["readings"])
    report_logic.name_medicines(gene)
    assert [r["distinct"] for r in gene["readings"]] == [["Reduced here."], ["None here."]]
    # Texts that differ stay apart, each under its own medicines.
    own = [{**c, "conclusion": f"{c['conclusion']} {c['phenotype']} {advice[d]}"} for c, d in zip(candidates, drugs * 2)]
    gene.update(candidates=own, readings=report_logic.phenotype_readings(own, "TPMT"),
                rules={"medicine_texts": {c["conclusion"]: [d] for c, d in zip(own, drugs * 2)}})
    report_logic.factor_shared_sentences(gene["readings"])
    report_logic.name_medicines(gene)
    assert gene["readings"][0]["distinct"] == ["Reduced here. Reduced It is strong.", "Reduced here. Reduced It is moderate."]
    assert gene["readings"][0]["about"] == ["azathioprine", "mercaptopurine and thioguanine"]


def test_statins_sharing_one_guideline_text_are_not_all_named_over_each_one_s_paragraph() -> None:
    """Statin response gives five statins one guideline text and each a reader's text of its own: every paragraph was
    headed "Atorvastatin, lovastatin, pitavastatin, pravastatin and simvastatin" (seen on a comparison, 2026-12-30)."""
    drugs, usual = ("atorvastatin", "simvastatin"), "Prescribe the desired starting dose."
    rows = [{"gene": "SLCO1B1", "haplotype_a": "*1", "haplotype_b": b, "phenotype": label, "drug": d, "conclusion": usual,
             "conclusion_lay": lay.format(d)} for b, label, lay in (("*14", "Normal", "For {}: levels are as usual."),
                                                                    ("*4", "Unknown", "For {}: no advice is given.")) for d in drugs]
    gene = {"gene": "SLCO1B1", "candidates": rows, "readings": report_logic.phenotype_readings(rows, "SLCO1B1"),
            "rules": {"medicine_texts": report_logic.medicine_texts(rows)}}
    report_logic.factor_shared_sentences(gene["readings"])
    report_logic.name_medicines(gene)
    assert [r["distinct"] for r in gene["readings"]] == [["For atorvastatin: levels are as usual. The same holds for simvastatin."],
                                                         ["For atorvastatin: no advice is given. The same holds for simvastatin."]]
    assert [r["about"] for r in gene["readings"]] == [[""], [""]]
    # Texts that say different things of two medicines stay apart, each without a heading, since each names its own.
    apart = [{**r, "conclusion_lay": f"For {r['drug']}: {r['phenotype']}, {'low' if r['drug'] == 'atorvastatin' else 'high'}."} for r in rows]
    gene.update(candidates=apart, readings=report_logic.phenotype_readings(apart, "SLCO1B1"), rules={"medicine_texts": report_logic.medicine_texts(apart)})
    report_logic.factor_shared_sentences(gene["readings"])
    report_logic.name_medicines(gene)
    assert gene["readings"][0]["distinct"] == ["For atorvastatin: Normal, low.", "For simvastatin: Normal, high."]
    assert gene["readings"][0]["about"] == ["", ""]
    # A text that does not name its own medicine is still headed with it, and with it alone.
    bare = [{**r, "conclusion_lay": f"{r['phenotype']}: {'low' if r['drug'] == 'atorvastatin' else 'high'}."} for r in rows]
    gene.update(candidates=bare, readings=report_logic.phenotype_readings(bare, "SLCO1B1"), rules={"medicine_texts": report_logic.medicine_texts(bare)})
    report_logic.factor_shared_sentences(gene["readings"])
    report_logic.name_medicines(gene)
    assert gene["readings"][0]["about"] == ["atorvastatin", "simvastatin"]


def test_a_version_the_module_never_places_is_said_beside_its_pairs(tmp_path, monkeypatch) -> None:
    """statin_response lists 75 pairs with *48 or *49, which it gives no position for (its review, 2026-12-25)."""
    records = [("6", 26092913, "G", "A", "0|1", 26090951), ("6", 26090951, "C", "G", "1|0", 26090951)]
    assert "never reported" not in _run(tmp_path / "plain", monkeypatch, ["hfe_compound_het"], records)
    whole = report_logic.phenotype_rules

    def with_unplaced(name, info):
        return {g: {**r, "pairs": [*r["pairs"], {"pair": "wt/unplaced9", "phenotype": "Decreased"}]}
                for g, r in whole(name, info).items()}

    monkeypatch.setattr(report_logic, "phenotype_rules", with_unplaced)
    html = _run(tmp_path / "more", monkeypatch, ["hfe_compound_het"], records)
    assert re.search(r"The module gives no position for [^.]*unplaced9, so no file can show", html)


def test_each_of_several_detailed_texts_names_the_gene_versions_it_is_about() -> None:
    """Two prescriber texts in one fold, neither saying whose (statin 0.3.3's review, 2026-12-25)."""
    def row(a, b, text):
        return {"haplotype_a": a, "haplotype_b": b, "conclusion": text, "conclusion_lay": "In plain words."}
    two = [row("*1", "*20", "Prescribe as usual."), row("*1", "*37", "Prescribe as usual."), row("*19", "*20", "No advice.")]
    assert report_logic.detailed_pairs(two) == {"Prescribe as usual.": "*1 / *20 or *1 / *37", "No advice.": "*19 / *20"}
    assert report_logic.detailed_pairs(two[:2]) == {}          # one text needs no name


def test_what_assumed_and_no_data_mean_is_said_once_above_the_positions_table() -> None:
    """Thirty rows of the statins' table repeated three sentences that differed by a distance alone (2026-12-30)."""
    page = report_logic.report_environment().get_template("phenotype_section.html.j2").make_module(
        {"multi_section": False, "phenotype_modules": []})
    sites = [{"evidence": "restored_hom_ref", "restored_flank_bp": bp} for bp in (53, 216)]
    unread = {"evidence": "no_call", "unread_reason": "hard_region", "dropped": None}
    words = " ".join(str(page.reading_words([*sites, unread])).split())
    assert words.count("It can also mean the position was not covered.") == 1 and "nothing is assumed" in words
    assert [" ".join(str(page.site_reading(s)).split()) for s in [*sites, unread]] == [
        "A variant 53 bp away was read.", "A variant 216 bp away was read.",
        "Not listed: this stretch of DNA is hard for any test to read."]
    assert "No data" not in str(page.reading_words(sites)) and not str(page.reading_words([{"evidence": "called"}])).strip()


def test_a_called_result_says_once_what_its_medicines_and_their_uses_share() -> None:
    """CYP2C19's nine paragraphs repeated the test's limit nine times, one text for three acid blockers and
    clopidogrel's opening for each of its uses (seen on a comparison, 2026-12-30)."""
    limit, yours = "This test reads a few places only.", "Any change is your prescriber's to make."
    acid = "{} is a stomach-acid blocker. It is cleared faster. " + f"{limit} {yours}"
    clot = "Clopidogrel arrives switched off. You switch it on faster. "
    texts = {"Citalopram is an antidepressant. It is cleared faster. " + f"{limit} {yours}": "citalopram",
             clot + f"For a heart attack the advice is 75 mg. {yours} {limit}": "clopidogrel",
             clot + f"After a stroke the guideline gives no advice. {yours} {limit}": "clopidogrel",
             acid.format("Lansoprazole"): "lansoprazole", acid.format("Omeprazole"): "omeprazole",
             acid.format("Pantoprazole"): "pantoprazole"}
    rows = [{"haplotype_a": "*1", "haplotype_b": "*17", "phenotype": "Rapid", "conclusion": "x", "conclusion_lay": t} for t in texts]
    parts = report_logic.conclusion_parts(rows, "CYP2C19", {t: [d] for t, d in texts.items()})
    assert parts["own"] == ["Citalopram is an antidepressant. It is cleared faster.",
                            "Clopidogrel arrives switched off. You switch it on faster.",
                            "Lansoprazole is a stomach-acid blocker. It is cleared faster. The same holds for omeprazole and pantoprazole."]
    assert parts["own_points"] == [[], ["For a heart attack the advice is 75 mg.", "After a stroke the guideline gives no advice."], []]
    assert parts["own_for"] == ["", "", ""] and parts["lead"] == [] and parts["tail"] == [f"{limit} {yours}"]
    prompt = report_logic._build_phenotype_ai_prompt("Medicines", {"gene": "CYP2C19", "status": "called", "phenotype": "Rapid", "sites": [],
                                                                  "candidates": rows, "readings": [], "drug_rows": [], "conclusion_parts": parts})
    assert "For a heart attack the advice is 75 mg. After a stroke" in prompt
    # A sentence that leans on the one before it is never moved away from it.
    leaning = [f"{d} is cleared faster. It needs a higher dose. {d} has its own page." for d in ("Aspirin", "Warfarin")]
    assert report_logic._shared_closing(leaning) == (leaning, [])
