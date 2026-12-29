"""What kind of variant a report row is, from Ensembl's prediction (RM19; Anton, 2026-12-14)."""

import re
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.annotation import report_logic, variant_biology
from just_dna_pipelines.annotation.report_logic import _build_variant, ensembl_gene_url, ensembl_variant_url, report_environment
from just_dna_pipelines.annotation.variant_biology import apply_variant_biology, consequences_at, region_of


def _snapshot(root: Path, monkeypatch) -> Path:
    """A two-variant Ensembl snapshot on chromosome 1, laid out as the enricher lays it out."""
    (root / "data").mkdir(parents=True)
    for group in ("consequence", "predictors"):
        (root / "groups" / group).mkdir(parents=True)
    pl.DataFrame({"chrom": ["1", "1", "1"], "start": [100, 200, 200], "ref": ["C", "G", "G"], "alt": ["T", "A", "C"],
                  "id": ["rs1", "rs2", "rs2"], "row_idx": [0, 1, 2]},
                 schema_overrides={"start": pl.UInt32, "row_idx": pl.UInt32}).write_parquet(
        root / "data" / "homo_sapiens-chr1.parquet")
    pl.DataFrame({"chrom": ["1", "1", "1", "1"], "row_idx": [0, 0, 1, 2],
                  "consequence": ["intron_variant&NMD_transcript_variant", "missense_variant", "intron_variant",
                                  "upstream_gene_variant"],
                  "impact": ["MODIFIER", "MODERATE", "MODIFIER", "MODIFIER"], "gene_symbol": ["GENE1"] * 4,
                  "hgvsp": [None, "ENSP1.1:p.Arg46Trp", None, None], "amino_acids": [None, "R/W", None, None],
                  "protein_position": [None, "46", None, None], "sift": [None, "deleterious(0.01)", None, None],
                  "polyphen": [None, "probably_damaging(0.99)", None, None]},
                 schema_overrides={"row_idx": pl.UInt32}).write_parquet(
        root / "groups" / "consequence" / "homo_sapiens-chr1.parquet")
    pl.DataFrame({"chrom": ["1"], "row_idx": [0], "alphamissense_score": [0.91], "alphamissense_class": ["likely_pathogenic"],
                  "revel": [0.8]}, schema_overrides={"row_idx": pl.UInt32, "alphamissense_score": pl.Float32,
                                                      "revel": pl.Float32}).write_parquet(
        root / "groups" / "predictors" / "homo_sapiens-chr1.parquet")
    monkeypatch.setattr(variant_biology, "ensembl_group_dirs",
                        lambda cache, groups: ({g: cache / "groups" / g for g in groups}, {}))
    return root


def test_the_most_severe_consequence_wins_and_the_allele_is_matched_exactly(tmp_path: Path, monkeypatch) -> None:
    cache = _snapshot(tmp_path, monkeypatch)
    found = consequences_at([("chr1", 100, "C", "T"), ("1", 200, "G", "A"), ("1", 200, "G", "C"), ("1", 300, "A", "G")], cache)
    assert set(found) == {("1", 100, "C", "T"), ("1", 200, "G", "A"), ("1", 200, "G", "C")}
    missense = found[("1", 100, "C", "T")]
    assert (missense["label"], missense["protein_changing"], missense["hgvsp"]) == ("missense", True, "ENSP1.1:p.Arg46Trp")
    assert missense["alphamissense"] == "likely_pathogenic" and missense["source"] == "prediction (Ensembl)"
    # One site, two alleles, two consequences: never merged.
    assert found[("1", 200, "G", "A")]["label"] == "intron" and found[("1", 200, "G", "C")]["label"] == "near gene"


def test_a_place_already_asked_is_not_read_again_and_a_new_one_still_is(tmp_path: Path, monkeypatch) -> None:
    cache = _snapshot(tmp_path, monkeypatch)
    loci = [("1", 100, "C", "T"), ("1", 200, "G", "A"), ("1", 300, "A", "G")]
    first = consequences_at(loci, cache)
    first[("1", 100, "C", "T")]["label"] = "changed by a caller"
    scanned: list[str] = []
    scan = pl.scan_parquet
    monkeypatch.setattr(variant_biology.pl, "scan_parquet", lambda path, **kw: scanned.append(str(path)) or scan(path, **kw))
    again = consequences_at(loci, cache)
    assert scanned == [] and set(again) == {("1", 100, "C", "T"), ("1", 200, "G", "A")}
    assert again[("1", 100, "C", "T")]["label"] == "missense"
    more = consequences_at([*loci, ("1", 200, "G", "C")], cache)
    assert scanned and set(more) == {*again, ("1", 200, "G", "C")} and more[("1", 200, "G", "C")]["label"] == "near gene"


def test_a_deletion_gets_its_own_prediction_not_another_that_leaves_the_same_letter(tmp_path: Path, monkeypatch) -> None:
    """TGTATG>T and TG>T both start at 500 and leave T (as at 21:33553078); each loses its own amino acids."""
    cache = _snapshot(tmp_path, monkeypatch)
    pl.DataFrame({"chrom": ["1", "1"], "start": [500, 500], "ref": ["TGTATG", "TG"], "alt": ["T", "T"], "id": ["rs8", "rs9"],
                  "row_idx": [7, 8]}, schema_overrides={"start": pl.UInt32, "row_idx": pl.UInt32}).write_parquet(
        cache / "data" / "homo_sapiens-chr1.parquet")
    pl.DataFrame({"chrom": ["1", "1"], "row_idx": [8, 7], "consequence": ["frameshift_variant"] * 2,
                  "amino_acids": ["C/X", "CM/X"]}, schema_overrides={"row_idx": pl.UInt32}).write_parquet(
        cache / "groups" / "consequence" / "homo_sapiens-chr1.parquet")
    found = consequences_at([("1", 500, "TGTATG", "T"), ("1", 500, "TG", "T"), ("1", 500, "TGT", "T"), ("1", 500, "", "T")], cache)
    assert {locus[2]: answer["amino_acids"] for locus, answer in found.items()} == {"TGTATG": "CM/X", "TG": "C/X", "": "CM/X"}


def test_a_change_the_snapshot_spells_with_its_whole_repeat_gets_its_prediction(tmp_path: Path, monkeypatch) -> None:
    """Ensembl writes ATTT>ATT where a module writes AT>A: one deletion, and the row had no badge."""
    cache = _snapshot(tmp_path, monkeypatch)
    pl.DataFrame({"chrom": ["1", "1"], "start": [500, 500], "ref": ["ATTT", "ATTT"], "alt": ["ATT", "AT"], "id": ["rs8", "rs8"],
                  "row_idx": [0, 1]}, schema_overrides={"start": pl.UInt32, "row_idx": pl.UInt32}).write_parquet(
        cache / "data" / "homo_sapiens-chr1.parquet")
    found = consequences_at([("1", 500, "AT", "A"), ("1", 500, "ATT", "A"), ("1", 500, "ATTT", "A")], cache)
    assert {locus[2]: answer["label"] for locus, answer in found.items()} == {"AT": "missense", "ATT": "intron"}


def test_no_snapshot_means_no_label_never_an_error(tmp_path: Path) -> None:
    assert consequences_at([("1", 100, "C", "T")], tmp_path / "absent") == {}


def test_a_row_shows_its_label_collapsed_and_the_prediction_in_its_details(tmp_path: Path, monkeypatch) -> None:
    cache = _snapshot(tmp_path, monkeypatch)
    rows = [_build_variant({"rsid": "rs1", "gene": "GENE1", "genotype": ["C", "T"], "module": "m", "weight": 0.0,
                            "state": "significant", "chrom": "1", "start": 100, "ref": "C", "alts": ["T"]}, {}),
            _build_variant({"rsid": "rs2", "gene": "GENE1", "genotype": ["G", "G"], "module": "m", "weight": 0.0,
                            "state": "significant", "chrom": "1", "start": 200, "ref": "G", "alts": ["A", "C"]}, {})]
    assert apply_variant_biology(rows, cache) == 1  # rs2 has two ALTs and no effect allele: no guess
    assert rows[1]["biology"] is None
    module = {"module_name": "m", "display_name": "M", "variants": rows,
              "summary": {"total_variants": 2, "directional": False, "weighted": False, "total_positive": 0,
                          "total_negative": 0, "total_weight": 0.0, "total_restored": 0}}
    html = report_environment().get_template("longevity_report.html.j2").render(
        report_title="T", user_name="u", sample_name="s", preview_row_limit=50, other_modules=[module])
    first_row = html.split('class="variant-summary')[1].split("</tr>")[0]
    # Coloured by where it lies (Anton, 2026-12-21): a missense change is in the coding region.
    assert '<span class="consequence-badge region-coding protein"' in first_row and ">missense" in first_row
    # The rsID keeps its dbSNP link and gains Ensembl's variant page.
    assert 'href="https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs1"' in first_row
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "What the variant is (prediction, Ensembl)" in text and "Protein change p.Arg46Trp" in text
    assert "SIFT: deleterious(0.01)" in text and "separate from the studies" in text


_REAL = variant_biology.default_ensembl_cache_dir(load_dotenv_file=False)  # .env loaded by variant_biology


@pytest.mark.skipif(not (_REAL / "groups" / "consequence").is_dir(), reason="no local Ensembl snapshot")
def test_known_variants_read_as_longevity_loci_surveyed_them() -> None:
    """Two missense variants from longevity-loci's survey (PCSK9 rs11591147, IL6R rs2228145) and a
    9p21 intron one, read from the real snapshot."""
    found = consequences_at([("1", 55039974, "G", "T"), ("1", 154454494, "A", "C"), ("9", 22098575, "A", "G")])
    assert found[("1", 55039974, "G", "T")]["label"] == "missense" and found[("1", 55039974, "G", "T")]["gene"] == "PCSK9"
    assert found[("1", 154454494, "A", "C")]["label"] == "missense" and found[("1", 154454494, "A", "C")]["gene"] == "IL6R"
    assert found[("9", 22098575, "A", "G")]["label"] == "intron"



@pytest.mark.parametrize(("term", "region"), [
    ("missense_variant", "coding"), ("splice_donor_variant", "splice"), ("3_prime_UTR_variant", "utr"),
    ("intron_variant", "intron"), ("upstream_gene_variant", "near"), ("intergenic_variant", "between"),
    ("non_coding_transcript_exon_variant", "noncoding"),
])
def test_each_consequence_lies_in_one_region(term, region) -> None:
    assert region_of(term) == region


def test_ensembl_links_are_built_only_from_well_formed_ids() -> None:
    """Checked 2026-12-21: these two forms resolve to pages naming the id; a gene symbol 404s, so it builds nothing."""
    assert ensembl_gene_url("ENSG00000130203") == "https://www.ensembl.org/Homo_sapiens/Gene/Summary?g=ENSG00000130203"
    assert ensembl_gene_url("APOE") is None and ensembl_gene_url(None) is None
    assert ensembl_variant_url("rs7412") == "https://www.ensembl.org/Homo_sapiens/Variation/Explore?v=rs7412"
    assert ensembl_variant_url("1:100:A") is None


def test_every_badge_word_is_in_the_glossary() -> None:
    """Livia, 2026-12-24: a short glossary of the badge words. A label added to `LABELS` without an entry fails here."""
    assert set(variant_biology.LABELS.values()) <= set(variant_biology.BADGE_GLOSSARY)
    assert all(text.endswith((".", '"')) and len(text) > 30 for text in variant_biology.BADGE_GLOSSARY.values())


def _frequencies(root: Path, monkeypatch, rows: list[tuple]) -> Path:
    """A snapshot with a `frequency` group: rows of (chrom, start, ref, alt, share in gnomAD's genomes)."""
    (root / "data").mkdir(parents=True)
    (root / "groups" / "frequency").mkdir(parents=True)
    for chrom in {r[0] for r in rows}:
        here = [(i, *r) for i, r in enumerate(rows) if r[0] == chrom]
        pl.DataFrame({"chrom": [chrom] * len(here), "start": [r[2] for r in here], "ref": [r[3] for r in here],
                      "alt": [r[4] for r in here], "id": ["rs"] * len(here), "row_idx": [r[0] for r in here]},
                     schema_overrides={"start": pl.UInt32, "row_idx": pl.UInt32}).write_parquet(
            root / "data" / f"homo_sapiens-chr{chrom}.parquet")
        pl.DataFrame({"chrom": [chrom] * len(here), "row_idx": [r[0] for r in here], "af_gnomad_genomes": [r[5] for r in here]},
                     schema_overrides={"row_idx": pl.UInt32, "af_gnomad_genomes": pl.Float32}).write_parquet(
            root / "groups" / "frequency" / f"homo_sapiens-chr{chrom}.parquet")
    monkeypatch.setattr(variant_biology, "ensembl_group_dirs", lambda cache, groups: ({g: cache / "groups" / g for g in groups}, {}))
    return root


_SUSCEPTIBLE = "Leprosy, susceptibility to, 1|Hepatitis C virus, susceptibility to"
_BREAST = "Breast-ovarian cancer, familial, susceptibility to, 1"


@pytest.mark.parametrize("gene, chrom, start, ref, genotype, phenotype, neutral", [
    ("IL10", "1", 206773552, "T", ["C", "T"], _SUSCEPTIBLE, True),
    ("IL10", "1", 206773552, "T", ["C", "C"], _SUSCEPTIBLE, True),
    # A disease among the names keeps the mark, however common the change.
    ("IL10", "1", 206773552, "T", ["C", "T"], _SUSCEPTIBLE + "|Crohn disease", False),
    # BRCA1 is written as a susceptibility too: a rare change, one with no figure here, and an insertion at a place
    # where another change (A>G) is common all stay red.
    ("BRCA1", "17", 43000001, "G", ["A", "G"], _BREAST, False),
    ("BRCA1", "17", 43000002, "G", ["A", "G"], _BREAST, False),
    ("BRCA1", "17", 43093220, "A", ["A", "ATGAAATACTGCTACTCTCT"], _BREAST, False),
    # Two changed letters, one of them rare.
    ("IL10", "1", 206773552, "T", ["A", "C"], _SUSCEPTIBLE, False),
])
def test_only_a_common_change_listed_as_a_susceptibility_alone_leaves_the_higher_risk_results(
        tmp_path: Path, monkeypatch, gene, chrom, start, ref, genotype, phenotype, neutral) -> None:
    """The lead, 2026-12-28: IL10 rs1800896 stood in red beside disease findings; ClinVar words BRCA1 the same way."""
    cache = _frequencies(tmp_path, monkeypatch, [("1", 206773552, "T", "C", 0.4006), ("1", 206773552, "T", "A", 0.00001),
                                                 ("17", 43000001, "G", "A", 0.00002), ("17", 43093220, "A", "G", 0.2993)])
    v = _build_variant({"rsid": "rs1", "gene": gene, "genotype": genotype, "module": "pathogenic", "weight": -1.0, "state": "risk",
                        "genotype_evidence": "called", "chrom": chrom, "start": start, "ref": ref, "clin_sig": "pathogenic",
                        "clinvar": True, "phenotype": phenotype, "conclusion": "x"}, {})
    assert len(report_logic.apply_risk_order([v], True, "pathogenic")) == 1 and v["risk_anchor"]
    assert bool(report_logic.apply_common_susceptibilities([v], cache)) is neutral
    assert bool(report_logic.apply_risk_order([v], True, "pathogenic")) is not neutral
    assert v["higher_risk"] is not neutral and ("risk_anchor" in v) is not neutral
    if neutral:
        assert v["inheritance"]["label"] == "Linked to susceptibility" and "about 40 in 100" in v["susceptibility"]["hint"]


@pytest.mark.parametrize("share, stars, neutral", [
    (0.0499, 1, False), (0.05, 1, True), (0.0501, 1, True), (0.4006, 1, True), (None, 1, False),
    # A well-reviewed call is kept, however common the change; one star or none is not that.
    (0.4006, 2, False), (0.4006, 3, False), (0.4006, 0, True),
])
@pytest.mark.parametrize("written", ["conclusion", "assertion"])
def test_the_same_record_leaves_the_higher_risk_results_by_frequency_and_review_alone(
        tmp_path: Path, monkeypatch, share, stars, neutral, written) -> None:
    """The model reviewer, 2026-12-28: one record, its figure missing and on both sides of the cutoff, and its review."""
    cache = _frequencies(tmp_path, monkeypatch, [("1", 206773552, "T", "C", share)])
    v = _build_variant({"rsid": "rs1", "gene": "IL10", "genotype": ["C", "T"], "module": "pathogenic", "weight": -1.0, "state": "risk",
                        "genotype_evidence": "called", "chrom": "1", "start": 206773552, "ref": "T", "clin_sig": "pathogenic",
                        "clinvar": True, "phenotype": _SUSCEPTIBLE,
                        "conclusion": f"ClinVar: pathogenic ({stars}★) — x | genotype: one copy" if written == "conclusion" else "x"}, {})
    if written == "assertion":
        v["clinvar_review"] = {"stars": stars}
    assert bool(report_logic.apply_common_susceptibilities([v], cache)) is neutral
    # ClinVar's own call stays on the row, whatever its mark; a well-reviewed one is not asked about.
    assert v["clin_sig"] == "pathogenic"
    expected = None if stars >= 2 else "common" if neutral else "no_figure" if share is None else "below_cutoff"
    assert (v.get("frequency_check") or {}).get("state") == expected


@pytest.mark.parametrize("share, words", [
    (0.0004, "fewer than 1 in 100"), (0.02, "about 2 in 100"), (0.0499, "just under 5 in 100"), (0.05, "at least 5 in 100"),
    (0.0501, "at least 5 in 100"), (0.4006, "about 40 in 100"),
])
def test_a_share_near_the_cutoff_says_which_side_it_is_on(share: float, words: str) -> None:
    assert report_logic._copies_in_100(share) == words


def test_a_susceptibility_whose_frequency_could_not_be_checked_says_so_in_its_details(tmp_path: Path, monkeypatch) -> None:
    """The same IL10 record is red on a machine without the frequency files: its details have to say why."""
    monkeypatch.setattr(variant_biology, "ensembl_group_dirs", lambda cache, groups: ({}, {"frequency": "not pulled"}))
    v = _build_variant({"rsid": "rs1", "gene": "IL10", "genotype": ["C", "T"], "module": "pathogenic", "weight": -1.0, "state": "risk",
                        "genotype_evidence": "called", "chrom": "1", "start": 206773552, "ref": "T", "clin_sig": "pathogenic",
                        "clinvar": True, "phenotype": _SUSCEPTIBLE, "conclusion": "ClinVar: pathogenic (1★) — x | genotype: one copy"}, {})
    assert report_logic.apply_common_susceptibilities([v], tmp_path) == []
    assert v["frequency_check"]["state"] == "not_run" and "susceptibility" not in v
    page = report_environment().get_template("longevity_report.html.j2").module.variant_detail_table(v, "")
    assert "How common the change is" in page and "Not checked: the gnomAD frequency files are not on this machine" in page


def test_without_frequencies_on_this_machine_a_susceptibility_stays_a_higher_risk(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(variant_biology, "ensembl_group_dirs", lambda cache, groups: ({}, {"frequency": "not pulled"}))
    assert variant_biology.allele_frequencies([("1", 206773552, "T", "C")], tmp_path) == {}
