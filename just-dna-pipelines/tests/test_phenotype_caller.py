"""The diplotype caller: status logic, restoration, and the parquet contract.

Fixtures are compiled from vendored spec dirs at test time (see ``phenotype_fixtures``), so the caller
runs against a real 0.7 artifact. Expected phenotypes are **derived** from each module's own diplotype
table rather than hardcoded — the runtime-ground-truth rule — so a wrong allele lookup or a sort bug
fails across the whole table, not just a hand-picked case.
"""

from __future__ import annotations

import dataclasses
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest
from just_dna_compiler.compiler import ARTIFACT_PARQUETS, compile_module

from phenotype_fixtures import FIXTURES_DIR, compile_fixture, probe_local

from just_dna_pipelines.annotation import report_logic
from just_dna_pipelines.annotation.hf_modules import ModuleInfo, ModuleTable, get_module_table_url
from just_dna_pipelines.annotation import phenotype_caller
from just_dna_pipelines.annotation.phenotype_caller import (
    PHENOTYPE_CALL_SCHEMA,
    Candidate,
    GeneDefinition,
    PhenotypeCall,
    SiteEvidence,
    _allele_at,
    _candidate_rows,
    _write_calls,
    call_gene,
    call_phenotype_module,
    gather_site_evidence,
    load_phenotype_definition,
)
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.module_config import QualityFilters
from just_dna_pipelines.annotation.restoration import (
    CallsetScope,
    RestorationContext,
    build_restoration_context,
)

APOE_SITE_1 = "19:44908684"  # rs429358
APOE_SITE_2 = "19:44908822"  # rs7412


@pytest.fixture(scope="module")
def apoe_def(tmp_path_factory) -> GeneDefinition:
    module_dir = compile_fixture("apoe_epsilon", tmp_path_factory.mktemp("apoe"))
    info = probe_local(module_dir, "apoe_epsilon")
    return load_phenotype_definition("apoe_epsilon", info).genes["APOE"]


@pytest.fixture(scope="module")
def hfe_def(tmp_path_factory) -> GeneDefinition:
    module_dir = compile_fixture("hfe_compound_het", tmp_path_factory.mktemp("hfe"))
    info = probe_local(module_dir, "hfe_compound_het")
    return load_phenotype_definition("hfe_compound_het", info).genes["HFE"]


def _evidence(gene_def: GeneDefinition, observed: dict[str, object]) -> list[SiteEvidence]:
    """Build a SiteEvidence list from a {site_key: [alleles] | "no_call" | "restored"} map."""
    out: list[SiteEvidence] = []
    for key, meta in gene_def.site_meta.items():
        chrom, start = key.split(":")
        value = observed.get(key, "no_call")
        if value == "no_call":
            out.append(SiteEvidence(rsid=meta["rsid"], chrom=chrom, start=int(start), ref=meta["ref"],
                                    observed=None, evidence="no_call", matched_by=None,
                                    restored_flank_bp=None))
        elif value == "restored":
            out.append(SiteEvidence(rsid=meta["rsid"], chrom=chrom, start=int(start), ref=meta["ref"],
                                    observed=[meta["ref"], meta["ref"]], evidence="restored_hom_ref",
                                    matched_by=None, restored_flank_bp=500))
        else:
            out.append(SiteEvidence(rsid=meta["rsid"], chrom=chrom, start=int(start), ref=meta["ref"],
                                    observed=list(value), evidence="called", matched_by="position",
                                    restored_flank_bp=None))
    return out


class TestCallGeneStatus:
    """The four statuses, exercised through the pure `call_gene`."""

    def test_nothing_observed_is_not_assessable(self, apoe_def: GeneDefinition) -> None:
        """Every site no_call → not_assessable. Never a silent e3/e3 default."""
        call = call_gene("apoe_epsilon", apoe_def, _evidence(apoe_def, {}))
        assert call.status == "not_assessable"
        assert call.phenotype is None
        # Every diplotype is trivially consistent when nothing constrains it — the reader is shown
        # what was considered rather than an empty card.
        assert len(call.candidates) == len(apoe_def.diplotypes)

    def test_a_genotype_no_pair_explains_is_no_match(self, apoe_def: GeneDefinition) -> None:
        call = call_gene(
            "apoe_epsilon",
            apoe_def,
            _evidence(apoe_def, {APOE_SITE_1: ["C", "C"], APOE_SITE_2: ["T", "T"]}),
        )
        assert call.status == "no_match"
        assert call.candidates == []

    def test_double_het_resolves_to_e2_e4(self, apoe_def: GeneDefinition) -> None:
        """The plan's headline case: unphased het at both sites, e1 undefined → called e2/e4."""
        call = call_gene(
            "apoe_epsilon",
            apoe_def,
            _evidence(apoe_def, {APOE_SITE_1: ["C", "T"], APOE_SITE_2: ["C", "T"]}),
        )
        assert call.status == "called"
        assert call.phenotype == "APOE ε2/ε4"
        assert {(c.haplotype_a, c.haplotype_b) for c in call.candidates} == {("e2", "e4")}

    def test_a_no_call_site_splits_candidates_and_phase_does_not_decide(self, apoe_def) -> None:
        """rs429358 het, rs7412 not called: e2/e4 and e3/e4 both fit — but at the *no_call* site, so a
        call there (not phase) would settle it. phase_would_decide must be False."""
        call = call_gene(
            "apoe_epsilon", apoe_def, _evidence(apoe_def, {APOE_SITE_1: ["C", "T"]})
        )
        assert call.status == "ambiguous"
        assert call.phase_would_decide is False
        phenos = {c.phenotype for c in call.candidates}
        assert len(phenos) > 1


class TestPhaseAmbiguity:
    def test_hfe_double_het_is_ambiguous_and_phase_would_decide(self, hfe_def: GeneDefinition) -> None:
        """Compound het (trans) vs cis carrier: same observed alleles, different homolog assignment."""
        sites = {k: ["A", "G"] if "26092913" in k else ["C", "G"] for k in hfe_def.site_meta}
        call = call_gene("hfe_compound_het", hfe_def, _evidence(hfe_def, sites))
        assert call.status == "ambiguous"
        assert call.phase_would_decide is True
        assert len(call.candidates) == 2


class TestDerivedFromTheModulesOwnTable:
    """For every diplotype the module defines, feed the exact genotype it implies and require the call.

    This is the runtime-ground-truth test: the expectation is read off the module, so it catches a
    wrong `_allele_at` (unlisted-site convention) or a sort bug over the whole table at once.
    """

    @pytest.mark.parametrize("fixture", ["apoe_epsilon", "hfe_compound_het", "fut2_secretor", "abo_phenotype"])
    def test_every_diplotype_calls_its_own_phenotype(self, fixture: str, tmp_path: Path) -> None:
        module_dir = compile_fixture(fixture, tmp_path / fixture)
        info = probe_local(module_dir, fixture)
        definition = load_phenotype_definition(fixture, info)
        for gene_def in definition.genes.values():
            rows = _candidate_rows(gene_def)
            assert rows, f"{fixture}/{gene_def.gene} offers the caller nothing to consider"
            for diplo in rows:
                a, b = diplo["haplotype_a"], diplo["haplotype_b"]
                observed = {
                    key: sorted([_allele_at(gene_def, a, key), _allele_at(gene_def, b, key)])
                    for key in gene_def.site_meta
                }
                call = call_gene(fixture, gene_def, _evidence(gene_def, observed))
                # The genotype may be explained by more than this one diplotype (a homozygote is
                # unambiguous, a double-het need not be), but the authored phenotype must always be
                # among the candidates, and whenever exactly one diplotype is consistent the call must
                # be `called` with that diplotype's own phenotype.
                candidate_pairs = {(c.haplotype_a, c.haplotype_b) for c in call.candidates}
                assert (a, b) in candidate_pairs, f"{fixture} {a}/{b} not among candidates"
                if len(call.candidates) == 1:
                    assert call.status == "called", f"{fixture} {a}/{b}"
                    assert call.phenotype == diplo["phenotype"], f"{fixture} {a}/{b}"

    def test_the_derived_check_fails_on_a_broken_allele_lookup(self, tmp_path: Path, monkeypatch) -> None:
        """Demonstrate the derived test catches a real bug: make `_allele_at` always return ref.

        With every haplotype reading as reference at every site, the only genotype any pair produces is
        hom-ref, so a heterozygous-diplotype genotype resolves to the wrong diplotype (or none) — the
        derived assertions above must then fail.
        """
        import just_dna_pipelines.annotation.phenotype_caller as pc

        module_dir = compile_fixture("apoe_epsilon", tmp_path / "apoe")
        info = probe_local(module_dir, "apoe_epsilon")
        gene_def = load_phenotype_definition("apoe_epsilon", info).genes["APOE"]

        monkeypatch.setattr(pc, "_allele_at", lambda gd, hap, key: gd.site_meta[key]["ref"])
        # e2/e4 implies a het genotype under the real alleles; feed that, expect the broken lookup to
        # NOT reproduce e2/e4 as the sole called diplotype.
        observed = {APOE_SITE_1: ["C", "T"], APOE_SITE_2: ["C", "T"]}
        call = call_gene("apoe_epsilon", gene_def, _evidence(gene_def, observed))
        assert not (
            call.status == "called" and call.phenotype == "APOE ε2/ε4"
        ), "broken _allele_at should not still produce the correct call"


@pytest.fixture(scope="module")
def fut2_def(tmp_path_factory) -> GeneDefinition:
    module_dir = compile_fixture("fut2_secretor", tmp_path_factory.mktemp("fut2"))
    info = probe_local(module_dir, "fut2_secretor")
    return load_phenotype_definition("fut2_secretor", info).genes["FUT2"]


def _independent_bin(score: float, bins_csv: Path) -> str | None:
    """Bin a score straight from the authored CSV, without the caller's code: inclusive bounds, the
    higher `measure_min` owns a shared endpoint, the `unresolved` sentinel never participates."""
    bins = pl.read_csv(bins_csv).filter(~pl.col("unresolved"))
    hits = [
        r for r in bins.iter_rows(named=True)
        if (r["measure_min"] is None or score >= r["measure_min"])
        and (r["measure_max"] is None or score <= r["measure_max"])
    ]
    if not hits:
        return None
    return max(hits, key=lambda r: r["measure_min"] if r["measure_min"] is not None else -1e9)["phenotype"]


class TestScoreAndBin:
    """The allele_function + activity_phenotype combiner, on the FUT2 secretor pilot."""

    def test_the_module_loads_as_score_and_bin(self, fut2_def: GeneDefinition) -> None:
        assert fut2_def.combiner == "activity"
        assert fut2_def.diplotypes == []
        # The sentinel row is for the nothing-observed case and must never be a bin the scan can hit.
        assert all(b.get("unresolved") is not True for b in fut2_def.activity_bins)

    def test_every_pair_lands_in_the_bin_its_summed_activity_names(self, fut2_def: GeneDefinition) -> None:
        """Each pair's phenotype is re-derived from the authored CSVs, not from the caller's binning."""
        functions = pl.read_csv(FIXTURES_DIR / "fut2_secretor" / "allele_function.csv")
        value = dict(zip(functions["allele"], functions["activity_value"]))
        bins_csv = FIXTURES_DIR / "fut2_secretor" / "activity_phenotype.csv"
        rows = _candidate_rows(fut2_def)
        pairs = {(r["haplotype_a"], r["haplotype_b"]) for r in rows}
        alleles = sorted(value)
        assert pairs == {(a, b) for i, a in enumerate(alleles) for b in alleles[i:]}
        for row in rows:
            score = value[row["haplotype_a"]] + value[row["haplotype_b"]]
            assert row["activity_score"] == pytest.approx(score)
            assert row["phenotype"] == _independent_bin(score, bins_csv), row

    def test_secretor_status_is_dominant(self, fut2_def: GeneDefinition) -> None:
        """Domain rule the activity scale was chosen to honour: one functional Se copy is a secretor."""
        for row in _candidate_rows(fut2_def):
            if "Se" in (row["haplotype_a"], row["haplotype_b"]):
                assert row["phenotype"] == "Secretor", row
        by_pair = {(r["haplotype_a"], r["haplotype_b"]): r["phenotype"] for r in _candidate_rows(fut2_def)}
        assert by_pair[("se428", "se428")] == "Non-secretor"
        assert by_pair[("se385", "se385")] == "Weak secretor"

    def test_a_homozygous_null_calls_non_secretor(self, fut2_def: GeneDefinition) -> None:
        sites = {k: (["A", "A"] if "48703417" in k else "restored") for k in fut2_def.site_meta}
        call = call_gene("fut2_secretor", fut2_def, _evidence(fut2_def, sites))
        assert call.status == "called"
        assert call.phenotype == "Non-secretor"
        assert [c.activity_score for c in call.candidates] == [0.0]

    def test_nothing_observed_is_not_assessable_not_the_sentinel(self, fut2_def: GeneDefinition) -> None:
        call = call_gene("fut2_secretor", fut2_def, _evidence(fut2_def, {}))
        assert call.status == "not_assessable"
        assert call.phenotype is None


def _phased(gene_def: GeneDefinition, calls: dict[str, tuple[list[str], int | None]]) -> list[SiteEvidence]:
    """SiteEvidence from {key: (alleles in homolog order, phase_set or None for unphased)}."""
    out: list[SiteEvidence] = []
    for key, meta in gene_def.site_meta.items():
        chrom, start = key.split(":")
        alleles, ps = calls[key]
        out.append(SiteEvidence(
            rsid=meta["rsid"], chrom=chrom, start=int(start), ref=meta["ref"],
            observed=sorted(alleles), evidence="called", matched_by="position", restored_flank_bp=None,
            phased_alleles=alleles if ps is not None else None, phase_set=ps,
        ))
    return out


HFE_C282Y = "6:26092913"  # rs1800562, G>A
HFE_H63D = "6:26090951"   # rs1799945, C>G


class TestPhaseSets:
    """Phase decides the HFE finding: trans is the compound heterozygote, cis is a simple carrier."""

    def test_trans_in_one_phase_set_is_the_compound_heterozygote(self, hfe_def: GeneDefinition) -> None:
        # 0|1 at C282Y and 1|0 at H63D: the two variants sit on different homologs.
        call = call_gene("hfe_compound_het", hfe_def, _phased(hfe_def, {
            HFE_C282Y: (["G", "A"], 7), HFE_H63D: (["G", "C"], 7),
        }))
        assert call.status == "called"
        assert call.phenotype == "One C282Y and one H63D change, on different copies"
        assert call.phase_would_decide is False

    def test_cis_in_one_phase_set_is_the_single_chromosome_carrier(self, hfe_def: GeneDefinition) -> None:
        # 0|1 at both: both variants on the second homolog, an intact HFE on the first.
        call = call_gene("hfe_compound_het", hfe_def, _phased(hfe_def, {
            HFE_C282Y: (["G", "A"], 7), HFE_H63D: (["C", "G"], 7),
        }))
        assert call.status == "called"
        assert call.phenotype == "C282Y and H63D on the same copy"

    def test_different_phase_sets_do_not_phase_the_pair(self, hfe_def: GeneDefinition) -> None:
        """Two `|` genotypes in different blocks say nothing about each other: still ambiguous."""
        call = call_gene("hfe_compound_het", hfe_def, _phased(hfe_def, {
            HFE_C282Y: (["G", "A"], 7), HFE_H63D: (["C", "G"], 99),
        }))
        assert call.status == "ambiguous"
        assert call.phase_would_decide is True

    def test_phase_is_read_from_gt_and_ps_on_a_real_frame(self, hfe_def: GeneDefinition) -> None:
        """End to end through gather_site_evidence: `|` with an equal PS phases, `|` without PS does not."""
        base = build_restoration_context(pl.LazyFrame(schema={"chrom": pl.String, "start": pl.UInt32}), 10_000)

        def frame(gts: list[str], ps: list[int | None]) -> pl.LazyFrame:
            return pl.DataFrame(
                {"chrom": ["6", "6"], "start": [26092913, 26090951], "rsid": [None, None],
                 "ref": ["G", "C"], "alt": ["A", "G"], "filter": ["PASS", "PASS"], "GT": gts,
                 "PS": ps, "genotype": [["A", "G"], ["C", "G"]]},
                schema_overrides={"start": pl.UInt32, "PS": pl.Int32, "genotype": pl.List(pl.String)},
            ).lazy()

        trans = gather_site_evidence(frame(["0|1", "1|0"], [26090951, 26090951]), hfe_def, base)
        assert {s.phase_set for s in trans} == {26090951}
        assert call_gene("hfe_compound_het", hfe_def, trans).phenotype == "One C282Y and one H63D change, on different copies"

        no_ps = gather_site_evidence(frame(["0|1", "1|0"], [None, None]), hfe_def, base)
        assert all(s.phased_alleles is None for s in no_ps)
        assert call_gene("hfe_compound_het", hfe_def, no_ps).status == "ambiguous"

    def test_a_split_multiallelic_site_reads_the_site_genotype_not_its_gt(
        self, hfe_def: GeneDefinition, tmp_path: Path
    ) -> None:
        """`G>A,C 1|2` split one row per ALT: the C282Y row's GT `1|0` names G for its `0`, which is C.
        Normalization rejoins the two rows into the site. Each slot is claimed by one row and both rows
        share a phase set, so the site keeps its phase: A on the first copy, C on the second."""
        base = build_restoration_context(pl.LazyFrame(schema={"chrom": pl.String, "start": pl.UInt32}), 10_000)
        vcf_path = tmp_path / "hfe_split.vcf"
        vcf_path.write_text(
            "##fileformat=VCFv4.2\n"
            + GRCH38_CONTIGS +
            '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
            '##FORMAT=<ID=PS,Number=1,Type=Integer,Description="Phase set">\n'
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSAMPLE\n"
            "6\t26092913\t.\tG\tA\t50\tPASS\t.\tGT:PS\t1|0:26092913\n"
            "6\t26092913\t.\tG\tC\t50\tPASS\t.\tGT:PS\t0|1:26092913\n"
        )
        site = next(
            s for s in gather_site_evidence(_normalized(vcf_path, tmp_path), hfe_def, base) if s.start == 26092913
        )
        assert site.observed == ["A", "C"]
        assert site.phased_alleles == ["A", "C"]
        assert site.phase_set == 26092913


#: GRCh38's lengths of four chromosomes: a header must name the build, or the file's rows must (GitHub issue 57).
GRCH38_CONTIGS = (
    "##contig=<ID=1,length=248956422>\n##contig=<ID=2,length=242193529>\n"
    "##contig=<ID=3,length=198295559>\n##contig=<ID=6,length=170805979>\n"
)


def _normalized(vcf_path: Path, tmp_path: Path) -> pl.LazyFrame:
    """The VCF as annotation reads it: normalized, unfiltered."""
    result = normalize_vcf(vcf_path, QualityFilters(), tmp_path / f"{vcf_path.stem}_normalized", run_tag="test")
    return pl.scan_parquet(result.output_path)


class TestPipeDelimitedMultiAllelicAlt:
    """The normalized frame joins multi-allelic VCF ALT values with ``|`` (e.g. ``A|C``)."""

    def test_phased_multiallelic_vcf_preserves_phase_through_normalization(
        self, hfe_def: GeneDefinition, tmp_path: Path
    ) -> None:
        vcf_path = tmp_path / "hfe_multiallelic.vcf"
        vcf_path.write_text(
            "##fileformat=VCFv4.2\n"
            + GRCH38_CONTIGS +
            '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
            '##FORMAT=<ID=PS,Number=1,Type=Integer,Description="Phase set">\n'
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSAMPLE\n"
            "6\t26092913\trs1800562\tG\tA,C\t50\tPASS\t.\tGT:PS\t0|1:26090951\n"
            "6\t26090951\trs1799945\tC\tG,T\t50\tPASS\t.\tGT:PS\t1|0:26090951\n"
        )
        lf = _normalized(vcf_path, tmp_path)
        assert set(lf.collect()["alt"].to_list()) == {"A|C", "G|T"}

        ctx = build_restoration_context(lf, 10_000)
        evidence = gather_site_evidence(lf, hfe_def, ctx)
        assert {s.phase_set for s in evidence} == {26090951}
        call = call_gene("hfe_compound_het", hfe_def, evidence)
        assert call.status == "called"
        assert call.phenotype == "One C282Y and one H63D change, on different copies"
        assert call.phase_would_decide is False

    def test_second_alt_allele_in_pipe_delimited_vcf_does_not_raise(
        self, hfe_def: GeneDefinition, tmp_path: Path
    ) -> None:
        vcf_path = tmp_path / "hfe_alt2.vcf"
        vcf_path.write_text(
            "##fileformat=VCFv4.2\n"
            + GRCH38_CONTIGS +
            '##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">\n'
            '##FORMAT=<ID=PS,Number=1,Type=Integer,Description="Phase set">\n'
            "#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tSAMPLE\n"
            "6\t26092913\trs1800562\tG\tC,A\t50\tPASS\t.\tGT:PS\t0|2:26090951\n"
            "6\t26090951\trs1799945\tC\tT,G\t50\tPASS\t.\tGT:PS\t2|0:26090951\n"
        )
        lf = _normalized(vcf_path, tmp_path)
        ctx = build_restoration_context(lf, 10_000)
        evidence = gather_site_evidence(lf, hfe_def, ctx)
        call = call_gene("hfe_compound_het", hfe_def, evidence)
        assert call.status == "called"
        assert call.phenotype == "One C282Y and one H63D change, on different copies"

    def test_pipe_delimited_position_relevance_and_indel_window(self, abo_def: GeneDefinition) -> None:
        # Multi-allelic indel in Ensembl spelling (G>A|GC, GT=0/2) matches ABO 261 via indel_window
        # and translates into the module's spelling ["T", "TC"].
        vcf = pl.DataFrame(
            {
                "chrom": ["9", "9", "9"],
                "start": [133255928, 133255935, 133257520],
                "rsid": [None, None, None],
                "ref": ["C", "G", "G"],
                "alt": ["A|G", "A|T", "A|GC"],
                "filter": ["PASS", "PASS", "PASS"],
                "GT": ["0/2", "0/2", "0/2"],
                "genotype": [["C", "G"], ["G", "T"], ["G", "GC"]],
            },
            schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)},
        ).lazy()
        evidence = gather_site_evidence(vcf, abo_def, _wgs(vcf))
        site_261 = next(e for e in evidence if f"{e.chrom}:{e.start}" == ABO_261)
        assert (site_261.matched_by, site_261.observed) == ("indel_window", ["T", "TC"])
        call = call_gene("abo_phenotype", abo_def, evidence)
        assert (call.status, call.phenotype) == ("called", "Blood group B (III)")

        # Position relevance tiebreaker prefers the pipe-delimited record carrying a defining allele
        # over an unrelated SNV at the same anchor.
        tie_vcf = pl.DataFrame(
            {
                "chrom": ["9", "9", "9", "9"],
                "start": [133255928, 133255935, 133257521, 133257521],
                "rsid": [None, None, None, None],
                "ref": ["C", "G", "T", "T"],
                "alt": ["G", "T", "A", "G|TC"],
                "filter": ["PASS", "PASS", "PASS", "PASS"],
                "GT": ["0/1", "0/1", "0/1", "0/2"],
                "genotype": [["C", "G"], ["G", "T"], ["A", "T"], ["T", "TC"]],
            },
            schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)},
        ).lazy()
        tie_evidence = gather_site_evidence(tie_vcf, abo_def, _wgs(tie_vcf))
        tie_261 = next(e for e in tie_evidence if f"{e.chrom}:{e.start}" == ABO_261)
        assert (tie_261.matched_by, tie_261.observed) == ("position", ["T", "TC"])


@pytest.fixture(scope="module")
def abo_def(tmp_path_factory) -> GeneDefinition:
    module_dir = compile_fixture("abo_phenotype", tmp_path_factory.mktemp("abo"))
    info = probe_local(module_dir, "abo_phenotype")
    return load_phenotype_definition("abo_phenotype", info).genes["ABO"]


ABO_261 = "9:133257521"   # rs8176719, T>TC (non-O insertion; GRCh38 is O)
ABO_796 = "9:133255935"   # rs8176746, G>T (B)
ABO_803 = "9:133255928"   # rs8176747, C>G (B)
ABO_1061 = "9:133255669"  # rs56392308, CG>C (A2), left-normalized


def _vcf(records: list[tuple[str, int, str, str, str]]) -> pl.LazyFrame:
    """A normalized-parquet-shaped frame from (chrom, start, ref, alt, GT) tuples."""
    rows = []
    for chrom, start, ref, alt, gt in records:
        pool = [ref] + alt.split(",")
        rows.append({"chrom": chrom, "start": start, "rsid": None, "ref": ref, "alt": alt, "filter": "PASS",
                     "GT": gt, "genotype": sorted(pool[int(i)] for i in gt.replace("|", "/").split("/"))})
    return pl.DataFrame(rows, schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)}).lazy()


def _wgs(vcf: pl.LazyFrame) -> RestorationContext:
    base = build_restoration_context(vcf, 10_000)
    return RestorationContext(called_sites=base.called_sites, mode=base.mode, scope=CallsetScope.WGS,
                              scope_reason="forced for this test", max_flank_bp=10_000)


def _respelled(gene_def: GeneDefinition, old_key: str, new_key: str, ref: str, alt: str) -> GeneDefinition:
    """The same module with one site authored at a different anchor (another source's spelling)."""
    old_meta = gene_def.site_meta[old_key]
    site_meta = {(new_key if k == old_key else k): v for k, v in gene_def.site_meta.items()}
    site_meta[new_key] = {**old_meta, "ref": ref, "alleles": {ref, alt}}
    haps = {
        name: {(new_key if k == old_key else k): (alt if a != old_meta["ref"] else ref) if k == old_key else a
               for k, a in alleles.items()}
        for name, alleles in gene_def.haplotype_alleles.items()
    }
    return gene_def.model_copy(update={"site_meta": site_meta, "haplotype_alleles": haps})


class TestIndelSpellings:
    """One indel, two spellings: the caller must reach the same haplotype either way."""

    # B/O1: het at 261 (one insertion), het at both B markers. The other three sites are covered
    # hom-ref by restoration (calls within the flank make the whole region reachable).
    B_O1 = [("9", 133255928, "C", "G", "0/1"), ("9", 133255935, "G", "T", "0/1")]

    def test_the_dragen_spelling_matches_by_position(self, abo_def: GeneDefinition) -> None:
        vcf = _vcf(self.B_O1 + [("9", 133257521, "T", "TC", "0/1")])
        evidence = gather_site_evidence(vcf, abo_def, _wgs(vcf))
        site = next(e for e in evidence if f"{e.chrom}:{e.start}" == ABO_261)
        assert (site.matched_by, site.observed) == ("position", ["T", "TC"])
        call = call_gene("abo_phenotype", abo_def, evidence)
        assert (call.status, call.phenotype) == ("called", "Blood group B (III)")
        assert {(c.haplotype_a, c.haplotype_b) for c in call.candidates} == {("B", "O1")}

    def test_the_ensembl_spelling_in_the_callset_matches_through_the_window(self, abo_def) -> None:
        vcf = _vcf(self.B_O1 + [("9", 133257520, "G", "GC", "0/1")])
        evidence = gather_site_evidence(vcf, abo_def, _wgs(vcf))
        site = next(e for e in evidence if f"{e.chrom}:{e.start}" == ABO_261)
        assert site.matched_by == "indel_window"
        # Rewritten into the module's own spelling before any comparison.
        assert site.observed == ["T", "TC"]
        assert call_gene("abo_phenotype", abo_def, evidence).phenotype == "Blood group B (III)"

    def test_a_module_authored_in_the_ensembl_spelling_matches_a_dragen_callset(self, abo_def) -> None:
        ensembl_def = _respelled(abo_def, ABO_261, "9:133257520", "G", "GC")
        vcf = _vcf(self.B_O1 + [("9", 133257521, "T", "TC", "0/1")])
        evidence = gather_site_evidence(vcf, ensembl_def, _wgs(vcf))
        site = next(e for e in evidence if e.start == 133257520)
        assert (site.matched_by, site.observed) == ("indel_window", ["G", "GC"])
        assert call_gene("abo_phenotype", ensembl_def, evidence).phenotype == "Blood group B (III)"

    def test_the_a2_deletion_in_a_homopolymer_matches_in_either_spelling(self, abo_def) -> None:
        # A2/O1: het insertion at 261, het A2 markers at 467 and 1061 (the latter in Ensembl's spelling).
        vcf = _vcf([("9", 133257521, "T", "TC", "0/1"), ("9", 133256264, "G", "A", "0/1"),
                    ("9", 133255670, "GGG", "GG", "0/1")])
        evidence = gather_site_evidence(vcf, abo_def, _wgs(vcf))
        site = next(e for e in evidence if f"{e.chrom}:{e.start}" == ABO_1061)
        assert (site.matched_by, site.observed) == ("indel_window", ["C", "CG"])
        call = call_gene("abo_phenotype", abo_def, evidence)
        assert (call.status, call.phenotype) == ("called", "Blood group A (II)")
        assert {(c.haplotype_a, c.haplotype_b) for c in call.candidates} == {("A2", "O1")}

    def test_two_qualifying_records_in_the_window_is_a_refusal_not_a_pick(self, abo_def) -> None:
        vcf = _vcf(self.B_O1 + [("9", 133257520, "G", "GC", "0/1"), ("9", 133257525, "A", "AC", "1/1")])
        evidence = gather_site_evidence(vcf, abo_def, _wgs(vcf))
        site = next(e for e in evidence if f"{e.chrom}:{e.start}" == ABO_261)
        assert site.matched_by is None
        # Never restored to hom-ref: an insertion of this shape is demonstrably in the callset.
        assert site.evidence == "no_call"

    def test_a_snv_sharing_the_anchor_does_not_stand_in_for_the_indel(self, abo_def) -> None:
        """A record at 133257521 with the right ref but an unrelated ALT is not the insertion."""
        vcf = _vcf(self.B_O1 + [("9", 133257521, "T", "TC", "0/1"), ("9", 133257521, "T", "G", "0/1")])
        evidence = gather_site_evidence(vcf, abo_def, _wgs(vcf))
        site = next(e for e in evidence if f"{e.chrom}:{e.start}" == ABO_261)
        assert site.observed == ["T", "TC"]

    def test_o_o_needs_restoration_and_is_not_assessable_without_it(self, abo_def) -> None:
        """GRCh38 is O, so an O1/O1 sample has *no record* at any ABO site in a variant-only VCF."""
        vcf = _vcf([("9", 133256000, "A", "G", "0/1")])  # an unrelated call nearby
        on_wgs = call_gene("abo_phenotype", abo_def, gather_site_evidence(vcf, abo_def, _wgs(vcf)))
        assert (on_wgs.status, on_wgs.phenotype) == ("called", "Blood group O (I)")
        base = build_restoration_context(vcf, 10_000)
        exome = RestorationContext(called_sites=base.called_sites, mode=base.mode,
                                   scope=CallsetScope.TARGETED, scope_reason="forced", max_flank_bp=10_000)
        on_exome = call_gene("abo_phenotype", abo_def, gather_site_evidence(vcf, abo_def, exome))
        assert on_exome.status == "not_assessable"


class TestRestorationReachesAReferenceCall:
    """A WGS variant-only callset with no record at either site, but coverage nearby → e3/e3."""

    def _wgs_ctx(self, vcf: pl.LazyFrame) -> RestorationContext:
        base = build_restoration_context(vcf, 10_000)
        return RestorationContext(
            called_sites=base.called_sites, mode=base.mode, scope=CallsetScope.WGS,
            scope_reason="forced for this test", max_flank_bp=10_000,
        )

    def test_absent_apoe_sites_restore_to_e3_e3(self, tmp_path: Path) -> None:
        module_dir = compile_fixture("apoe_epsilon", tmp_path / "apoe")
        info = probe_local(module_dir, "apoe_epsilon")
        # A callset that carries neither APOE site but has calls 500 bp away on chr19.
        vcf = pl.DataFrame(
            {
                "chrom": ["19", "19"],
                "start": [44908184, 44909322],
                "rsid": [None, None],
                "ref": ["A", "A"],
                "alt": ["G", "G"],
                "filter": ["PASS", "PASS"],
                "GT": ["0/1", "0/1"],
                "genotype": [["A", "G"], ["A", "G"]],
            },
            schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)},
        ).lazy()
        ctx = self._wgs_ctx(vcf)
        out, n_called = call_phenotype_module(
            vcf, "apoe_epsilon", info, ctx, tmp_path / "out" / "apoe_epsilon_phenotypes.parquet"
        )
        df = pl.read_parquet(out)
        row = df.filter(pl.col("gene") == "APOE").to_dicts()[0]
        assert row["status"] == "called"
        assert row["phenotype"] == "APOE ε3/ε3"
        assert {s["evidence"] for s in row["sites"]} == {"restored_hom_ref"}
        assert n_called == 1

    def test_a_disabled_callset_restores_nothing_and_is_not_assessable(self, tmp_path: Path) -> None:
        """An exome (restoration off) with no APOE records must not become e3/e3."""
        module_dir = compile_fixture("apoe_epsilon", tmp_path / "apoe")
        info = probe_local(module_dir, "apoe_epsilon")
        vcf = pl.DataFrame(
            {"chrom": ["19"], "start": [44908184], "rsid": [None], "ref": ["A"], "alt": ["G"],
             "filter": ["PASS"], "GT": ["0/1"], "genotype": [["A", "G"]]},
            schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)},
        ).lazy()
        base = build_restoration_context(vcf, 10_000)
        disabled = RestorationContext(
            called_sites=base.called_sites, mode=base.mode, scope=CallsetScope.TARGETED,
            scope_reason="forced targeted", max_flank_bp=10_000,
        )
        assert not disabled.enabled
        out, _ = call_phenotype_module(
            vcf, "apoe_epsilon", info, disabled, tmp_path / "out" / "apoe_epsilon_phenotypes.parquet"
        )
        row = pl.read_parquet(out).filter(pl.col("gene") == "APOE").to_dicts()[0]
        assert row["status"] == "not_assessable"
        assert {s["evidence"] for s in row["sites"]} == {"no_call"}


class TestParquetContract:
    """The nested-column schema must survive a mixed-status module and an empty one."""

    def _call(self, gene: str, status: str, candidates: list[Candidate]) -> PhenotypeCall:
        return PhenotypeCall(
            module="m", gene=gene, status=status, phenotype=None, candidates=candidates,
            sites=[SiteEvidence(rsid="rs1", chrom="1", start=1, ref="A", observed=None,
                                evidence="no_call", matched_by=None, restored_flank_bp=None)],
            phase_would_decide=False, alleles_considered=["x"], alleles_not_assessable=[],
            unpaired_haplotypes=[], drug_rows=[], compiler_warnings=[],
        )

    def test_a_called_gene_beside_a_no_match_gene_round_trips(self, tmp_path: Path) -> None:
        """The case that breaks row-inferred schemas: empty `candidates` beside populated ones."""
        called = self._call(
            "G1", "called",
            [Candidate(haplotype_a="a", haplotype_b="b", phenotype="P", conclusion="c",
                       direction="risk", clin_sig=None)],
        )
        no_match = self._call("G2", "no_match", [])
        out = tmp_path / "m_phenotypes.parquet"
        _write_calls([called, no_match], out)
        df = pl.read_parquet(out)
        assert df.height == 2
        assert df.schema["candidates"] == PHENOTYPE_CALL_SCHEMA["candidates"]
        assert df.schema["sites"] == PHENOTYPE_CALL_SCHEMA["sites"]

    def test_an_empty_module_writes_typed_empty_columns(self, tmp_path: Path) -> None:
        out = tmp_path / "empty_phenotypes.parquet"
        _write_calls([], out)
        df = pl.read_parquet(out)
        assert df.height == 0
        assert set(df.columns) == set(PHENOTYPE_CALL_SCHEMA)


class TestEngineDispatch:
    """The engine routes a phenotype module to the caller and records it apart from variant totals."""

    def test_a_phenotype_module_writes_a_phenotypes_parquet_and_manifest_entry(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        import logging

        from just_dna_pipelines.annotation import hf_logic, hf_modules
        from just_dna_pipelines.annotation.configs import HfModuleAnnotationConfig

        module_dir = compile_fixture("apoe_epsilon", tmp_path / "apoe_mod")
        info = probe_local(module_dir, "apoe_epsilon")

        # Inject the compiled module into discovery so the engine treats it as a first-class module,
        # without registering it on the machine.
        monkeypatch.setitem(hf_logic.MODULE_INFOS, "apoe_epsilon", info)
        monkeypatch.setattr(
            hf_modules, "DISCOVERED_MODULES", [*hf_modules.DISCOVERED_MODULES, "apoe_epsilon"]
        )

        # A tiny callset carrying both APOE sites het → called ε2/ε4 (restoration is off on a frame
        # this small, but the sites are present so it is not needed).
        normalized = tmp_path / "sample.parquet"
        pl.DataFrame(
            {
                "chrom": ["19", "19"],
                "start": [44908684, 44908822],
                "rsid": [None, None],
                "ref": ["T", "C"],
                "alt": ["C", "T"],
                "filter": ["PASS", "PASS"],
                "GT": ["0/1", "0/1"],
                "genotype": [["C", "T"], ["C", "T"]],
            },
            schema_overrides={"start": pl.UInt32, "genotype": pl.List(pl.String)},
        ).write_parquet(normalized)

        out_dir = tmp_path / "modules"
        config = HfModuleAnnotationConfig(
            vcf_path=str(normalized),
            user_name="t",
            modules=["apoe_epsilon"],
            output_dir=str(out_dir),
        )
        manifest, _ = hf_logic.annotate_vcf_with_all_modules(
            logging.getLogger("t"), normalized, config, "t", "sample", normalized
        )

        assert (out_dir / "apoe_epsilon_phenotypes.parquet").exists()
        assert not (out_dir / "apoe_epsilon_weights.parquet").exists()
        entry = next(m for m in manifest.modules if m.module == "apoe_epsilon")
        assert entry.kind == "phenotype"
        assert entry.phenotypes_path is not None
        assert manifest.phenotype_calls["apoe_epsilon"].get("called") == 1
        assert manifest.total_phenotypes_called == 1
        # A phenotype call is never folded into the variant totals.
        assert manifest.total_variants_annotated == 0
        assert manifest.total_variants_restored == 0


@pytest.mark.integration
class TestRealSample:
    """Anton is het at both APOE sites (0/1, no rsIDs), so this matches by position → e2/e4."""

    def test_apoe_on_anton_is_e2_e4(self, tmp_path: Path) -> None:
        from just_dna_pipelines.annotation.hf_logic import _normalize_vcf_contigs
        from just_dna_pipelines.annotation.resources import get_user_output_dir
        from just_dna_pipelines.runtime import load_env

        load_env()
        normalized = get_user_output_dir() / "anonymous/antonkulaga/user_vcf_normalized.parquet"
        if not normalized.exists():
            pytest.skip("antonkulaga sample not present on this machine")
        module_dir = compile_fixture("apoe_epsilon", tmp_path / "apoe")
        info = probe_local(module_dir, "apoe_epsilon")
        vcf = _normalize_vcf_contigs(pl.scan_parquet(normalized))
        ctx = build_restoration_context(vcf, 10_000)
        out, _ = call_phenotype_module(
            vcf, "apoe_epsilon", info, ctx, tmp_path / "out" / "apoe_epsilon_phenotypes.parquet"
        )
        row = pl.read_parquet(out).filter(pl.col("gene") == "APOE").to_dicts()[0]
        assert row["status"] == "called"
        assert row["phenotype"] == "APOE ε2/ε4"
        assert {s["matched_by"] for s in row["sites"]} == {"position"}

    @pytest.mark.parametrize(
        ("module", "gene", "phenotype", "pairs"),
        [
            # Het at 261 (one insertion) and at both B markers, unphased: only B/O1 explains it among
            # the five defined alleles. Checked against his raw VCF records at the six sites.
            ("abo_phenotype", "ABO", "Blood group B (III)", {("B", "O1")}),
            # Het for the se428 null at rs601338: one functional copy, and secretion is dominant.
            ("fut2_secretor", "FUT2", "Secretor", {("Se", "se428")}),
        ],
    )
    def test_the_pilots_on_anton(self, module: str, gene: str, phenotype: str, pairs: set, tmp_path: Path) -> None:
        from just_dna_pipelines.annotation.hf_logic import _normalize_vcf_contigs
        from just_dna_pipelines.annotation.resources import get_user_output_dir
        from just_dna_pipelines.runtime import load_env

        load_env()
        normalized = get_user_output_dir() / "anonymous/antonkulaga/user_vcf_normalized.parquet"
        if not normalized.exists():
            pytest.skip("antonkulaga sample not present on this machine")
        info = probe_local(compile_fixture(module, tmp_path / module), module)
        vcf = _normalize_vcf_contigs(pl.scan_parquet(normalized))
        out, _ = call_phenotype_module(
            vcf, module, info, build_restoration_context(vcf, 10_000), tmp_path / f"{module}_phenotypes.parquet"
        )
        row = pl.read_parquet(out).filter(pl.col("gene") == gene).to_dicts()[0]
        assert (row["status"], row["phenotype"]) == ("called", phenotype)
        assert {(c["haplotype_a"], c["haplotype_b"]) for c in row["candidates"]} == pairs


# ---------------------------------------------------------------------------------------------
# Deletion alleles read from coverage (RHD: RhD-negative is a whole-gene deletion no small-variant
# caller writes down, so the only evidence is where reads were and were not placed).
# ---------------------------------------------------------------------------------------------

RHD_SPAN = (25284732, 25352894)  # rs1132760 + <DEL:68163>, as antonkulaga/blood_groups authors it


@pytest.fixture(scope="module")
def rhd_def(tmp_path_factory) -> GeneDefinition:
    module_dir = compile_fixture("rhd_deletion", tmp_path_factory.mktemp("rhd"))
    info = probe_local(module_dir, "rhd_deletion")
    return load_phenotype_definition("rhd_deletion", info).genes["RHD"]


def _genome_ctx(positions: list[int], mask: list[tuple[int, int]] | None = None,
                scope: "CallsetScope" = CallsetScope.WGS) -> RestorationContext:
    """A whole-genome context over chr1 calls at `positions`, with an optional chr1 mask."""
    from just_prs.prs import GenotypeInputMode

    called = pl.DataFrame({"chrom": ["1"] * len(positions), "start": sorted(positions)},
                          schema={"chrom": pl.String, "start": pl.UInt32})
    regions = None
    if mask is not None:
        regions = pl.DataFrame({"chrom": ["1"] * len(mask), "region_start": [m[0] for m in mask],
                                "region_end": [m[1] for m in mask]},
                               schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})
    return RestorationContext(called_sites=called, mode=GenotypeInputMode.VARIANT_ONLY, scope=scope,
                              scope_reason="forced", max_flank_bp=10_000, hard_regions=regions,
                              hard_regions_reason="test mask")


def _around_span(step: int = 5_000) -> list[int]:
    """Calls every `step` bp from 30 kb before the span to 30 kb after it."""
    return list(range(RHD_SPAN[0] - 30_000, RHD_SPAN[1] + 30_000, step))


class TestDeletionAlleleFromCoverage:
    def test_calls_across_the_span_mean_a_copy_is_present(self, rhd_def) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import gather_structural_evidence

        ctx = _genome_ctx(_around_span(), mask=[(0, 1)])
        [item] = gather_structural_evidence(rhd_def, ctx)
        assert item.reading == "copy_present"
        call = call_gene("rhd_deletion", rhd_def, _evidence(rhd_def, {}), [item])
        assert (call.status, call.phenotype) == ("called", "RhD positive")
        pairs = {(c.haplotype_a, c.haplotype_b): c.not_assessable for c in call.candidates}
        # Homozygous deletion excluded; one deleted copy cannot be told from none, and says so.
        assert pairs == {("RHD", "RHD"): False, ("RHD", "RHD_deletion"): True}

    def test_a_long_hole_inside_a_covered_span_is_left_unsettled(self, rhd_def) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import gather_structural_evidence

        # Anton's shape: calls only in the last part of the span, a 50 kb hole before it.
        calls = [p for p in _around_span(2_000) if not (RHD_SPAN[0] <= p <= RHD_SPAN[0] + 50_000)]
        [item] = gather_structural_evidence(rhd_def, _genome_ctx(calls, mask=[(0, 1)]))
        assert item.reading is None
        assert item.largest_gap_bp > 10_000
        assert "has no calls although the rest does" in item.reason
        call = call_gene("rhd_deletion", rhd_def, _evidence(rhd_def, {}), [item])
        assert call.status == "not_assessable"

    def test_an_empty_span_flanked_by_calls_reads_as_both_copies_deleted(self, rhd_def) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import gather_structural_evidence

        calls = [p for p in _around_span() if not (RHD_SPAN[0] <= p <= RHD_SPAN[1])]
        [item] = gather_structural_evidence(rhd_def, _genome_ctx(calls, mask=[(0, 1)]))
        assert item.reading == "both_deleted"
        call = call_gene("rhd_deletion", rhd_def, _evidence(rhd_def, {}), [item])
        assert (call.status, call.phenotype) == ("called", "RhD negative")
        assert [(c.haplotype_a, c.haplotype_b, c.not_assessable) for c in call.candidates] == [
            ("RHD_deletion", "RHD_deletion", False)
        ]

    @pytest.mark.parametrize("length", [1, 10, 10_000])
    def test_a_short_empty_span_is_never_read_as_deleted(self, rhd_def, length: int) -> None:
        """Statin 0.3.0's CYP2C9 *6 is a one-base `<DEL:1>`: no entry there is the ordinary case."""
        from just_dna_pipelines.annotation.phenotype_caller import gather_structural_evidence

        span = dict(rhd_def.deletion_spans["RHD_deletion"])
        span["end"] = span["start"] + length - 1
        short = rhd_def.model_copy(update={"deletion_spans": {"RHD_deletion": span}})
        calls = [p for p in _around_span(1_000) if not (span["start"] <= p <= span["end"])]
        [item] = gather_structural_evidence(short, _genome_ctx(calls, mask=[(0, 1)]))
        assert item.calls_in_span == 0
        assert item.reading is None
        assert f"only {length:,} bp long" in item.reason
        # No pair is ruled out by the absence: the gene's other pairs stay, the deletion unconfirmed.
        call = call_gene("rhd_deletion", short, _evidence(short, {}), [item])
        pairs = {(c.haplotype_a, c.haplotype_b): c.not_assessable for c in call.candidates}
        assert pairs[("RHD", "RHD")] is False
        assert pairs[("RHD_deletion", "RHD_deletion")] is True

    def test_a_span_just_over_the_flank_is_still_read(self, rhd_def) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import gather_structural_evidence

        span = dict(rhd_def.deletion_spans["RHD_deletion"])
        span["end"] = span["start"] + 10_000
        longer = rhd_def.model_copy(update={"deletion_spans": {"RHD_deletion": span}})
        calls = [p for p in _around_span(1_000) if not (span["start"] <= p <= span["end"])]
        [item] = gather_structural_evidence(longer, _genome_ctx(calls, mask=[(0, 1)]))
        assert item.reading == "both_deleted"

    def test_an_empty_span_in_a_hard_region_is_not_read_as_deleted(self, rhd_def) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import gather_structural_evidence

        calls = [p for p in _around_span() if not (RHD_SPAN[0] <= p <= RHD_SPAN[1])]
        mask = [(RHD_SPAN[0] - 1, RHD_SPAN[1])]  # the whole span is duplicated sequence
        [item] = gather_structural_evidence(rhd_def, _genome_ctx(calls, mask=mask))
        assert item.reading is None
        assert item.hard_region_fraction == pytest.approx(1.0)

    def test_nothing_is_read_off_a_callset_that_is_not_a_genome(self, rhd_def) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import gather_structural_evidence

        ctx = _genome_ctx(_around_span(), mask=[(0, 1)], scope=CallsetScope.TARGETED)
        [item] = gather_structural_evidence(rhd_def, ctx)
        assert item.reading is None

    def test_one_deleted_copy_reads_as_a_homozygote_at_its_site(self, rhd_def) -> None:
        """A hemizygous site is written T/T by a diploid caller, so RHD/RHD_deletion must stay
        consistent with it; only the homozygous deletion is contradicted by any call at all."""
        call = call_gene("rhd_deletion", rhd_def, _evidence(rhd_def, {"1:25284731": ["T", "T"]}))
        pairs = {(c.haplotype_a, c.haplotype_b) for c in call.candidates}
        assert pairs == {("RHD", "RHD"), ("RHD", "RHD_deletion")}


@pytest.mark.integration
class TestDeletionAlleleOnRealGenomes:
    """RHD sits inside GIAB's segdup mask, so rs1132760 is never restored; coverage decides."""

    @pytest.mark.parametrize(("sample", "status", "reading"), [
        # 51.6 kb of the authored span without a call: not settled, never "positive".
        ("antonkulaga", "not_assessable", None),
        ("newton_winter", "called", "copy_present"),
    ])
    def test_rhd(self, sample: str, status: str, reading, tmp_path: Path) -> None:
        from just_dna_pipelines.annotation.hf_logic import _normalize_vcf_contigs
        from just_dna_pipelines.annotation.resources import get_user_output_dir
        from just_dna_pipelines.runtime import load_env

        load_env()
        normalized = get_user_output_dir() / f"anonymous/{sample}/user_vcf_normalized.parquet"
        if not normalized.exists():
            pytest.skip(f"{sample} not present on this machine")
        info = probe_local(compile_fixture("rhd_deletion", tmp_path / "rhd"), "rhd_deletion")
        vcf = _normalize_vcf_contigs(pl.scan_parquet(normalized))
        ctx = build_restoration_context(vcf, 10_000)
        if ctx.hard_regions is None:
            pytest.skip(f"hard-region mask unavailable: {ctx.hard_regions_reason}")
        out, _ = call_phenotype_module(vcf, "rhd_deletion", info, ctx, tmp_path / "rhd.parquet")
        row = pl.read_parquet(out).to_dicts()[0]
        assert row["status"] == status
        assert row["structural_evidence"][0]["reading"] == reading
        assert row["sites"][0]["evidence"] == "no_call"  # in the mask: never restored
        if status == "called":
            assert row["phenotype"] == "RhD positive"


# --- An unread site the module requires is never a wildcard (issue 48; the model reviewer, 2026-12-20) ----------

_S1, _S2, _S3, _S4, _S5 = "10:1", "10:2", "10:3", "10:4", "10:5"


def _cyp_panel(requires_callable: bool | None = True) -> GeneDefinition:
    """The reviewer's control 1, shaped: *1 needs G at S1 (rs3758581) and the panel lists six pairs only, so
    with S1 unread exactly one listed pair fits, which says nothing about S1."""
    refs = {_S1: "A", _S2: "G", _S3: "C", _S4: "G", _S5: "A"}
    alts = {_S1: "G", _S2: "A", _S3: "T", _S4: "A"}
    rsids = {_S1: "rs3758581", _S2: "rs4244285", _S3: "rs12248560", _S4: "rs4986893", _S5: "rs28399504"}
    # As the curated panel defines them: *2 rests on rs4244285 alone, every other version needs G at rs3758581.
    haplotypes = {"*1": {_S1: "G"}, "*2": {_S2: "A"}, "*17": {_S1: "G", _S3: "T"},
                  "*3": {_S1: "G", _S4: "A"}, "*38": {}}
    meta = {k: {"rsid": rsids[k], "ref": refs[k], "requires_callable": requires_callable,
                "alleles": {refs[k], *([alts[k]] if k in alts else [])}} for k in refs}
    def row(a, b, label, drug=None):
        return {"haplotype_a": a, "haplotype_b": b, "phenotype": label, "conclusion": f"{label}.", "direction": None,
                "clin_sig": None, "drug": drug, "response": "use another drug" if drug else None,
                "clinical_context": "ACS" if drug else None}
    diplotypes = [row("*1", "*1", "Normal Metabolizer", "clopidogrel"), row("*1", "*2", "Intermediate Metabolizer", "clopidogrel"),
                  row("*2", "*2", "Poor Metabolizer", "clopidogrel"), row("*1", "*17", "Rapid Metabolizer"),
                  row("*1", "*3", "Intermediate Metabolizer", "clopidogrel"),
                  row("*17", "*2", "Intermediate Metabolizer", "clopidogrel")]
    return GeneDefinition(gene="CYP2C19", haplotype_alleles=haplotypes, site_meta=meta, diplotypes=diplotypes,
                          structural_alleles=set())


_CONTROL_1 = {_S2: ["A", "G"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}


def test_an_unread_required_site_that_would_change_the_answer_withholds_the_call() -> None:
    gene = _cyp_panel()
    call = call_gene("drug_response", gene, _evidence(gene, _CONTROL_1))
    assert call.status == "not_assessable" and call.phenotype is None
    assert call.candidates == [] and call.drug_rows == []
    assert call.undecided_sites == ["rs3758581"]
    # The partial evidence stays: every read site as it was, the unread one as no_call.
    by_rsid = {s.rsid: s for s in call.sites}
    assert by_rsid["rs4244285"].observed == ["A", "G"] and by_rsid["rs3758581"].evidence == "no_call"


@pytest.mark.parametrize(("s1", "status", "label"), [
    (["A", "G"], "called", "Intermediate Metabolizer"),   # the positive control: *1's G and *2's A, all five read
    (["A", "A"], "no_match", None),
    (["G", "G"], "no_match", None),                      # the panel's *2 carries A there, so G/G fits no pair
], ids=["read-supports", "read-contradicts", "read-both-g"])
def test_once_the_required_site_is_read_the_call_follows_it(s1, status, label) -> None:
    gene = _cyp_panel()
    call = call_gene("drug_response", gene, _evidence(gene, {**_CONTROL_1, _S1: s1}))
    assert (call.status, call.phenotype) == (status, label) and call.undecided_sites == []
    assert bool(call.drug_rows) is (status == "called")


@pytest.mark.parametrize("flag", [False, None], ids=["not-required", "unstated"])
def test_a_site_the_module_does_not_require_stays_a_wildcard(flag) -> None:
    gene = _cyp_panel(requires_callable=flag)
    call = call_gene("drug_response", gene, _evidence(gene, _CONTROL_1))
    assert call.status == "called" and call.phenotype == "Intermediate Metabolizer" and call.undecided_sites == []


def test_an_unread_required_site_that_decides_nothing_keeps_the_call() -> None:
    """S5 carries one allele in every haplotype: whatever the file would say there, the answer is the same."""
    gene = _cyp_panel()
    call = call_gene("drug_response", gene, _evidence(gene, {_S1: ["A", "G"], _S2: ["A", "G"], _S3: ["C", "C"],
                                                             _S4: ["G", "G"]}))
    assert call.status == "called" and call.undecided_sites == []


def test_the_withheld_call_round_trips_through_the_parquet(tmp_path) -> None:
    gene = _cyp_panel()
    path = tmp_path / "drug_response_phenotypes.parquet"
    _write_calls([call_gene("drug_response", gene, _evidence(gene, _CONTROL_1))], path)
    row = pl.read_parquet(path).row(0, named=True)
    assert row["status"] == "not_assessable" and row["undecided_sites"] == ["rs3758581"] and row["drug_rows"] == []


def test_the_withheld_call_renders_with_no_pair_label_or_drug_and_names_the_site(tmp_path) -> None:
    """Through the report's own reader and template: the unread site is named, and nothing personal is shown."""
    gene = _cyp_panel()
    _write_calls([call_gene("drug_response", gene, _evidence(gene, _CONTROL_1))],
                 tmp_path / "drug_response_phenotypes.parquet")
    manifest = SimpleNamespace(modules=[SimpleNamespace(module="drug_response", kind="phenotype", phenotypes_path=None)])
    mods = report_logic.build_phenotype_report_data(manifest, tmp_path, {})
    assert mods[0]["genes"][0]["undecided_sites"] == ["rs3758581"]
    html = report_logic.report_environment().get_template("longevity_report.html.j2").render(
        report_title="t", report_description="d", preview_row_limit=10, user_name="t", sample_name="s",
        longevity=None, other_modules=[], pgx_modules=[], phenotype_modules=mods, credits=[],
        module_provenance=[], module_exclusions=[], module_display_names={})
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "Your file has no clear reading at rs3758581" in text and "No pair of gene versions is shown" in text
    for withheld in ("Intermediate Metabolizer", "clopidogrel", "*1/*2", "*1 / *2"):
        assert withheld not in text
    # No possible result is listed, so the fold that would introduce them is not shown at all (the reviewer, 2026-12-20).
    assert "only one of them is" not in text


def test_two_star2_markers_with_the_required_site_unread_are_withheld_while_the_panel_disagrees_over_it() -> None:
    """The reviewer's boundary (2026-12-20): rs4244285 A/A with rs3758581 unread. Two *2 markers are evidence about *2,
    not certainty about the panel: filled A/A the panel gives *2/*2, filled A/G or G/G it lists no pair, so the call is
    withheld. Once the panel's own pairs agree over the site (curation's spelling of *1), the same rule calls it."""
    gene = _cyp_panel()
    two_markers = {**_CONTROL_1, _S2: ["A", "A"]}
    withheld = call_gene("drug_response", gene, _evidence(gene, two_markers))
    assert withheld.status == "not_assessable" and withheld.undecided_sites == ["rs3758581"] and not withheld.drug_rows
    read = call_gene("drug_response", gene, _evidence(gene, {**two_markers, _S1: ["A", "A"]}))
    assert read.status == "called" and read.phenotype == "Poor Metabolizer"


def test_a_withheld_call_states_the_changes_read_and_names_a_version_only_from_a_change_of_its_own(tmp_path) -> None:
    """Issue 49: rs12248560 unread, rs3758581 A/G and rs4244285 A/G read. *1/*2 and *17/*2 both fit, so the G read
    at rs3758581 (carried by *1, *17 and *3) proves no version; rs4244285's A belongs to *2 alone. REQUIREMENTS
    decision 4: what is proved is reported apart from what is not."""
    gene = _cyp_panel()
    partial = {_S1: ["A", "G"], _S2: ["A", "G"], _S4: ["G", "G"], _S5: ["A", "A"]}
    call = call_gene("drug_response", gene, _evidence(gene, partial))
    assert call.status == "not_assessable" and call.undecided_sites == ["rs12248560"] and not call.drug_rows
    assert call.markers_seen == ["rs3758581 G on 1 copy, carried by *1, *17 and *3", "rs4244285 A on 1 copy, which marks *2"]
    # Both completions that fit name different pairs, which is why nothing is called.
    for s3, pair in ((["C", "C"], ("*1", "*2")), (["C", "T"], ("*17", "*2"))):
        filled = call_gene("drug_response", gene, _evidence(gene, {**partial, _S3: s3}))
        assert filled.status == "called" and {(c.haplotype_a, c.haplotype_b) for c in filled.candidates} == {pair}
    _write_calls([call], tmp_path / "drug_response_phenotypes.parquet")
    manifest = SimpleNamespace(modules=[SimpleNamespace(module="drug_response", kind="phenotype", phenotypes_path=None)])
    mods = report_logic.build_phenotype_report_data(manifest, tmp_path, {})
    html = report_logic.report_environment().get_template("longevity_report.html.j2").render(
        report_title="t", report_description="d", preview_row_limit=10, user_name="t", sample_name="s",
        longevity=None, other_modules=[], pgx_modules=[], phenotype_modules=mods, credits=[],
        module_provenance=[], module_exclusions=[], module_display_names={})
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
    assert "rs4244285 A on 1 copy, which marks *2" in text and "carried by *1, *17 and *3" in text
    assert "which marks *1" not in text and "proves" not in text and "Intermediate Metabolizer" not in text


def _render_calls(tmp_path, calls, person: str | None = None) -> str:
    _write_calls(calls, tmp_path / "drug_response_phenotypes.parquet")
    manifest = SimpleNamespace(modules=[SimpleNamespace(module="drug_response", kind="phenotype", phenotypes_path=None)])
    mods = report_logic.build_phenotype_report_data(manifest, tmp_path, {})
    if person:                                                       # as a comparison labels each person's block
        mods = [{**m, "person_label": person, "person_slot": 0} for m in mods]
    html = report_logic.report_environment().get_template("longevity_report.html.j2").render(
        report_title="t", report_description="d", preview_row_limit=10, user_name="t", sample_name="s",
        longevity=None, other_modules=[], pgx_modules=[], phenotype_modules=mods, credits=[],
        module_provenance=[], module_exclusions=[], module_display_names={})
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def test_a_pair_with_no_change_of_its_own_leads_with_no_tested_change_found(tmp_path) -> None:
    """drug_response 0.1.0: *1 is marked only by a G every other version carries, so *1/*1 means none of the changes
    the panel tells versions apart by was found. It reads that way first; the CPIC term stays as the guideline's
    (the model reviewer, 2026-12-20). A pair carrying a change of its own keeps its label."""
    gene = _cyp_panel()
    ref_all = {_S1: ["G", "G"], _S2: ["G", "G"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}
    normal = call_gene("drug_response", gene, _evidence(gene, ref_all))
    assert normal.status == "called" and normal.phenotype == "Normal Metabolizer" and normal.tested_change_found is False
    het = call_gene("drug_response", gene, _evidence(gene, {**ref_all, _S1: ["A", "G"], _S2: ["A", "G"]}))
    assert het.tested_change_found is True
    text = _render_calls(tmp_path, [normal])
    assert text.index("No tested change found in CYP2C19") < text.index("Normal Metabolizer")
    assert "does not prove the gene is fully normal" in text and "The guideline's term for this result is Normal Metabolizer" in text
    assert "No tested change found" not in _render_calls(tmp_path, [het])
    # Every medicine result names the versions the panel knows, visibly: another one is read as a listed one (GeT-RM,
    # 2026-12-28: CYP2C19 *8/*17 came out as *1/*17). A trait pair is defined by the sites it reads and says nothing.
    said = f"only these versions of CYP2C19: {', '.join(report_logic.versions_known(list(gene.haplotype_alleles)))}. It cannot see any other version"
    for shown in (text, _render_calls(tmp_path, [het])):
        assert said in shown and shown.index(said) < shown.index("More details", shown.index(said))
    # A pair with no drug row (a trait pair, APOE e3/e3's shape) keeps its own label: the flag is not set.
    trait = gene.model_copy(update={"diplotypes": [{**d, "drug": None} for d in gene.diplotypes]})
    assert call_gene("drug_response", trait, _evidence(trait, ref_all)).tested_change_found is None
    assert "only these versions of" not in _render_calls(tmp_path, [call_gene("drug_response", trait, _evidence(trait, ref_all))])


def test_gene_versions_are_listed_in_number_order() -> None:
    versions_known = report_logic.versions_known
    assert versions_known(["*17", "*2", "*1", "*38", "*2"]) == ["*1", "*2", "*17", "*38"]
    assert versions_known(["ε4", "ε2", "ε3"]) == ["ε2", "ε3", "ε4"] and versions_known(None) == []


def test_a_result_partly_assumed_says_how_many_positions_and_counts_the_unread_one(tmp_path) -> None:
    """drug_response 0.1.3: a result resting on four assumed positions and one left open stood unmarked among the read
    ones, and the page counted four of the five (the module seat's reviewer, 2026-12-25)."""
    gene = _cyp_panel(requires_callable=False)
    sites = _evidence(gene, {_S1: ["G", "G"], _S2: "restored", _S3: ["C", "T"], _S4: "restored", _S5: "restored"})
    sites = [s if s.rsid != "rs28399504" else s.model_copy(update={
        "observed": None, "evidence": "no_call", "restored_flank_bp": None, "unread_reason": "hard_region"}) for s in sites]
    call = call_gene("drug_response", gene, sites)
    assert call.status == "called"
    text = _render_calls(tmp_path, [call])
    assert "partly inferred: 2 of 5 positions assumed" in text
    assert "gives no clear reading at 3 of the 5 positions" in text and "1 of them is left open" in text
    assert "hard for any test to read" in text and "either the module requires proof" not in text


@pytest.mark.parametrize(("reason", "said"), [
    ("quality_filtered", "not clear enough to pass the quality filter"), ("hard_region", "hard for any test to read"),
    ("requires_callable", "asks for proof"), ("no_nearby_call", "no DNA close enough"),
    ("restoration_off", "with this kind of file"), (None, "did not record why")])
def test_an_unread_position_says_its_own_reason(tmp_path, reason, said) -> None:
    gene = _cyp_panel()
    sites = [s.model_copy(update={"unread_reason": reason}) if s.evidence == "no_call" else s
             for s in _evidence(gene, _CONTROL_1)]
    assert said in _render_calls(tmp_path, [call_gene("drug_response", gene, sites)])


def test_the_reason_a_position_was_not_assumed_is_the_gate_that_withheld_it() -> None:
    from just_dna_pipelines.annotation.phenotype_caller import _unread_reasons

    sites = pl.DataFrame({"_key": ["weak", "masked", "far"], "chrom": ["1"] * 3, "start": [100, 200, 900_000],
                          "requires_callable": [True, True, True]}, schema_overrides={"start": pl.UInt32})
    context = _genome_ctx([150], mask=[(190, 210)])
    context = dataclasses.replace(context, filtered_out_sites=pl.DataFrame(
        {"chrom": ["1"], "start": [100]}, schema_overrides={"start": pl.UInt32}))
    assert _unread_reasons(sites, context) == {"weak": "quality_filtered", "masked": "hard_region", "far": "no_nearby_call"}
    assert set(_unread_reasons(sites, _genome_ctx([150])).values()) == {"requires_callable"}
    assert set(_unread_reasons(sites, _genome_ctx([150], scope=CallsetScope.TARGETED)).values()) == {"restoration_off"}


def test_a_possible_result_drops_the_panel_line_that_restates_its_heading() -> None:
    rows = [{"haplotype_a": "*1", "haplotype_b": "*1", "phenotype": "Normal Function", "not_assessable": False,
             "conclusion": "SLCO1B1 *1/*1: Normal Function"},
            {"haplotype_a": "*1", "haplotype_b": "*1", "phenotype": "Normal Function", "not_assessable": False,
             "conclusion": "Simvastatin is cleared as usual."}]
    assert report_logic.phenotype_readings(rows, "SLCO1B1")[0]["conclusions"] == ["Simvastatin is cleared as usual."]


def test_a_panel_line_written_in_the_other_pair_order_is_dropped_too() -> None:
    """statin 0.2.1: the panel wrote "SLCO1B1 *4/*37: Indeterminate" for the pair held as *37/*4."""
    rows = [{"haplotype_a": "*37", "haplotype_b": "*4", "phenotype": "Indeterminate", "not_assessable": False,
             "conclusion": "SLCO1B1 *4/*37: Indeterminate"},
            {"haplotype_a": "*37", "haplotype_b": "*4", "phenotype": "Indeterminate", "not_assessable": False,
             "conclusion": "For simvastatin the guideline gives no advice."}]
    assert report_logic.phenotype_readings(rows, "SLCO1B1")[0]["conclusions"] == ["For simvastatin the guideline gives no advice."]
    assert report_logic.called_conclusions(rows, "SLCO1B1") == ["For simvastatin the guideline gives no advice."]


def _with_registers(gene: GeneDefinition, pair: tuple[str, str], label: str | None, drug: bool) -> GeneDefinition:
    rows = []
    for d in gene.diplotypes:
        if (d["haplotype_a"], d["haplotype_b"]) == pair:
            d = {**d, "phenotype": label or d["phenotype"], "conclusion": f"CYP2C19 {pair[0]}/{pair[1]}: {label or d['phenotype']}",
                 "conclusion_lay": "LAY: your version pair is read, and what it means is explained in plain words.",
                 "conclusion_concise": "CONCISE: pair read", "drug": d["drug"] if drug else None}
        rows.append(d)
    return gene.model_copy(update={"diplotypes": rows})


def test_an_authored_lay_text_reaches_the_reader_on_a_drugless_indeterminate_pair(tmp_path) -> None:
    """Statin's CYP2C9 (the model reviewer, 2026-12-20): a drugless mapping with authored `conclusion_lay` and
    `conclusion_concise` showed neither; its detailed line only restated "gene pair: label"."""
    gene = _with_registers(_cyp_panel(), ("*1", "*2"), "Indeterminate", drug=False)
    read = {_S1: ["A", "G"], _S2: ["A", "G"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}
    call = call_gene("drug_response", gene, _evidence(gene, read))
    assert call.status == "called" and call.phenotype == "Indeterminate" and not call.drug_rows
    assert call.candidates[0].conclusion_lay.startswith("LAY:") and call.candidates[0].conclusion_concise == "CONCISE: pair read"
    text = _render_calls(tmp_path, [call])
    assert "LAY: your version pair is read" in text
    # The detailed source line is kept, in the technical fold, not as the visible conclusion.
    assert "The module's fuller text for this result, in the words of its source and written for prescribers: CYP2C19 *1/*2: Indeterminate" in text
    assert text.index("LAY:") < text.index("The module's fuller text for this result")
    # the caller's codes sit behind their own fold, never as the result's last line (the module seat, 2026-12-23)
    assert "Notes for the module's authors Caller status called" in text
    # the module's build codes are not this result's, and say nothing to a reader (the module seat, 2026-12-26)
    call.compiler_warnings = ["star_allele_undefined", "vrs_id_unverifiable"]
    coded = _render_calls(tmp_path, [call])
    assert "star_allele_undefined" not in coded and "Notes from the module's build" not in coded


def test_a_resolved_drug_table_prints_only_the_columns_some_row_fills(tmp_path) -> None:
    """Statin 0.3.0's SLCO1B1 (the module seat, 2026-12-23): "EXPECTED RESPONSE not stated / EVIDENCE not stated" on
    all five rows. A column no row fills is not printed; one some row fills keeps "not stated" on the others."""
    gene = _with_registers(_cyp_panel(), ("*1", "*2"), None, drug=True)
    read = {_S1: ["A", "G"], _S2: ["A", "G"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}
    call = call_gene("drug_response", gene, _evidence(gene, read))
    assert call.status == "called" and call.drug_rows
    full = _render_calls(tmp_path, [call])
    filled = {"Expected response": any(d.response for d in call.drug_rows), "Evidence": any(d.evidence_level for d in call.drug_rows),
              "Strength of the guideline's recommendation": any(d.recommendation_strength for d in call.drug_rows)}
    for heading, shown in filled.items():
        assert (f" {heading} " in full) is shown, heading
    bare = call.model_copy(update={"drug_rows": [d.model_copy(update={"response": None, "evidence_level": None,
                                                                    "recommendation_strength": None, "concise": None}) for d in call.drug_rows]})
    text = _render_calls(tmp_path, [bare])
    assert "clopidogrel" in text and "When it applies" in text
    assert all(f" {heading} " not in text for heading in filled) and "not stated not stated" not in text
    # The module's short line stands where it states no response (drug_response 0.2.0's six new medicines, 2026-12-27).
    short = [d.model_copy(update={"response": None, "concise": "Clopidogrel switched on less"}) for d in call.drug_rows]
    said = _render_calls(tmp_path, [call.model_copy(update={"drug_rows": short})])
    assert " Expected response " in said and "Clopidogrel switched on less" in said


def test_a_medicine_row_carries_the_module_s_short_line() -> None:
    gene = _with_registers(_cyp_panel(), ("*1", "*2"), None, drug=True)
    for diplo in gene.diplotypes:
        diplo["conclusion_concise"] = "Switched on less"
    read = {_S1: ["A", "G"], _S2: ["A", "G"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}
    call = call_gene("drug_response", gene, _evidence(gene, read))
    assert call.drug_rows and {d.concise for d in call.drug_rows} == {"Switched on less"}


def test_the_drug_table_is_not_shown_under_a_result_that_fits_several_pairs(tmp_path) -> None:
    """The module seat, 2026-12-23: "strong" stood under a possibility whose text says the guideline gives no advice,
    because the rows pool every fitting pair's. Each possibility is headed by the pair that gives it."""
    gene = _with_registers(_cyp_panel(), ("*1", "*2"), None, drug=True)
    read = {_S1: ["A", "G"], _S2: ["A", "G"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}
    call = call_gene("drug_response", gene, _evidence(gene, read))
    other = call.candidates[0].model_copy(update={"haplotype_a": "*17", "haplotype_b": "*3", "phenotype": "Other Label",
                                                  "conclusion_lay": "LAY: the other pair."})
    several = call.model_copy(update={"status": "ambiguous", "phenotype": None, "candidates": [*call.candidates, other]})
    text = _render_calls(tmp_path, [several])
    assert "When it applies" not in text and "Expected response" not in text
    assert "If your two gene versions are *17/*3: Other Label" in text
    assert "If your two gene versions are *1/*2:" in text
    # In a comparison the block is one named person's, so its headings name them.
    named = _render_calls(tmp_path, [several], person="Livia")
    assert "If Livia&#39;s two gene versions are *17/*3: Other Label" in named and "If your two gene versions" not in named
    assert "This result assumes two copies of CYP2C19" in text


@pytest.mark.parametrize(("conclusion", "kept"), [
    ("Typical risk.\nn/a\nNo recommendation", ["Typical risk.\nNo recommendation"]),
    ("n/a No recommendation", ["No recommendation"]),        # statin 0.3.0, as authored
    ("N/A", []), ("na", []), ("n/a.", []),
    ("Nail changes are common", ["Nail changes are common"]), ("NA-dependent transport", ["NA-dependent transport"]),
    ("Risk is n/a here", ["Risk is n/a here"]),                # only where it opens a line
])
def test_a_placeholder_is_dropped_from_the_fuller_text(conclusion, kept) -> None:
    assert report_logic.detailed_conclusions([{"conclusion_lay": "lay", "conclusion": conclusion}]) == kept
    assert report_logic.detailed_conclusions([{"conclusion_lay": None, "conclusion": conclusion}]) == []


def test_a_resolved_drug_pair_keeps_its_drug_rows_beside_the_lay_text(tmp_path) -> None:
    gene = _with_registers(_cyp_panel(), ("*1", "*2"), None, drug=True)
    read = {_S1: ["A", "G"], _S2: ["A", "G"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}
    call = call_gene("drug_response", gene, _evidence(gene, read))
    assert call.status == "called" and call.drug_rows and call.drug_rows[0].drug == "clopidogrel"
    text = _render_calls(tmp_path, [call])
    assert "LAY: your version pair is read" in text and "clopidogrel" in text


# --- Two pairs fit and carry one label, but do not say the same (GitHub issue 60) ---------------------------------

_BOTH_FIT = {_S1: ["G", "G"], _S2: ["G", "G"], _S3: ["C", "T"], _S4: ["G", "G"], _S5: ["A", "G"]}


def _two_pairs(first: dict, second: dict, drug: str | None = "clopidogrel") -> GeneDefinition:
    """*4 leaves the letter at rs12248560 open, so *1/*4 and *17/*4 both fit `_BOTH_FIT`, as in drug_response 0.1.3."""
    gene = _cyp_panel()
    base = {"phenotype": "Intermediate Metabolizer", "conclusion": "One version does not work. Ask your doctor.", "direction": "risk",
            "clin_sig": None, "drug": drug, "response": "Avoid" if drug else None, "clinical_context": "ACS" if drug else None,
            "recommendation_strength": "strong" if drug else None}
    meta = {**gene.site_meta, _S5: {**gene.site_meta[_S5], "alleles": {"A", "G"}}}
    return gene.model_copy(update={
        "site_meta": meta, "haplotype_alleles": {**gene.haplotype_alleles, "*4": {_S1: "G", _S3: "[CT]", _S5: "G"}},
        "diplotypes": [{"haplotype_a": "*1", "haplotype_b": "*4", **base, **first},
                       {"haplotype_a": "*17", "haplotype_b": "*4", **base, **second}]})


def test_texts_that_differ_between_fitting_pairs_stand_under_their_own_pair(tmp_path) -> None:
    gene = _two_pairs({"conclusion": "One version does not work. The other is the common form. Ask your doctor."},
                      {"conclusion": "One version does not work. The other works harder. Ask your doctor."})
    call = call_gene("drug_response", gene, _evidence(gene, _BOTH_FIT))
    assert (call.status, call.phenotype) == ("called", "Intermediate Metabolizer") and len(call.drug_rows) == 1
    text = _render_calls(tmp_path, [call])
    assert "fits 2 pairs of gene versions here" in text
    assert "If the two gene versions are *1/*4: The other is the common form." in text
    assert "If the two gene versions are *17/*4: The other works harder." in text
    # what they share is said once, for both
    assert text.count("One version does not work.") == 1 and text.count("Ask your doctor.") == 1


def test_fitting_pairs_with_one_text_read_as_one_result(tmp_path) -> None:
    gene = _two_pairs({}, {})
    call = call_gene("drug_response", gene, _evidence(gene, _BOTH_FIT))
    text = _render_calls(tmp_path, [call])
    assert call.status == "called" and "pairs of gene versions here" not in text and "If the two gene versions are" not in text


@pytest.mark.parametrize(("field", "other", "drug"), [
    ("response", "Use the label dose", "clopidogrel"), ("recommendation_strength", "optional", "clopidogrel"),
    ("direction", "neutral", "clopidogrel"), ("direction", "neutral", None), ("clin_sig", "benign", None),
])
def test_fitting_pairs_whose_advice_or_direction_differs_are_no_single_result(field, other, drug, tmp_path) -> None:
    """The first pair's "Avoid" stood alone while the other pair said "use the label dose"."""
    first = {"conclusion": "Text of the first pair.", "clin_sig": "pathogenic"}
    gene = _two_pairs(first, {**first, "conclusion": "Text of the second pair.", field: other}, drug)
    call = call_gene("drug_response", gene, _evidence(gene, _BOTH_FIT))
    assert call.status == "ambiguous" and call.phenotype is None
    text = _render_calls(tmp_path, [call])
    assert "When it applies" not in text
    first_at, second_at = (text.index(f"If your two gene versions are {p}: Intermediate Metabolizer") for p in ("*1/*4", "*17/*4"))
    assert first_at < text.index("Text of the first pair.") < second_at < text.index("Text of the second pair.")


@pytest.mark.parametrize("change", [
    {"direction": None}, {"response": None}, {"response": "AVOID"}, {"drug": "omeprazole", "response": "Another dose"},
    {"clinical_context": "NVI", "response": "No advice"},
], ids=["direction-unstated", "response-unstated", "letter-case", "another-medicine", "another-setting"])
def test_what_only_one_pair_states_is_no_disagreement(change) -> None:
    gene = _two_pairs({}, change)
    call = call_gene("drug_response", gene, _evidence(gene, _BOTH_FIT))
    assert (call.status, call.phenotype) == ("called", "Intermediate Metabolizer")


def test_a_called_result_takes_no_advice_from_a_pair_the_file_cannot_confirm() -> None:
    gene = _two_pairs({"response": "Avoid"}, {"response": "Use the label dose"})
    gene = gene.model_copy(update={"structural_alleles": {"*1"}})
    call = call_gene("drug_response", gene, _evidence(gene, _BOTH_FIT))
    assert call.status == "called" and [d.response for d in call.drug_rows] == ["Use the label dose"]


def test_a_module_without_registers_reads_as_before() -> None:
    gene = _cyp_panel()
    call = call_gene("drug_response", gene, _evidence(gene, {**_CONTROL_1, _S1: ["A", "G"]}))
    assert all(c.conclusion_lay is None and c.conclusion_concise is None for c in call.candidates)
    rows = [c.model_dump() for c in call.candidates]
    # The detailed text as before: kept unless it only restates the label (the fixture's "Intermediate Metabolizer.").
    assert report_logic.called_conclusions(rows, "CYP2C19") == [
        c.conclusion for c in call.candidates if c.conclusion.rstrip(".") != c.phenotype]
    assert report_logic.detailed_conclusions(rows) == []


def test_a_drug_result_without_deletion_versions_says_it_assumes_two_copies(tmp_path) -> None:
    """statin 0.2.1's SLCO1B1 defines no deletion, so a hidden missing copy could change the result (the model
    reviewer, 2026-12-20); the limit is said before the advice. A withheld call gives no advice and no such line."""
    gene = _cyp_panel()
    called = call_gene("drug_response", gene, _evidence(gene, {**_CONTROL_1, _S1: ["A", "G"]}))
    text = _render_calls(tmp_path, [called])
    assert "This result assumes two copies of CYP2C19" in text
    assert text.index("This result assumes two copies") < text.index("clopidogrel")
    # Before the result's own conclusions too, not only the table (the model reviewer, 2026-12-20).
    lay = _with_registers(gene, ("*1", "*2"), None, drug=True)
    text = _render_calls(tmp_path, [call_gene("drug_response", lay, _evidence(lay, {**_CONTROL_1, _S1: ["A", "G"]}))])
    assert text.index("This result assumes two copies") < text.index("LAY:")
    withheld = call_gene("drug_response", gene, _evidence(gene, _CONTROL_1))
    assert "assumes two copies" not in _render_calls(tmp_path, [withheld])


def test_absence_is_said_only_for_star1_star1_never_for_a_version_of_shared_changes(tmp_path) -> None:
    """SLCO1B1 *5/*5 (rs4149056 C/C, Poor Function) read "None of the changes ... is in your file" because its change
    is shared with another version (the model reviewer, 2026-12-20). *5 here shares *2's change."""
    gene = _cyp_panel()
    gene = gene.model_copy(update={
        "haplotype_alleles": {**gene.haplotype_alleles, "*5": {_S2: "A"}},
        "diplotypes": gene.diplotypes + [{**gene.diplotypes[2], "haplotype_a": "*5", "haplotype_b": "*5",
                                           "phenotype": "Poor Metabolizer"}]})
    two_a = {_S1: ["A", "A"], _S2: ["A", "A"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}
    shared = call_gene("drug_response", gene, _evidence(gene, two_a))
    assert shared.status == "ambiguous" or shared.tested_change_found is True
    only5 = gene.model_copy(update={"diplotypes": [d for d in gene.diplotypes if (d["haplotype_a"], d["haplotype_b"]) != ("*2", "*2")]})
    call = call_gene("drug_response", only5, _evidence(only5, two_a))
    assert call.status == "called" and call.phenotype == "Poor Metabolizer" and call.tested_change_found is True
    text = _render_calls(tmp_path, [call])
    assert "No tested change found" not in text and "None of the changes" not in text


def test_a_pair_repeated_per_drug_context_is_listed_once_in_more_details(tmp_path) -> None:
    """drug_response 0.1.0 printed "*1 / *17: Rapid Metabolizer" four times, once per row (the model reviewer)."""
    gene = _cyp_panel()
    pair = next(d for d in gene.diplotypes if (d["haplotype_a"], d["haplotype_b"]) == ("*1", "*2"))
    gene = gene.model_copy(update={"diplotypes": gene.diplotypes + [
        {**pair, "clinical_context": ctx} for ctx in ("NVI", "CVI non-ACS non-PCI")]})
    call = call_gene("drug_response", gene, _evidence(gene, {**_CONTROL_1, _S1: ["A", "G"]}))
    assert len(call.candidates) == 3 and len(call.drug_rows) == 3
    text = _render_calls(tmp_path, [call])
    assert text.count("*1 / *2 : Intermediate Metabolizer") + text.count("*1 / *2: Intermediate Metabolizer") == 1


@pytest.mark.parametrize(("marks", "explained"), [
    ([["*56 (T)"], []], True), ([["A (G)", "B (A)"]], False), ([[], []], False), ([["ε4 (C)"], ["*2 (A)", "*3 (A)"]], True),
], ids=["star", "letters", "none", "mixed"])
def test_the_positions_table_explains_star_names_once_where_it_uses_them(marks, explained) -> None:
    """Statin 0.3.0 (the module seat, 2026-12-23): "*56 (T)" stood in the positions table, explained nowhere."""
    members = [{"gene": "SLCO1B1", "rsid": f"rs{i}", "chrom": "12", "start": 100 + i, "ref": "A", "observed": ["A", "A"],
                "marks": m, "evidence": "called"} for i, m in enumerate(marks)]
    env = report_logic.report_environment()
    html = env.from_string('{% from "phenotype_section.html.j2" import members_table with context %}{{ members_table(mod) }}').render(
        mod={"module_name": "statin", "members": members}, preview_row_limit=10,
        table_controls=lambda *args, **kwargs: "")  # the page's own macro, not this table's concern
    assert html.count("<tr data-preview-row") == len(marks)
    assert html.count('(a "star" name)') == (1 if explained else 0)


# ---------------------------------------------------------------------------------------------
# One deletion inside a repeat, spelled at different anchors (CYP2C9 *25, measured by
# just-dna-curation's curator, 2026-12-23): the reference there reads CAATGGAAAGAAATGGAAG from
# 94942205, and removing ten bases at any of eight placements gives one sequence.
# ---------------------------------------------------------------------------------------------

STAR25_REFERENCE_START = 94942204
STAR25_REFERENCE = "N" + "CAATGGAAAGAAATGGAAG" + "GAGA"  # one base before 94942205, four after
STAR25_SITE = (94942212, "AAGAAATGGAA", "A")  # CPIC's spelling, the module's


def _deletion_record(first_deleted: int, length: int = 10) -> tuple[int, str, str]:
    """The VCF record (anchor, ref, alt) removing `length` bases from `first_deleted`."""
    offset = first_deleted - 1 - STAR25_REFERENCE_START
    return first_deleted - 1, STAR25_REFERENCE[offset: offset + length + 1], STAR25_REFERENCE[offset]


class TestOneDeletionAtSeveralAnchors:
    def test_the_fixture_is_the_curators_two_spellings(self) -> None:
        assert _deletion_record(94942213) == STAR25_SITE
        assert _deletion_record(94942206) == (94942205, "CAATGGAAAGA", "C")

    @pytest.mark.parametrize("first_deleted", range(94942206, 94942214))
    def test_each_of_the_eight_placements_is_the_modules_deletion(self, first_deleted: int) -> None:
        from just_dna_pipelines.annotation.indel_spelling import same_event

        record = _deletion_record(first_deleted)
        assert same_event(*STAR25_SITE, *record)
        assert same_event(*record, *STAR25_SITE)

    @pytest.mark.parametrize("first_deleted", [94942205, 94942214, 94942218])
    def test_a_ten_base_deletion_beside_them_is_another_event(self, first_deleted: int) -> None:
        from just_dna_pipelines.annotation.indel_spelling import same_event

        record = _deletion_record(first_deleted)
        assert not same_event(*STAR25_SITE, *record)
        assert not same_event(*record, *STAR25_SITE)

    def test_spellings_that_leave_a_gap_or_disagree_on_the_reference_prove_nothing(self) -> None:
        from just_dna_pipelines.annotation.indel_spelling import same_event

        assert not same_event(100, "AT", "A", 110, "AT", "A")  # no base between them is known
        assert not same_event(100, "ATT", "A", 101, "GTT", "G")  # position 101 read as T and as G
        assert not same_event(100, "AT", "A", 101, "TT", "TTT")  # a deletion against an insertion

    @pytest.mark.parametrize("first_deleted,expected", [
        (94942206, ("indel_window", ["A", "AAGAAATGGAA"])),
        (94942210, ("indel_window", ["A", "AAGAAATGGAA"])),
        (94942214, (None, None)),
    ])
    def test_a_callers_left_aligned_record_is_read_at_the_modules_site(
            self, abo_def: GeneDefinition, first_deleted: int, expected) -> None:
        site_start, site_ref, site_allele = STAR25_SITE
        key = f"10:{site_start}"
        gene = abo_def.model_copy(update={
            "site_meta": {key: {"rsid": None, "ref": site_ref, "requires_callable": True,
                                "alleles": {site_ref, site_allele}}},
            "haplotype_alleles": {"*1": {key: site_ref}, "*25": {key: site_allele}},
        })
        start, ref, alt = _deletion_record(first_deleted)
        vcf = _vcf([("10", start, ref, alt, "0/1")])
        [site] = gather_site_evidence(vcf, gene, _wgs(vcf))
        assert (site.matched_by, site.observed) == expected


# ---------------------------------------------------------------------------------------------
# "Either letter" at a position (CPIC's ambiguity codes): CYP2C19 *2 is defined by rs4244285 G>A and may
# carry A or G at rs3758581 (`R`). Left out of the definition, that position was read as "must be the
# reference letter A", and a *2 carrier who is G/G there fitted no pair (found 2026-12-24).
# ---------------------------------------------------------------------------------------------

C19_3758581, C19_4244285, C19_12248560 = "10:94842866", "10:94781859", "10:94761900"


def _cyp2c19(star2_at_3758581: str | None) -> GeneDefinition:
    """A four-version CYP2C19 panel; *2 carries ``star2_at_3758581`` at rs3758581, or leaves it unlisted."""
    star2 = {C19_4244285: "A"} | ({C19_3758581: star2_at_3758581} if star2_at_3758581 else {})
    haplotypes = {"*1": {C19_3758581: "G"}, "*17": {C19_12248560: "T", C19_3758581: "G"}, "*2": star2, "*38": {}}
    from just_dna_pipelines.annotation.phenotype_caller import either_letters

    site_meta = {
        C19_3758581: {"rsid": "rs3758581", "ref": "A", "requires_callable": True, "alleles": {"A"}},
        C19_4244285: {"rsid": "rs4244285", "ref": "G", "requires_callable": True, "alleles": {"G"}},
        C19_12248560: {"rsid": "rs12248560", "ref": "C", "requires_callable": True, "alleles": {"C"}},
    }
    for sites in haplotypes.values():
        for key, allele in sites.items():
            site_meta[key]["alleles"].update(either_letters(allele) or {allele})
    names = sorted(haplotypes)
    pairs = [(a, b) for i, a in enumerate(names) for b in names[i:]]
    return GeneDefinition(
        gene="CYP2C19", haplotype_alleles=haplotypes, site_meta=site_meta, combiner="diplotypes",
        diplotypes=[{"haplotype_a": a, "haplotype_b": b, "phenotype": f"{a}/{b}"} for a, b in pairs],
        structural_alleles=set(),
    )


def _pairs(call) -> set[tuple[str, str]]:
    return {(c.haplotype_a, c.haplotype_b) for c in call.candidates}


class TestEitherLetterAtAPosition:
    # Two synthetic carriers: what a file shows at rs3758581, rs4244285 and rs12248560, and the pair that explains it.
    ONE_COPY = {C19_3758581: ["G", "G"], C19_4244285: ["A", "G"], C19_12248560: "restored"}
    TWO_COPIES = {C19_3758581: ["G", "G"], C19_4244285: ["A", "A"], C19_12248560: "restored"}

    @pytest.mark.parametrize("observed,pair", [(ONE_COPY, ("*1", "*2")), (TWO_COPIES, ("*2", "*2"))])
    def test_a_star2_carrier_who_is_g_at_the_either_position_gets_their_pair(self, observed, pair) -> None:
        call = call_gene("m", _cyp2c19("[AG]"), _evidence(_cyp2c19("[AG]"), observed))
        assert (call.status, _pairs(call)) == ("called", {pair})

    @pytest.mark.parametrize("observed", [ONE_COPY, TWO_COPIES])
    def test_unlisted_the_same_carriers_fit_no_pair(self, observed) -> None:
        """The fault as it stood: the position left out of *2 is read as the reference letter."""
        call = call_gene("m", _cyp2c19(None), _evidence(_cyp2c19(None), observed))
        assert (call.status, _pairs(call)) == ("no_match", set())

    def test_a_star2_carrier_with_a_at_the_either_position_still_fits(self) -> None:
        """Writing G instead of "either" would have broken this person; *2 with the all-reference version."""
        observed = {C19_3758581: ["A", "A"], C19_4244285: ["A", "G"], C19_12248560: "restored"}
        assert _pairs(call_gene("m", _cyp2c19("[AG]"), _evidence(_cyp2c19("[AG]"), observed))) == {("*2", "*38")}
        assert _pairs(call_gene("m", _cyp2c19("G"), _evidence(_cyp2c19("G"), observed))) == set()

    def test_either_does_not_loosen_the_other_versions(self) -> None:
        # *1 still needs G: A/A with no other change is the all-reference version twice, never *1.
        observed = {C19_3758581: ["A", "A"], C19_4244285: "restored", C19_12248560: "restored"}
        assert _pairs(call_gene("m", _cyp2c19("[AG]"), _evidence(_cyp2c19("[AG]"), observed))) == {("*38", "*38")}

    def test_either_makes_a_pair_ambiguous_where_the_letters_cannot_tell(self) -> None:
        # A/G with one *2 change: *2 may be the A copy (with *1) or the G copy (with *38). Both stay.
        observed = {C19_3758581: ["A", "G"], C19_4244285: ["A", "G"], C19_12248560: "restored"}
        call = call_gene("m", _cyp2c19("[AG]"), _evidence(_cyp2c19("[AG]"), observed))
        assert (call.status, _pairs(call)) == ("ambiguous", {("*1", "*2"), ("*2", "*38")})

    def test_the_either_position_never_names_the_version(self) -> None:
        from just_dna_pipelines.annotation.indel_spelling import either_letters, is_structural_allele

        from just_dna_pipelines.annotation.phenotype_caller import _markers_seen

        gene = _cyp2c19("[AG]")
        seen = _markers_seen(gene, {f"{e.chrom}:{e.start}": e for e in _evidence(gene, self.ONE_COPY)})
        # G is a letter *2 may carry too, so it is "carried by" all three and marks none (issue 49's rule; the
        # independent review of 2026-12-24 found *2 left out, which made G "mark *1" in a two-version case).
        assert sorted(seen) == ["rs3758581 G on 2 copies, carried by *1, *17 and *2",
                                "rs4244285 A on 1 copy, which marks *2"]
        assert either_letters("[AG]") == {"A", "G"} and either_letters("[CT]") == {"C", "T"}
        assert either_letters("A") is None and either_letters("<DEL:1>") is None
        assert not is_structural_allele("[AG]") and is_structural_allele("<DEL:1>")

    @pytest.mark.parametrize("letter", ["R", "Y", "D", "B", "H", "K", "M", "S", "V", "W"])
    def test_a_bare_ambiguity_letter_in_a_table_is_not_read_as_either(self, letter: str) -> None:
        """`D` is how some sources spell a deletion: read as "A, G or T" it would match any call (the review)."""
        from just_dna_pipelines.annotation.indel_spelling import either_letters, is_structural_allele

        assert either_letters(letter) is None
        assert is_structural_allele(letter)

    def test_a_deletion_beside_an_either_letter_keeps_its_pair(self) -> None:
        """The review's case 1: *2 may show A or G at a site where *5 is a deletion; G/G fits *2/*2 and *2/*5."""
        key = "10:1000"
        haplotypes = {"*1": {key: "G"}, "*2": {key: "[AG]"}, "*5": {key: "<DEL:20000>"}}
        site_meta = {key: {"rsid": None, "ref": "A", "requires_callable": False, "alleles": {"A", "G"}}}
        pairs = [("*1", "*1"), ("*1", "*2"), ("*2", "*2"), ("*1", "*5"), ("*2", "*5")]
        gene = GeneDefinition(gene="G", haplotype_alleles=haplotypes, site_meta=site_meta, combiner="diplotypes",
                              diplotypes=[{"haplotype_a": a, "haplotype_b": b, "phenotype": f"{a}/{b}"} for a, b in pairs],
                              structural_alleles={"*5"})
        # G/G: every pair fits, the one-deleted-copy pairs among them, *2/*5 as well as *1/*5.
        assert _pairs(call_gene("m", gene, _evidence(gene, {key: ["G", "G"]}))) == set(pairs)
        # A/A: only *2 can show A, on both copies or beside a deleted one.
        assert _pairs(call_gene("m", gene, _evidence(gene, {key: ["A", "A"]}))) == {("*2", "*2"), ("*2", "*5")}
        # A/G: two letters are two copies, so no pair with a deleted copy.
        assert _pairs(call_gene("m", gene, _evidence(gene, {key: ["A", "G"]}))) == {("*1", "*2"), ("*2", "*2")}

    def test_pairs_that_differ_only_by_an_either_letter_at_an_unread_site_agree_there(self) -> None:
        """The review's case 10: G/G at the unread site fits both pairs, so only phase is left to decide."""
        from just_dna_pipelines.annotation.phenotype_caller import _possible_genotypes

        assert _possible_genotypes(("G", "[AG]")) == {("A", "G"), ("G", "G")}
        assert _possible_genotypes(("G", "G")) & _possible_genotypes(("G", "[AG]")) == {("G", "G")}
        assert not _possible_genotypes(("A", "A")) & _possible_genotypes(("G", "[AG]"))

    def test_a_phased_file_fits_either_under_one_orientation(self) -> None:
        gene = _cyp2c19("[AG]")
        evidence = _evidence(gene, {C19_12248560: "restored"}) 
        phased = {C19_3758581: ["G", "A"], C19_4244285: ["A", "G"]}   # copy 1: G with the *2 change; copy 2: A
        evidence = [e.model_copy(update={"observed": sorted(phased[k]), "evidence": "called", "matched_by": "position",
                                         "phased_alleles": phased[k], "phase_set": 7})
                    if (k := f"{e.chrom}:{e.start}") in phased else e for e in evidence]
        assert _pairs(call_gene("m", gene, evidence)) == {("*2", "*38")}   # never *1/*2: that needs G on the other copy


class TestEitherAsTwoLines:
    """Format 0.13 refuses an ambiguity letter, so "either" is two lines for one haplotype and position."""

    def test_two_single_letter_lines_fold_into_either(self) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import _with_alternative

        assert _with_alternative(None, "T", "m", "*45", "12:1") == "T"
        assert _with_alternative("T", "C", "m", "*45", "12:1") == "[CT]"
        assert _with_alternative("C", "T", "m", "*45", "12:1") == "[CT]"            # the order of the lines is nothing
        assert _with_alternative("A", "G", "m", "*2", "10:1") == "[AG]"
        assert _with_alternative("[AG]", "C", "m", "*x", "1:1") == "[ACG]"              # a third line widens the set
        assert _with_alternative("T", "T", "m", "*45", "12:1") == "T"            # a repeated line is one line

    def test_alternatives_that_are_not_single_letters_keep_the_first_line(self) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import _with_alternative

        assert _with_alternative("T", "TC", "m", "*x", "1:1") == "T"
        assert _with_alternative("<DEL:1>", "A", "m", "*x", "1:1") == "<DEL:1>"
        assert _with_alternative("R", "C", "m", "*x", "1:1") == "R"          # a bare code letter is no letter set
        assert _with_alternative("t", "c", "m", "*x", "1:1") == "[CT]"       # case is nothing

    def test_two_events_on_one_anchor_are_not_a_choice_of_letters(self) -> None:
        """The review's case 6: `A>G` and a deletion `AT>A` on one anchor spell G and A, and are two events."""
        from just_dna_pipelines.annotation.phenotype_caller import _with_alternative

        assert _with_alternative("G", "A", "m", "*x", "1:1", single_base_site=False) == "G"
        assert _with_alternative("G", "A", "m", "*x", "1:1", single_base_site=True) == "[AG]"

    def test_a_compiled_module_with_two_lines_reads_them_as_either(self, tmp_path: Path, abo_def: GeneDefinition) -> None:
        """Through `load_phenotype_definition` on a real table: the fixture's haplotypes with one line added."""
        module_dir = compile_fixture("abo_phenotype", tmp_path / "abo")
        table = pl.read_parquet(module_dir / "haplotypes.parquet")
        single = table.filter(pl.col("ref").str.len_chars() == 1, pl.col("allele").str.len_chars() == 1).row(0, named=True)
        other = next(b for b in "ACGT" if b not in (single["ref"], single["allele"]))
        pl.concat([table, pl.DataFrame([{**single, "allele": other}], schema=table.schema)]).write_parquet(
            module_dir / "haplotypes.parquet")
        gene = load_phenotype_definition("abo_phenotype", probe_local(module_dir, "abo_phenotype")).genes[single["gene"]]
        key = f"{single['chrom']}:{single['start']}"
        from just_dna_pipelines.annotation.phenotype_caller import either_letters

        assert either_letters(gene.haplotype_alleles[single["haplotype_name"]][key]) == {single["allele"], other}
        assert {single["allele"], other, single["ref"]} <= gene.site_meta[key]["alleles"]
        assert not any(len(a) == 1 and a not in "ACGT" for a in gene.site_meta[key]["alleles"])   # no code among letters


@pytest.fixture(scope="module")
def c19_open_dir(tmp_path_factory) -> Path:
    """The synthetic CYP2C19 open-position panel, compiled once with the installed compiler."""
    return compile_fixture(TestOpenPositionsTable.NAME, tmp_path_factory.mktemp("c19_open"))


@pytest.fixture(scope="module")
def c19_open_info(c19_open_dir: Path) -> ModuleInfo:
    return probe_local(c19_open_dir, TestOpenPositionsTable.NAME)


class TestOpenPositionsTable:
    """Format 0.14 states "either letter" in a table of its own, `haplotype_open_positions` (RM669, RM694).

    The fixture is a synthetic CYP2C19 panel compiled at test time: *2 is `rs4244285 A`, its line at rs3758581 is
    dropped from `haplotypes.csv`, and the open table says *2 may carry A or G there. *1 carries G, *38 the
    reference A. A reader that skips the table takes *2 as A at rs3758581, so a carrier who is G/G fits no pair.
    """

    NAME = "cyp2c19_open_position"
    # What a file shows at rs3758581 and rs4244285, and the one pair that explains it.
    CARRIERS = [
        ({C19_3758581: ["G", "G"], C19_4244285: ["A", "G"]}, ("*1", "*2")),
        ({C19_3758581: ["G", "G"], C19_4244285: ["A", "A"]}, ("*2", "*2")),
    ]

    def _gene(self, c19_open_info: ModuleInfo) -> GeneDefinition:
        return load_phenotype_definition(self.NAME, c19_open_info).genes["CYP2C19"]

    def _two_line_module(self, tmp_path: Path, lines: str = "AG") -> Path:
        """The same panel the way a 0.13 module states it: one `haplotypes.csv` line per letter, no open table."""
        spec = tmp_path / "spec"
        shutil.copytree(FIXTURES_DIR / self.NAME, spec)
        (spec / "haplotype_open_positions.csv").unlink()
        with (spec / "haplotypes.csv").open("a", encoding="utf-8") as table:
            for letter in lines:
                table.write(f"*2,rs3758581,10,94842866,A,{letter},CYP2C19\n")
        result = compile_module(spec, tmp_path / "out", resolve_with_ensembl=True, ensembl_cache=None)
        assert result.success, result.errors
        return tmp_path / "out"

    def _with_haplotype_lines(self, c19_open_dir: Path, tmp_path: Path, letters: str) -> ModuleInfo:
        """The compiled module with *2's rs3758581 lines put back beside the open table, one per letter.

        Written to the parquet: the 0.14 compiler refuses a spec stating one position both ways.
        """
        copy = tmp_path / "both"
        shutil.copytree(c19_open_dir, copy)
        table = pl.read_parquet(copy / "haplotypes.parquet")
        line = table.filter(pl.col("haplotype_name") == "*1").row(0, named=True)
        added = [{**line, "haplotype_name": "*2", "allele": letter} for letter in letters]
        pl.concat([table, pl.DataFrame(added, schema=table.schema)]).write_parquet(copy / "haplotypes.parquet")
        return probe_local(copy, self.NAME)

    def test_the_module_drops_the_lines_and_discovery_finds_the_table(self, c19_open_dir: Path, c19_open_info: ModuleInfo) -> None:
        haplotypes = pl.read_parquet(c19_open_dir / "haplotypes.parquet")
        assert haplotypes.filter(pl.col("haplotype_name") == "*2")["rsid"].to_list() == ["rs4244285"]
        opened = pl.read_parquet(c19_open_dir / "haplotype_open_positions.parquet")
        assert opened.select("haplotype_name", "rsid", "allowed").rows() == [("*2", "rs3758581", "A,G")]
        table = ModuleTable.HAPLOTYPE_OPEN_POSITIONS
        assert f"{table.value}.parquet" in ARTIFACT_PARQUETS
        assert c19_open_info.haplotype_open_positions_url == str(c19_open_dir / f"{table.value}.parquet")
        assert get_module_table_url(self.NAME, table, module_info=c19_open_info) == c19_open_info.haplotype_open_positions_url
        assert c19_open_info.lead_table == "diplotypes"                      # the open table never leads beside the others

    def test_an_open_position_is_the_either_allele(self, c19_open_info: ModuleInfo) -> None:
        gene = self._gene(c19_open_info)
        assert gene.haplotype_alleles["*2"] == {C19_4244285: "A", C19_3758581: "[AG]"}
        assert gene.site_meta[C19_3758581]["alleles"] == {"A", "G"}            # letters, never the spelling itself

    @pytest.mark.parametrize(("observed", "pair"), CARRIERS)
    def test_a_star2_carrier_who_is_g_at_the_open_position_is_named(self, c19_open_info: ModuleInfo, observed, pair) -> None:
        gene = self._gene(c19_open_info)
        call = call_gene(self.NAME, gene, _evidence(gene, observed))
        assert call.status == "called"
        assert (_pairs(call), call.phenotype) == ({pair}, "/".join(pair))

    @pytest.mark.parametrize(("observed", "pair"), CARRIERS)
    def test_a_reader_that_ignores_the_table_finds_no_pair(self, c19_open_info: ModuleInfo, observed, pair) -> None:
        """The fault being fenced: without the table *2 is the reference A at rs3758581, and G/G rules it out."""
        gene = self._gene(c19_open_info.model_copy(update={"haplotype_open_positions_url": None}))
        assert C19_3758581 not in gene.haplotype_alleles["*2"]
        call = call_gene(self.NAME, gene, _evidence(gene, observed))
        assert (call.status, call.candidates) == ("no_match", [])

    def test_the_table_and_two_lines_are_one_definition(self, c19_open_info: ModuleInfo, tmp_path: Path) -> None:
        """A 0.13-style module (two lines, no table) reads as before, and exactly as the table does."""
        old_info = probe_local(self._two_line_module(tmp_path), self.NAME)
        old, new = self._gene(old_info), self._gene(c19_open_info)
        assert old.haplotype_alleles == new.haplotype_alleles
        assert old_info.haplotype_open_positions_url is None
        assert {k: m["alleles"] for k, m in old.site_meta.items()} == {k: m["alleles"] for k, m in new.site_meta.items()}
        for observed, pair in self.CARRIERS:
            assert _pairs(call_gene(self.NAME, old, _evidence(old, observed))) == {pair}

    def test_a_module_without_the_table_and_without_the_lines_is_read_as_before(self, tmp_path: Path) -> None:
        """No table and one plain line: *2 keeps the letter it states, as on every module before 0.14."""
        gene = self._gene(probe_local(self._two_line_module(tmp_path, lines="G"), self.NAME))
        assert gene.haplotype_alleles["*2"][C19_3758581] == "G"
        assert _pairs(call_gene(self.NAME, gene, _evidence(gene, self.CARRIERS[0][0]))) == {("*1", "*2")}
        a_at_the_position = {C19_3758581: ["A", "A"], C19_4244285: ["A", "G"]}
        assert call_gene(self.NAME, gene, _evidence(gene, a_at_the_position)).status == "no_match"

    def test_both_forms_with_the_same_letters_read_as_one(self, c19_open_dir: Path, c19_open_info: ModuleInfo, tmp_path: Path) -> None:
        both = self._gene(self._with_haplotype_lines(c19_open_dir, tmp_path, "AG"))
        assert both.haplotype_alleles == self._gene(c19_open_info).haplotype_alleles
        for observed, pair in self.CARRIERS:
            assert _pairs(call_gene(self.NAME, both, _evidence(both, observed))) == {pair}

    @pytest.mark.parametrize(("letters", "stated"), [("GT", "G or T"), ("G", "G"), ("A", "A")])
    def test_both_forms_with_different_letters_refuse_the_module(
        self, c19_open_dir: Path, tmp_path: Path, letters: str, stated: str
    ) -> None:
        """Two choices that differ, or one required letter beside a choice: no order says which to follow."""
        clashing = self._with_haplotype_lines(c19_open_dir, tmp_path, letters)
        with pytest.raises(phenotype_caller.OpenPositionConflict) as refused:
            load_phenotype_definition(self.NAME, clashing)
        reason = str(refused.value)
        assert "CYP2C19 *2 at rs3758581" in reason and f"is {stated} in the haplotypes table" in reason
        assert "A or G in haplotype_open_positions" in reason
        vcf = _vcf([("10", 94842866, "A", "G", "1/1"), ("10", 94781859, "G", "A", "0/1")])
        with pytest.raises(phenotype_caller.OpenPositionConflict):                      # the engine records it as the module's failure
            call_phenotype_module(vcf, self.NAME, clashing, _wgs(vcf), tmp_path / "calls.parquet")

    def test_the_module_is_called_from_a_callset(self, c19_open_info: ModuleInfo, tmp_path: Path) -> None:
        """Through `call_phenotype_module`, the path a sample's run takes: G/G at rs3758581, one copy of rs4244285 A."""
        vcf = _vcf([("10", 94842866, "A", "G", "1/1"), ("10", 94781859, "G", "A", "0/1")])
        path, called = call_phenotype_module(vcf, self.NAME, c19_open_info, _wgs(vcf), tmp_path / "calls.parquet")
        row = pl.read_parquet(path).row(0, named=True)
        assert called == 1 and (row["status"], row["phenotype"]) == ("called", "*1/*2")
        ignoring = c19_open_info.model_copy(update={"haplotype_open_positions_url": None})
        path, called = call_phenotype_module(vcf, self.NAME, ignoring, _wgs(vcf), tmp_path / "ignored.parquet")
        assert called == 0 and pl.read_parquet(path).row(0, named=True)["status"] == "no_match"

    def test_the_open_position_counts_among_a_letters_carriers(self, c19_open_info: ModuleInfo) -> None:
        observed = self.CARRIERS[0][0]
        gene = self._gene(c19_open_info)
        seen = phenotype_caller._markers_seen(gene, {f"{e.chrom}:{e.start}": e for e in _evidence(gene, observed)})
        assert seen == ["rs4244285 A on 1 copy, which marks *2", "rs3758581 G on 2 copies, carried by *1 and *2"]
        blind = self._gene(c19_open_info.model_copy(update={"haplotype_open_positions_url": None}))
        seen = phenotype_caller._markers_seen(blind, {f"{e.chrom}:{e.start}": e for e in _evidence(blind, observed)})
        assert seen[1] == "rs3758581 G on 2 copies, which marks *1"      # the claim issue 49 removed

    def test_the_positions_table_shows_either_and_never_marks_the_version_by_it(self, c19_open_info: ModuleInfo) -> None:
        rules = report_logic.phenotype_rules(self.NAME, c19_open_info)["CYP2C19"]
        star2 = next(a for a in rules["alleles"] if a["name"] == "*2")
        at_open = next(d for d in star2["defined_by"] if d["rsid"] == "rs3758581")
        assert (at_open["allele"], at_open["either"]) == ("A or G", True)
        gene = self._gene(c19_open_info)
        sites = [{"chrom": k.split(":")[0], "start": int(k.split(":")[1]), "ref": m["ref"], "rsid": m["rsid"]}
                 for k, m in gene.site_meta.items()]
        members = report_logic.phenotype_members([{"gene": "CYP2C19", "rules": rules, "sites": sites}])
        marks = {m["rsid"]: m["marks"] for m in members}
        assert marks == {"rs3758581": ["*1 (G)"], "rs4244285": ["*2 (A)"]}
        assert {m["rsid"]: m["either"] for m in members} == {"rs3758581": ["*2 (A or G)"], "rs4244285": []}

    @pytest.mark.parametrize("form", ["table", "two_lines"])
    def test_the_marks_column_says_either_letter_and_never_reference_in_every_version(
        self, c19_open_info: ModuleInfo, tmp_path: Path, form: str
    ) -> None:
        """A panel where only *2 has anything at rs3758581, and that is "A or G": the page said of such a
        position "reference in every version" (a real drug_response page, 2026-12-25). Both forms."""
        info = c19_open_info if form == "table" else probe_local(self._two_line_module(tmp_path), self.NAME)
        rules = report_logic.phenotype_rules(self.NAME, info)["CYP2C19"]
        rules["alleles"] = [a for a in rules["alleles"] if a["name"] == "*2"]        # no other version at rs3758581
        gene = self._gene(info)
        sites = [{"chrom": k.split(":")[0], "start": int(k.split(":")[1]), "ref": m["ref"], "rsid": m["rsid"]}
                 for k, m in gene.site_meta.items()]
        members = report_logic.phenotype_members([{"gene": "CYP2C19", "rules": rules, "sites": sites}])
        at_open = next(m for m in members if m["rsid"] == "rs3758581")
        assert (at_open["marks"], at_open["either"]) == ([], ["*2 (A or G)"])
        # The template's own cell, taken from the file so the test cannot drift from the page.
        template = (Path(report_logic.__file__).parent / "templates" / "phenotype_section.html.j2").read_text(encoding="utf-8")
        cell = template[template.index('{% if site.marks %}{{ site.marks|join(", ") }}'):]
        cell = cell[:cell.index("</td>")]
        env = report_logic.report_environment()
        shown = {m["rsid"]: env.from_string(cell).render(site=m) for m in members}
        assert shown == {"rs3758581": "either letter in *2 (A or G)", "rs4244285": "*2 (A)"}
        both = env.from_string(cell).render(site={"marks": ["*1 (G)"], "either": ["*2 (A or G)"]})
        assert both == "*1 (G); either letter in *2 (A or G)"
        assert env.from_string(cell).render(site={"marks": [], "either": []}) == "reference in every version"


class TestOpenPositionRows:
    """`_apply_open_positions` on rows the compiled fixture does not hold: where a row lands, and when it is left out."""

    KEY = "10:100"

    def _definition(self) -> tuple[dict[str, dict[str, str]], dict[str, dict]]:
        haplotypes = {"*1": {}, "*2": {self.KEY: "T"}, "*3": {}}
        site_meta = {self.KEY: {"rsid": "rs1", "ref": "C", "requires_callable": True, "alleles": {"C", "T"}}}
        return haplotypes, site_meta

    def _row(self, **cells) -> dict:
        return {"haplotype_name": "*3", "gene": "G", "rsid": None, "chrom": None, "start": None, "ref": None,
                "allowed": "C,T"} | cells

    def test_a_row_with_only_an_rsid_lands_on_the_gene_s_position_of_that_rsid(self) -> None:
        haplotypes, site_meta = self._definition()
        phenotype_caller._apply_open_positions("m", "G", [self._row(rsid="rs1")], haplotypes, site_meta)
        assert haplotypes["*3"] == {self.KEY: "[CT]"} and list(site_meta) == [self.KEY]

    def test_the_name_is_matched_as_the_compiler_keys_it(self) -> None:
        haplotypes, site_meta = self._definition()
        haplotypes["E 3"] = haplotypes.pop("*3")
        phenotype_caller._apply_open_positions("m", "G", [self._row(haplotype_name="e3", rsid="rs1")], haplotypes, site_meta)
        assert haplotypes["E 3"] == {self.KEY: "[CT]"}

    @pytest.mark.parametrize("row", [
        {"haplotype_name": "*9", "rsid": "rs1"},                              # a version nothing defines
        {"chrom": "10", "start": 300, "ref": "A", "allowed": "A,G"},          # a position no haplotypes line names
    ])
    def test_a_row_about_no_position_of_the_gene_leaves_the_definition_as_it_was(self, row: dict) -> None:
        haplotypes, site_meta = self._definition()
        before = ({n: dict(s) for n, s in haplotypes.items()}, {k: dict(m) for k, m in site_meta.items()})
        assert phenotype_caller._apply_open_positions("m", "G", [self._row(**row)], haplotypes, site_meta) == []
        assert (haplotypes, site_meta) == before

    @pytest.mark.parametrize(("row", "said"), [
        ({"rsid": "rs404"}, "at rs404, which the module gives no place for"),     # it may be rs1 under another id
        ({"chrom": "10", "start": 100, "ref": "G"}, "two reference letters (C and G)"),
    ])
    def test_a_row_that_may_be_about_a_position_the_gene_reads_is_returned_not_only_logged(self, row: dict, said: str) -> None:
        haplotypes, site_meta = self._definition()
        before = {n: dict(s) for n, s in haplotypes.items()}
        unread = phenotype_caller._apply_open_positions("m", "G", [self._row(**row)], haplotypes, site_meta)
        assert len(unread) == 1 and unread[0].startswith("*3 may carry any of C,T") and said in unread[0]
        assert haplotypes == before

    @pytest.mark.parametrize("row", [{"rsid": "rs1"}, {"chrom": "10", "start": 100, "ref": "C"}],
                             ids=["by-rsid", "by-coordinate"])
    def test_a_row_at_a_position_the_gene_reads_as_another_event_withholds_the_gene(self, row: dict) -> None:
        """The gene's line at the position is a deletion (`CA>C`), so *3's open letters cannot be written into that
        site. Skipped with a log line, *3 read as "no deletion, reference" there: the missed carrier (the second
        reader, 2026-12-25)."""
        haplotypes, site_meta = self._definition()
        site_meta[self.KEY]["ref"] = "CA"
        haplotypes["*2"][self.KEY] = "C"
        unread = phenotype_caller._apply_open_positions("m", "G", [self._row(**row)], haplotypes, site_meta)
        assert len(unread) == 1 and "*3 may carry any of C,T at rs1" in unread[0] and "another change" in unread[0]
        assert haplotypes["*3"] == {}
        gene = GeneDefinition(gene="G", haplotype_alleles=haplotypes, site_meta=site_meta, structural_alleles=set(),
                              diplotypes=[{"haplotype_a": "*1", "haplotype_b": "*3", "phenotype": "x"}],
                              definition_unread=unread)
        call = call_gene("m", gene, _evidence(gene, {self.KEY: "restored"}))
        assert (call.status, call.candidates, call.definition_unread) == ("not_assessable", [], unread)

    def test_an_rsid_two_positions_of_the_gene_carry_is_not_placed_on_the_last_of_them(self) -> None:
        """One key per rsID, the last winning, lost a site: a one-letter position and an indel under one rsID."""
        haplotypes, site_meta = self._definition()
        site_meta["10:99"] = {"rsid": "rs1", "ref": "GC", "requires_callable": None, "alleles": {"GC", "G"}}
        for order in (site_meta, dict(reversed(list(site_meta.items())))):
            unread = phenotype_caller._apply_open_positions("m", "G", [self._row(rsid="rs1")], haplotypes, order)
            assert len(unread) == 1 and "2 positions G is read at carry that name (10:100, 10:99)" in unread[0]
            assert haplotypes["*3"] == {}
        # With its coordinate the same row is placed, whatever else carries the rsID.
        placed = self._row(rsid="rs1", chrom="10", start=100, ref="C")
        assert phenotype_caller._apply_open_positions("m", "G", [placed], haplotypes, site_meta) == []
        assert haplotypes["*3"] == {self.KEY: "[CT]"}

    def test_a_structural_allele_on_the_anchor_is_kept(self) -> None:
        haplotypes, site_meta = self._definition()
        haplotypes["*3"][self.KEY] = "<DEL:500>"
        phenotype_caller._apply_open_positions("m", "G", [self._row(rsid="rs1")], haplotypes, site_meta)
        assert haplotypes["*3"][self.KEY] == "<DEL:500>"

    def test_two_rows_opening_one_position_differently_are_refused(self) -> None:
        haplotypes, site_meta = self._definition()
        rows = [self._row(rsid="rs1"), self._row(chrom="10", start=100, allowed="C,G")]
        with pytest.raises(phenotype_caller.OpenPositionConflict, match="C or T in another row of haplotype_open_positions and C or G in haplotype_open_positions"):
            phenotype_caller._apply_open_positions("m", "G", rows, haplotypes, site_meta)


@pytest.mark.parametrize("asking_line", ["first", "last"])
def test_one_line_that_asks_for_a_reading_is_enough_wherever_it_stands(asking_line: str, tmp_path: Path) -> None:
    """The first line of a site alone decided whether it must be read, so the answer followed row order (2026-12-28,
    CYP2C19 rs12769205: open for *2, required for *35)."""
    module_dir = compile_fixture("abo_phenotype", tmp_path / "abo")
    table = pl.read_parquet(module_dir / "haplotypes.parquet").with_columns(pl.lit(None, dtype=pl.Boolean).alias("requires_callable"))
    shared = table.group_by("chrom", "start").len().filter(pl.col("len") > 1).sort("start")
    assert shared.height, "the fixture no longer has a position two versions state"
    here = (pl.col("chrom") == shared["chrom"][0]) & (pl.col("start") == shared["start"][0])
    lines = table.filter(here)
    asks = pl.Series("requires_callable", [n == (0 if asking_line == "first" else lines.height - 1) or None for n in range(lines.height)])
    pl.concat([lines.with_columns(asks), table.filter(~here)]).write_parquet(module_dir / "haplotypes.parquet")
    gene = load_phenotype_definition("abo_phenotype", probe_local(module_dir, "abo_phenotype")).genes["ABO"]
    assert {key for key, meta in gene.site_meta.items() if meta["requires_callable"]} == {
        f"{shared['chrom'][0]}:{shared['start'][0]}"}


class TestAHaplotypeLineWithoutAReferenceLetter:
    """Issue 61: a `haplotypes` line may leave `ref` empty (the compiler warns `haplotype_site_without_ref`), and
    `len(None)` failed the whole module. A haplotype not listed at a position carries the reference letter, so a
    position whose reference no line states cannot be read: the letter comes from another line of the same
    position, else the gene is withheld with the reason. Never a guess, never a crash.

    The two modules are the compiler's own 0.14 reference examples, vendored as specs and compiled at test time.
    """

    @pytest.fixture(scope="class", params=["cpic_gene_pairs", "cyp2c9_warfarin_grch37"])
    @classmethod
    def example(cls, request, tmp_path_factory) -> tuple[str, Path]:
        return request.param, compile_fixture(request.param, tmp_path_factory.mktemp(request.param))

    def test_the_compilers_examples_load_and_each_gene_is_called_or_withheld_by_its_own_lines(
        self, example: tuple[str, Path], tmp_path: Path
    ) -> None:
        name, module_dir = example
        table = pl.read_parquet(module_dir / "haplotypes.parquet").with_columns(
            (pl.col("chrom") + ":" + pl.col("start").cast(pl.String)).alias("site"))
        assert table["ref"].null_count() > 0                                  # the example still has such lines
        # Ground truth from the compiled table: a gene is withheld exactly when one of its positions has no line
        # stating the reference letter.
        per_site = table.group_by("gene", "site").agg(pl.col("ref").drop_nulls().len().alias("stated"),
                                                      pl.col("rsid").first())
        unstated = {gene: sorted(rows.filter(pl.col("stated") == 0)["site"].to_list())
                    for (gene,), rows in per_site.group_by("gene")}
        info = probe_local(module_dir, name)
        definition = load_phenotype_definition(name, info)
        assert set(definition.genes) == set(unstated)
        for gene, sites in unstated.items():
            loaded = definition.genes[gene]
            assert len(loaded.definition_unread) == len(sites)
            assert all("does not state the reference letter" in why for why in loaded.definition_unread)
            assert not set(sites) & set(loaded.site_meta)                     # no guessed letter anywhere
            assert all(meta["ref"] for meta in loaded.site_meta.values())
            assert set(loaded.haplotype_alleles) == set(table.filter(pl.col("gene") == gene)["haplotype_name"])
        # Through the path a sample's run takes, on a callset with nothing at these genes.
        vcf = _vcf([("1", 1000, "A", "G", "0/1")])
        path, called = call_phenotype_module(vcf, name, info, _wgs(vcf), tmp_path / "calls.parquet")
        calls = {row["gene"]: row for row in pl.read_parquet(path).iter_rows(named=True)}
        withheld = {gene for gene, sites in unstated.items() if sites}
        assert withheld, "the example no longer has a position without a reference letter"
        for gene in withheld:
            row = calls[gene]
            assert (row["status"], row["phenotype"], row["candidates"], row["drug_rows"]) == ("not_assessable", None, [], [])
            assert row["definition_unread"] == definition.genes[gene].definition_unread
        assert all(not calls[gene]["definition_unread"] for gene in set(calls) - withheld)
        assert called == sum(row["status"] == "called" for row in calls.values())
        EXPECTED_WITHHELD = {"cpic_gene_pairs": {"NUDT15", "TPMT"}, "cyp2c9_warfarin_grch37": {"CYP2C9"}}
        assert withheld == EXPECTED_WITHHELD[name]                            # as the examples stand at 0.14.1

    def _blanked(self, c19_open_dir: Path, into: Path, where: pl.Expr) -> ModuleInfo:
        shutil.copytree(c19_open_dir, into)
        table = pl.read_parquet(into / "haplotypes.parquet")
        blank = table.with_columns(pl.when(where).then(None).otherwise(pl.col("ref")).alias("ref"))
        assert blank["ref"].null_count() > 0
        blank.write_parquet(into / "haplotypes.parquet")
        return probe_local(into, "cyp2c19_open_position")

    def test_a_reference_letter_another_line_of_the_position_states_is_used_and_the_gene_called_as_before(
        self, c19_open_dir: Path, c19_open_info: ModuleInfo, tmp_path: Path
    ) -> None:
        """*1's line at rs3758581 loses its `ref`; *38's line at the same position still states A."""
        info = self._blanked(c19_open_dir, tmp_path / "one", (pl.col("haplotype_name") == "*1"))
        whole = load_phenotype_definition("cyp2c19_open_position", c19_open_info).genes["CYP2C19"]
        gene = load_phenotype_definition("cyp2c19_open_position", info).genes["CYP2C19"]
        assert gene.definition_unread == []
        assert (gene.haplotype_alleles, gene.site_meta) == (whole.haplotype_alleles, whole.site_meta)
        for observed, pair in TestOpenPositionsTable.CARRIERS:
            call = call_gene("m", gene, _evidence(gene, observed))
            assert (call.status, _pairs(call)) == ("called", {pair})

    def test_a_position_no_line_states_the_reference_of_withholds_the_gene(
        self, c19_open_dir: Path, tmp_path: Path
    ) -> None:
        """rs4244285 has one line, *2's, and it loses its `ref`: whether *1 is G there was never said."""
        info = self._blanked(c19_open_dir, tmp_path / "none", (pl.col("rsid") == "rs4244285"))
        gene = load_phenotype_definition("cyp2c19_open_position", info).genes["CYP2C19"]
        assert len(gene.definition_unread) == 1
        assert "reference letter at rs4244285, where it describes *2" in gene.definition_unread[0]
        assert C19_4244285 not in gene.site_meta and set(gene.haplotype_alleles) == {"*1", "*2", "*38"}
        call = call_gene("m", gene, _evidence(gene, {C19_3758581: ["G", "G"]}))
        assert (call.status, call.candidates, call.definition_unread) == ("not_assessable", [], gene.definition_unread)


class TestAnOpenRowThatCannotBePlaced:
    """An open row the compiler could not place (no coordinates) under an rsID no position of the gene carries.

    The 0.14.0 compiler writes such a row when `resolution.csv` does not place its rsID
    (`positional_rows_unjoinable`). It may be a position the gene reads under another rsID, where *2 would then
    read as the reference letter and a carrier be ruled out: the gene is withheld, with the reason.
    """

    NAME = "cyp2c19_open_position"

    def _module(self, tmp_path: Path, rsid: str) -> ModuleInfo:
        spec = tmp_path / "spec"
        shutil.copytree(FIXTURES_DIR / self.NAME, spec)
        (spec / "haplotype_open_positions.csv").write_text(
            f'haplotype_name,gene,rsid,allowed\n*2,CYP2C19,{rsid},"A,G"\n', encoding="utf-8")
        result = compile_module(spec, tmp_path / "out", resolve_with_ensembl=True, ensembl_cache=None)
        assert result.success, result.errors
        opened = pl.read_parquet(tmp_path / "out" / "haplotype_open_positions.parquet")
        assert opened.select("rsid", "chrom", "start").rows() == [(rsid, None, None)]     # as the compiler left it
        return probe_local(tmp_path / "out", self.NAME)

    def test_the_gene_is_withheld_with_the_reason(self, tmp_path: Path) -> None:
        info = self._module(tmp_path, "rs58973490")          # no position of the panel carries this rsID
        gene = load_phenotype_definition(self.NAME, info).genes["CYP2C19"]
        assert len(gene.definition_unread) == 1 and "rs58973490" in gene.definition_unread[0]
        vcf = _vcf([("10", 94842866, "A", "G", "1/1"), ("10", 94781859, "G", "A", "0/1")])
        path, called = call_phenotype_module(vcf, self.NAME, info, _wgs(vcf), tmp_path / "calls.parquet")
        row = pl.read_parquet(path).row(0, named=True)
        assert called == 0 and (row["status"], row["phenotype"], row["candidates"], row["drug_rows"]) == (
            "not_assessable", None, [], [])
        assert row["definition_unread"] == gene.definition_unread
        assert row["markers_seen"] == ["rs4244285 A on 1 copy, which marks *2", "rs3758581 G on 2 copies, which marks *1"]

    def test_the_same_row_under_the_position_s_own_rsid_is_placed_by_it(self, tmp_path: Path) -> None:
        info = self._module(tmp_path, "rs3758581")
        gene = load_phenotype_definition(self.NAME, info).genes["CYP2C19"]
        assert gene.definition_unread == [] and gene.haplotype_alleles["*2"][C19_3758581] == "[AG]"
        call = call_gene(self.NAME, gene, _evidence(gene, {C19_3758581: ["G", "G"], C19_4244285: ["A", "G"]}))
        assert (call.status, _pairs(call), call.definition_unread) == ("called", {("*1", "*2")}, [])


class TestAnOpenPositionNoLineNames:
    """An open position no `haplotypes` line names tells no haplotype apart, so it constrains nothing.

    Made a site of the gene, every other version had to show the reference letter there, and a *1/*2 carrier
    with another letter at it fitted no pair (the independent review, 2026-12-25).
    """

    NAME = "cyp2c19_open_position"

    def test_a_carrier_with_another_letter_there_keeps_their_pair(self, tmp_path: Path) -> None:
        spec = tmp_path / "spec"
        shutil.copytree(FIXTURES_DIR / self.NAME, spec)
        # *2 is open at rs12248560 (C or T), a position neither *1, *2 nor *38 has a line for.
        (spec / "haplotype_open_positions.csv").write_text(
            'haplotype_name,gene,rsid,chrom,start,ref,allowed\n*2,CYP2C19,rs12248560,10,94761900,C,"C,T"\n',
            encoding="utf-8")
        result = compile_module(spec, tmp_path / "out", resolve_with_ensembl=True, ensembl_cache=None)
        assert result.success, result.errors
        info = probe_local(tmp_path / "out", self.NAME)
        assert info.haplotype_open_positions_url is not None
        gene = load_phenotype_definition(self.NAME, info).genes["CYP2C19"]
        assert C19_12248560 not in gene.site_meta and gene.haplotype_alleles["*2"] == {C19_4244285: "A"}
        # One copy of *1's G at rs3758581, one of *2's A at rs4244285, and T on both copies at the open position.
        vcf = _vcf([("10", 94842866, "A", "G", "0/1"), ("10", 94781859, "G", "A", "0/1"),
                    ("10", 94761900, "C", "T", "1/1")])
        path, called = call_phenotype_module(vcf, self.NAME, info, _wgs(vcf), tmp_path / "calls.parquet")
        row = pl.read_parquet(path).row(0, named=True)
        assert called == 1 and (row["status"], row["phenotype"]) == ("called", "*1/*2")


class TestAnOpenRowNamingNoGene:
    """A row of the open table may leave its gene out; two genes can both have a `*2`."""

    ROW = {"haplotype_name": "*2", "gene": None, "rsid": "rs1", "chrom": "10", "start": 100, "ref": "C", "allowed": "C,T"}

    def test_it_goes_to_the_one_gene_with_a_haplotype_of_that_name(self) -> None:
        by_gene = phenotype_caller._open_rows_by_gene(
            "m", [self.ROW], {"CYP2C19": ["*1", "* 2"], "CYP2C9": ["*1", "*3"]})
        assert by_gene == {"CYP2C19": [self.ROW], "CYP2C9": []}

    def test_it_is_left_out_where_several_genes_have_that_name(self) -> None:
        stated = {**self.ROW, "gene": "cyp2c9", "haplotype_name": "*3"}
        by_gene = phenotype_caller._open_rows_by_gene(
            "m", [self.ROW, stated], {"CYP2C19": ["*1", "*2"], "CYP2C9": ["*2", "*3"]})
        assert by_gene == {"CYP2C19": [], "CYP2C9": [stated]}      # a row stating its gene is not touched

    def test_a_name_no_gene_has_and_a_gene_nothing_defines_are_left_out(self) -> None:
        rows = [{**self.ROW, "haplotype_name": "*9"}, {**self.ROW, "gene": "NAT2"}]
        assert phenotype_caller._open_rows_by_gene("m", rows, {"CYP2C19": ["*2"]}) == {"CYP2C19": []}

    @pytest.mark.parametrize(("second_gene", "star2_at_open"), [(False, "[AG]"), (True, None)])
    def test_through_the_loader_on_a_compiled_module(
        self, c19_open_dir: Path, tmp_path: Path, second_gene: bool, star2_at_open: str | None
    ) -> None:
        """The compiled CYP2C19 panel with its open row's gene blanked, alone and beside a CYP2C9 with its own *2."""
        copy = tmp_path / "geneless"
        shutil.copytree(c19_open_dir, copy)
        opened = pl.read_parquet(copy / "haplotype_open_positions.parquet")
        opened.with_columns(pl.lit(None, dtype=pl.String).alias("gene")).write_parquet(
            copy / "haplotype_open_positions.parquet")
        if second_gene:
            table = pl.read_parquet(copy / "haplotypes.parquet")
            pl.concat([table, table.with_columns(pl.lit("CYP2C9").alias("gene"))]).write_parquet(
                copy / "haplotypes.parquet")
            pairs = pl.read_parquet(copy / "diplotypes.parquet")
            pl.concat([pairs, pairs.with_columns(pl.lit("CYP2C9").alias("gene"))]).write_parquet(
                copy / "diplotypes.parquet")
        genes = load_phenotype_definition("cyp2c19_open_position", probe_local(copy, "cyp2c19_open_position")).genes
        assert set(genes) == ({"CYP2C19", "CYP2C9"} if second_gene else {"CYP2C19"})
        for gene in genes.values():
            assert gene.haplotype_alleles["*2"].get(C19_3758581) == star2_at_open


class TestASetAsideReadingIsShownNotUsed:
    """A site whose only record the quality filter dropped stays unread, and carries that record's numbers."""

    def _dropped(self, start: int, qual: float, alt: str = "A") -> dict:
        return {"chrom": "10", "start": start, "ref": "G", "alt": alt, "qual": qual, "filter": "PASS",
                "GT": "0/1", "GQ": 12, "DP": 33, "AD": [25, 8]}

    def test_the_numbers_ride_on_the_unread_site_and_change_no_call(self) -> None:
        gene = _cyp2c19("[AG]")
        start = int(C19_4244285.split(":")[1])
        dropped = pl.DataFrame(
            [self._dropped(start, 3.0, "T"), self._dropped(start, 12.4), self._dropped(start + 5, 9.0)],
            schema_overrides={"start": pl.UInt32, "GQ": pl.Int32, "DP": pl.Int32, "AD": pl.List(pl.Int32)},
        ).lazy()
        vcf = _vcf([("10", int(C19_3758581.split(":")[1]), "A", "G", "1/1")])
        context = _wgs(vcf)
        plain = gather_site_evidence(vcf, gene, context)
        shown = gather_site_evidence(vcf, gene, context, dropped)
        strip = lambda evidence: [e.model_copy(update={"dropped": None}) for e in evidence]
        assert strip(shown) == plain                                   # nothing but the numbers differs
        by_key = {f"{e.chrom}:{e.start}": e for e in shown}
        site = by_key[C19_4244285]
        # The fixture's three calls are no genome, so nothing is restored and the site is simply unread.
        assert (site.evidence, site.observed) == ("no_call", None)
        assert (site.dropped["qual"], site.dropped["alt"], site.dropped["DP"], site.dropped["AD"]) == (12.4, "A", 33, [25, 8])
        assert all(e.dropped is None for k, e in by_key.items() if k != C19_4244285)
        assert call_gene("m", gene, shown).status == call_gene("m", gene, plain).status

    def test_it_is_written_to_the_parquet_and_read_back(self, tmp_path: Path) -> None:
        from just_dna_pipelines.annotation.phenotype_caller import _write_calls

        gene = _cyp2c19("[AG]")
        evidence = _evidence(gene, {C19_3758581: ["G", "G"], C19_12248560: "restored"})
        evidence = [e.model_copy(update={"dropped": self._dropped(e.start, 12.4) | {"chrom": None, "start": None}})
                    if f"{e.chrom}:{e.start}" == C19_4244285 else e for e in evidence]
        _write_calls([call_gene("m", gene, evidence)], tmp_path / "m_phenotypes.parquet")
        [row] = pl.read_parquet(tmp_path / "m_phenotypes.parquet").to_dicts()
        sites = {s["start"]: s for s in row["sites"]}
        assert sites[int(C19_4244285.split(":")[1])]["dropped"]["qual"] == 12.4
        assert sites[int(C19_4244285.split(":")[1])]["dropped"]["AD"] == [25, 8]
        assert sites[int(C19_3758581.split(":")[1])]["dropped"] is None


def test_a_module_with_a_tab_of_its_own_shows_its_gene_types_there_and_the_shared_tab_links_to_them(tmp_path) -> None:
    """Anton, 2026-12-24: a module whose results include gene types shows them inside its own tab too. Its blocks move
    into a section labelled with the module's tab, and the shared tab keeps a link per result; every id stays one. (Such
    a page always has two sections, so it is always tabbed.)"""
    gene = _cyp_panel()
    ref_all = {_S1: ["G", "G"], _S2: ["G", "G"], _S3: ["C", "C"], _S4: ["G", "G"], _S5: ["A", "A"]}
    path = tmp_path / "drug_response_phenotypes.parquet"
    _write_calls([call_gene("drug_response", gene, _evidence(gene, ref_all))], path)
    manifest = SimpleNamespace(modules=[SimpleNamespace(module="drug_response", kind="variant", phenotypes_path=str(path))])
    mods = report_logic.build_phenotype_report_data(manifest, tmp_path, {})
    anchor = mods[0]["anchor"]
    assert anchor == "module-drug_response-pairs"
    html = report_logic.report_environment().get_template("longevity_report.html.j2").render(
        report_title="t", report_description="d", preview_row_limit=10, user_name="t", sample_name="s",
        longevity=None, pgx_modules=[], phenotype_modules=mods, credits=[],
        other_modules=[{"module_name": "drug_response", "display_name": "Drug Panel", "variants": [], "summary": {}}],
        module_provenance=[], module_exclusions=[], module_display_names={})
    ids = re.findall(r'\sid="([^"]+)"', html)
    assert len(ids) == len(set(ids)), sorted(i for i in set(ids) if ids.count(i) > 1)
    sections = re.split(r"(?=<section )", html)
    holder = next(s for s in sections if f'id="{anchor}"' in s)
    shared = next(s for s in sections if 'id="phenotypes"' in s)
    assert 'data-tab-label="Drug Panel"' in holder.split(">", 1)[0]
    assert holder is not shared and 'id="phenotype-CYP2C19"' in holder
    assert f'href="#{anchor}"' in shared and 'href="#phenotype-CYP2C19"' in shared
    assert "These results sit in the" in shared
