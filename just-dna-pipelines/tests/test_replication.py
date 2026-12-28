"""V5, direction replication in public summary statistics (RM17), on locally built tabix files.

Fixtures from the handoff (just-dna-curation's module seat, 2026-12-14): rs113851554 (MEIS1) in FinnGen R12 G6_RLS,
beta +0.70 for T, the module's effect allele T at OR 1.89; and a multi-allelic site such as rs4751, whose resolution
lists several ALTs, for the rule that the pair comes from the module's own genotypes.
"""

import math
import os
import struct
import zlib
from pathlib import Path

import polars as pl
import pytest

from just_dna_pipelines.validation.remote_tabix import RemoteTabix, TabixIndex, inflate_blocks, reg2bins
from just_dna_pipelines.validation.replication import (
    FINNGEN,
    PAN_UKB,
    Target,
    TARGETS,
    allele_pair,
    default_opener,
    load_sources,
    replication_check,
    sign_test_p,
    size_agreement,
    source_group,
)

FG_HEADER = ["#chrom", "pos", "ref", "alt", "rsids", "pval", "beta"]
PU_HEADER = ["chr", "pos", "ref", "alt", "beta_EUR", "neglog10_pval_EUR"]


def _bgzf_block(data: bytes) -> bytes:
    deflate = zlib.compressobj(6, zlib.DEFLATED, -15)
    cdata = deflate.compress(data) + deflate.flush()
    header = b"\x1f\x8b\x08\x04" + b"\x00" * 4 + b"\x00\xff" + struct.pack("<H", 6) + b"BC" + struct.pack("<H", 2)
    bsize = len(header) + 2 + len(cdata) + 8 - 1
    return header + struct.pack("<H", bsize) + cdata + struct.pack("<II", zlib.crc32(data), len(data))


def _tabix_pair(lines: list[list[str]], names: list[str]) -> tuple[bytes, bytes]:
    """A one-block BGZF file and a `.tbi` whose bin 0 spans it for every contig."""
    text = "\n".join("\t".join(map(str, f)) for f in lines).encode() + b"\n"
    data = _bgzf_block(text) + _bgzf_block(b"")
    blob = b"\x00".join(n.encode() for n in names) + b"\x00"
    body = b"TBI\x01" + struct.pack("<8i", len(names), 0, 1, 2, 2, ord("#"), 0, len(blob)) + blob
    for _ in names:
        body += struct.pack("<i", 1) + struct.pack("<Ii", 0, 1) + struct.pack("<QQ", 0, len(data) << 16)
        body += struct.pack("<i", 0)
    return data, zlib.compress(body, wbits=31)


def _table(lines: list[list[str]], names: tuple[str, ...] = ("1", "2", "9")) -> RemoteTabix:
    data, index = _tabix_pair(lines, list(names))
    return RemoteTabix(lambda start, length: data[start:start + length], TabixIndex.parse(index))


def _module(tmp_path: Path, rows: list[dict], categories: dict[str, str] | None = None,
            pmid: str = "33239738") -> Path:
    d = tmp_path / "mod"
    d.mkdir()
    full = [{"variant_key": r["rsid"], "chrom": "2", "ref": "G", "alts": ["T"], "effect_size": 1.89,
             "effect_measure": "OR", "trait_efo_id": "MONDO_0005391", **r} for r in rows]
    pl.DataFrame(full, schema_overrides={"start": pl.UInt32, "alts": pl.List(pl.String),
                                         "genotype": pl.List(pl.String), "effect_size": pl.Float64}
                 ).write_parquet(d / "weights.parquet")
    if categories:
        pl.DataFrame({"variant_key": list(categories), "category": list(categories.values())}
                     ).write_parquet(d / "annotations.parquet")
    pl.DataFrame({"rsid": sorted({r["rsid"] for r in full})}).join(
        pl.DataFrame({"trait_efo_id": sorted({r["trait_efo_id"] or "" for r in full})}), how="cross").with_columns(
        pl.col("trait_efo_id").replace("", None), pmid=pl.lit(pmid)).write_parquet(d / "studies.parquet")
    return d


def _genotypes(rsid: str, start: int, pair: tuple[str, str], effect: str, **extra) -> list[dict]:
    a, b = pair
    return [{"rsid": rsid, "start": start, "genotype": list(g), "effect_allele": effect, **extra}
            for g in ((a, a), (a, b), (b, b))]


def test_the_handoff_fixture_replicates_in_finngen(tmp_path: Path) -> None:
    module = _module(tmp_path, _genotypes("rs113851554", 66523432, ("G", "T"), "T", alts=["A", "T"]))
    table = _table([FG_HEADER, ["2", 66523432, "G", "T", "rs113851554", "1.8e-100", "0.702762"]])
    results = replication_check(module, open_cohort=lambda c, p: table, lift=lambda c, p: None)
    independent, overlap, *_ = (r.as_dict() for r in results)
    assert (independent["n"], independent["agreeing"]) == (1, 1)
    row = independent["by_trait"][0]
    assert (row["trait"], row["found"], row["same_direction_p05"], row["sign_test_p"]) == ("Restless legs", 1, 1, 0.5)
    assert overlap["n"] == 0 and overlap["by_trait"] == []


def test_the_cohort_beta_flips_when_the_effect_allele_is_the_files_ref_and_with_the_targets_sign(tmp_path: Path) -> None:
    module = _module(tmp_path, _genotypes("rs1", 100, ("G", "T"), "T"))
    flipped = _table([FG_HEADER, ["2", 100, "T", "G", "rs1", "0.2", "-0.5"]])  # T is REF here; G's beta -0.5
    r = replication_check(module, open_cohort=lambda c, p: flipped, lift=lambda c, p: None)[0].as_dict()
    assert (r["agreeing"], r["disagreeing"]) == (1, 0)
    reversed_target = (Target("Restless legs", "MONDO_0005391", None, FINNGEN, "G6_RLS", -1, True),)
    r = replication_check(module, open_cohort=lambda c, p: flipped, lift=lambda c, p: None,
                          targets=reversed_target)[0].as_dict()
    assert (r["agreeing"], r["disagreeing"]) == (0, 1)
    assert r["by_trait"][0]["same_direction_p05"] == 0


def test_a_multi_allelic_site_matches_only_the_modules_own_pair(tmp_path: Path) -> None:
    # rs4751-like: the site lists A, C, T as ALTs; the module's genotypes use G and C only.
    module = _module(tmp_path, _genotypes("rs4751", 200, ("C", "G"), "C", alts=["A", "C", "T"]))
    table = _table([FG_HEADER, ["2", 200, "G", "A", "rs4751", "0.01", "-0.9"],
                    ["2", 200, "G", "C", "rs4751", "0.01", "0.3"]])
    r = replication_check(module, open_cohort=lambda c, p: table, lift=lambda c, p: None)[0].as_dict()
    assert (r["n"], r["agreeing"]) == (1, 1)
    # The effect allele C, but against A, not the module's G: another contrast, never read as this one.
    only_other = _table([FG_HEADER, ["2", 200, "C", "A", "rs4751", "0.01", "0.9"]])
    r = replication_check(module, open_cohort=lambda c, p: only_other, lift=lambda c, p: None)[0].as_dict()
    assert r["n"] == 0 and r["not_assessed"] == {"comparison: not in the cohort": 1}


def test_pan_ukb_is_overlap_lifted_and_reads_minus_log10_p(tmp_path: Path) -> None:
    rows = _genotypes("rs5", 1000, ("A", "G"), "A", trait_efo_id="EFO_0007660", effect_measure="beta",
                      effect_size=0.02)
    rows += _genotypes("rs6", 2000, ("A", "G"), "A", trait_efo_id="EFO_0007660", effect_measure="beta",
                       effect_size=0.02)
    rows += _genotypes("rs7", 3000, ("A", "G"), "A", trait_efo_id="EFO_0007660", effect_measure="beta",
                       effect_size=0.02)
    module = _module(tmp_path, rows)
    table = _table([PU_HEADER, ["2", 1500, "G", "A", "0.01", "3"], ["2", 2500, "G", "A", "NA", "NA"]])
    lifted = {1000: 1500, 2000: 2500}
    _, overlap, *_ = replication_check(module, open_cohort=lambda c, p: table, lift=lambda c, p: lifted.get(p))
    r = overlap.as_dict()
    assert (r["n"], r["agreeing"]) == (1, 1)
    assert r["not_assessed"] == {"comparison: no estimate in the cohort": 1, "comparison: no liftover to GRCh37": 1}
    assert r["by_trait"][0]["same_direction_p05"] == 1  # 10^-3


def test_traits_without_a_public_cohort_and_rows_without_a_sign_are_not_assessed(tmp_path: Path) -> None:
    rows = _genotypes("rs8", 100, ("A", "G"), "A", trait_efo_id=None, effect_measure="beta", effect_size=0.1)
    rows += _genotypes("rs9", 200, ("A", "G"), "", effect_measure="beta", effect_size=0.1)
    module = _module(tmp_path, rows, categories={"rs8": "Beat synchronization"})
    independent, overlap, *_ = (r.as_dict() for r in replication_check(module, open_cohort=lambda c, p: None,
                                                                  lift=lambda c, p: None))
    for r in (independent, overlap):
        assert r["n"] == 0
        assert r["not_assessed"] == {
            "row: no effect allele with a signed effect, in the row or its studies": 1,
            "effect: no public cohort for the trait (Beat synchronization)": 1}


def test_a_category_target_tells_apart_two_traits_sharing_one_efo_id() -> None:
    left = Target("Left-handedness", "EFO_0009902", r"left", PAN_UKB, "x", 1, False)
    assert left.matches("EFO_0009902", "Left-handedness")
    assert not left.matches("EFO_0009902", "Ambidexterity")
    walking = Target("Walking pace", None, r"^walking pace", PAN_UKB, "y", 1, False)
    assert walking.matches(None, "Walking pace") and not walking.matches(None, None)


@pytest.mark.parametrize(("ref", "genotypes", "effect", "pair"), [
    ("G", [["G", "G"], ["G", "T"]], "T", ("G", "T")),
    ("T", [["C", "G"], ["G", "G"]], "C", ("C", "G")),   # neither is the reference: the pair as the module writes it
    ("G", [["T", "T"]], "T", ("G", "T")),                # one allele seen, paired with the reference
    ("G", [["G", "G"]], "G", None),                      # the effect allele is the reference: the other is unknown
    ("G", [["A", "C"], ["C", "T"]], "C", None),          # three alleles: no pair
])
def test_the_allele_pair_comes_from_the_modules_genotypes(ref, genotypes, effect, pair) -> None:
    assert allele_pair(ref, genotypes, effect) == pair


def test_the_sign_test() -> None:
    assert sign_test_p(0, 0) is None
    assert sign_test_p(25, 25) == pytest.approx(2.98e-8, rel=1e-2)
    assert sign_test_p(5, 10) == pytest.approx(0.623, abs=1e-3)


def test_the_reader_finds_exact_positions_only_and_drops_a_cut_block() -> None:
    table = _table([FG_HEADER, ["1", 10, "A", "G", "rs1", "0.1", "0.2"], ["1", 11, "C", "T", "rs2", "0.1", "0.2"],
                    ["9", 10, "A", "G", "rs3", "0.1", "0.2"]])
    assert table.header() == ["chrom", "pos", "ref", "alt", "rsids", "pval", "beta"]
    assert [f[4] for f in table.fetch("chr1", 10)] == ["rs1"]
    assert table.fetch("X", 10) == []
    block = _bgzf_block(b"abc\n")
    assert inflate_blocks(block + block[:10]) == b"abc\n"
    assert 0 in reg2bins(5, 6) and 4681 in reg2bins(5, 6)


@pytest.mark.skipif(not os.environ.get("JUST_DNA_NETWORK_TESTS"), reason="reads FinnGen R12 over the network")
def test_the_handoff_fixture_in_the_real_finngen_file(tmp_path: Path) -> None:
    table = default_opener(tmp_path)(FINNGEN, "G6_RLS")
    header = table.header()
    rows = [dict(zip(header, f)) for f in table.fetch("2", 66523432)]
    assert [(r["ref"], r["alt"], round(float(r["beta"]), 2)) for r in rows] == [("G", "T", 0.70)]


@pytest.mark.parametrize(("pmid", "place"), [("33239738", 0), ("42237039", 2), ("40205036", 3), ("99999999", 3),
                                             ("7742536", 0)])
def test_finngen_is_independent_only_of_papers_that_did_not_count_it(tmp_path: Path, pmid: str, place: int) -> None:
    """A paper that counted FinnGen, one looked at and not settled, one never looked at, and one older than FinnGen."""
    module = _module(tmp_path, _genotypes("rs1", 100, ("G", "T"), "T"), pmid=pmid)
    table = _table([FG_HEADER, ["2", 100, "G", "T", "rs1", "0.001", "0.4"]])
    results = replication_check(module, open_cohort=lambda c, p: table, lift=lambda c, p: None)
    assert [r.n for r in results] == [int(i == place) for i in range(4)]


def test_one_shared_paper_makes_an_effect_shared_and_no_paper_leaves_it_unsettled() -> None:
    sources = {"30000001": False, "30000002": True}
    assert source_group(("30000001",), sources) == "independent"
    assert source_group(("30000001", "30000002", "30000003"), sources) == "source includes FinnGen"
    assert source_group(("30000001", "30000003"), sources) == "source not settled"
    assert source_group((), sources) == "source not settled"


def test_a_genes_own_effect_is_never_tested_as_the_variants(tmp_path: Path) -> None:
    unit = "odds ratio per carrier of a damaging variant, against non-carriers (not this variant's own)"
    module = _module(tmp_path, _genotypes("rs1", 100, ("G", "T"), "T", effect_unit=unit))
    table = _table([FG_HEADER, ["2", 100, "G", "T", "rs1", "0.001", "0.4"]])
    r = replication_check(module, open_cohort=lambda c, p: table, lift=lambda c, p: None)[0].as_dict()
    assert r["n"] == 0 and r["not_assessed"] == {"row: the effect is the gene's, not this variant's own": 1}


def test_sizes_are_compared_only_where_the_module_states_odds_per_copy(tmp_path: Path) -> None:
    header = [*FG_HEADER, "sebeta"]
    rows = _genotypes("rs1", 100, ("G", "T"), "T", effect_size=2.0, effect_unit="odds ratio per copy of the effect allele")
    rows += _genotypes("rs2", 200, ("G", "T"), "T", effect_size=2.0,
                       effect_unit="odds ratio; the study does not say whether this is per copy")
    half = math.log(2.0) / 2
    table = _table([header, ["2", 100, "T", "G", "rs1", "0.001", -half, "0.1"], ["2", 200, "G", "T", "rs2", "0.001", "3", "0.1"]])
    r = replication_check(_module(tmp_path, rows), open_cohort=lambda c, p: table, lift=lambda c, p: None)[0].as_dict()
    size = r["by_trait"][0]["size_agreement"]
    assert r["n"] == 2 and size["n"] == 1 and size["slope"] == pytest.approx(0.5)
    assert size["slope_95"][0] < 0.5 < size["slope_95"][1]


def test_a_slope_weighs_each_effect_by_finngens_precision() -> None:
    assert size_agreement([]) is None
    assert size_agreement([(1.0, 1.0, 0.01), (1.0, 0.0, 100.0)])["slope"] == pytest.approx(1.0, abs=1e-6)


def test_each_paper_and_each_finngen_condition_is_listed_once() -> None:
    assert set(load_sources().values()) == {True, False}
    finngen = [t for t in TARGETS if t.cohort == FINNGEN]
    assert len({t.phenotype for t in finngen}) == len({t.efo for t in finngen}) == len(finngen)
