"""An indel the file spells at another position than the module is still read (`annotation.indel_spelling`).

Inside a repeat one deletion or insertion has several valid spellings. The per-position engine joined on
position and `ref`, so a carrier whose file wrote the other spelling read as not listed, and on a whole-genome
file the module's reference row was then inferred for them. Every engine case below runs the real
`annotate_vcf_with_module_weights` on a module written at test time and a sample frame in the normalized
parquet's shape; the cases need nothing of the new module to run, so each can be shown failing on the engine
as it was.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import polars as pl
import pytest
from just_prs.prs import GenotypeInputMode

from just_dna_pipelines.annotation.hf_logic import annotate_vcf_with_module_weights
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.restoration import (
    EVIDENCE_CALLED,
    EVIDENCE_COLUMN,
    EVIDENCE_RESTORED,
    CallsetScope,
    RestorationContext,
    site_coverage,
)

MODULE = "panel"

# The dog's ABCB1 deletion (four bases, in a repeat), as the module writes it: left-aligned.
ABCB1 = ("14", 13726593, "GCTAT", "G")
# The same deletion two bases on, as a file may write it: 593-599 reads GCTATCT either way.
ABCB1_SHIFTED = (13726595, "TATCT", "T")


def _lead(tmp_path: Path, sites: list[tuple[str, int, str, str]]) -> ModuleInfo:
    """A weights-led module with three rows per site: no copy, one copy and two copies of its ALT."""
    rows = [
        {"module": MODULE, "chrom": chrom, "start": start, "ref": ref, "alts": [alt], "genotype": genotype,
         "conclusion": f"{copies} of {chrom}:{start} {ref}>{alt}", "locus_count": 1}
        for chrom, start, ref, alt in sites
        for copies, genotype in (("no copy", [ref, ref]), ("one copy", sorted([ref, alt])), ("two copies", [alt, alt]))
    ]
    lead = tmp_path / "weights.parquet"
    pl.DataFrame(rows, schema_overrides={"start": pl.UInt32, "locus_count": pl.UInt32}).write_parquet(lead)
    return ModuleInfo(name=MODULE, repo_id="org/repo", path=str(tmp_path), weights_url=str(lead))


def _sample(records: list[tuple[str, int, str, str, list[str]]]) -> pl.LazyFrame:
    """Sample records as the normalized parquet holds them: ALTs joined with `|`, the genotype sorted."""
    return pl.DataFrame(
        {
            "chrom": [r[0] for r in records],
            "start": [r[1] for r in records],
            "end": [r[1] + len(r[2]) - 1 for r in records],
            "ref": [r[2] for r in records],
            "alt": [r[3] for r in records],
            "DP": [30] * len(records),
            "genotype": [sorted(r[4]) for r in records],
        },
        schema={"chrom": pl.String, "start": pl.UInt32, "end": pl.UInt32, "ref": pl.String, "alt": pl.String,
                "DP": pl.Int32, "genotype": pl.List(pl.String)},
    ).lazy()


def _context(called: list[tuple[str, int]], dropped: Optional[list[tuple[str, int]]] = None) -> RestorationContext:
    """A whole-genome, variant-only callset: restoration is on, and every site named has a call nearby."""
    def sites(pairs: list[tuple[str, int]]) -> pl.DataFrame:
        return pl.DataFrame({"chrom": [p[0] for p in pairs], "start": [p[1] for p in pairs]},
                            schema={"chrom": pl.String, "start": pl.UInt32}).sort("chrom", "start")

    return RestorationContext(
        called_sites=sites(called), mode=GenotypeInputMode.VARIANT_ONLY, scope=CallsetScope.WGS,
        scope_reason="test", max_flank_bp=10_000,
        filtered_out_sites=sites(dropped) if dropped else None,
    )


def _run(tmp_path: Path, info: ModuleInfo, sample: pl.LazyFrame,
         context: Optional[RestorationContext] = None) -> pl.DataFrame:
    out, _, _ = annotate_vcf_with_module_weights(
        sample, MODULE, tmp_path / "out.parquet", module_info=info, restoration=context
    )
    return pl.read_parquet(out)


def _matched(result: pl.DataFrame) -> list[tuple[int, str]]:
    rows = result.filter(pl.col("module").is_not_null()).sort("start", "conclusion")
    return [(start, conclusion.split(" of ")[0]) for start, conclusion in rows.select("start", "conclusion").iter_rows()]


class TestTheAbcb1Deletion:
    @pytest.mark.parametrize("genotype,copies", [(["TATCT", "T"], "one copy"), (["T", "T"], "two copies")])
    def test_the_shifted_spelling_is_read_as_the_module_s_row(self, tmp_path, genotype, copies):
        start, ref, alt = ABCB1_SHIFTED
        result = _run(tmp_path, _lead(tmp_path, [ABCB1]), _sample([("14", start, ref, alt, genotype)]))

        assert _matched(result) == [(ABCB1[1], copies)]
        row = result.filter(pl.col("module").is_not_null()).row(0, named=True)
        # shown in the module's spelling, the file's own kept beside it
        assert (row["ref"], row["alt"]) == (ABCB1[2], ABCB1[3])
        assert (row["file_start"], row["file_ref"], row["file_alt"]) == (start, ref, alt)
        assert row["file_genotype"] == sorted(genotype)
        assert row[EVIDENCE_COLUMN] == EVIDENCE_CALLED

    @pytest.mark.parametrize("genotype,copies", [(["GCTAT", "G"], "one copy"), (["G", "G"], "two copies")])
    def test_the_left_aligned_spelling_is_read_as_before_with_no_file_spelling_columns(self, tmp_path, genotype, copies):
        chrom, start, ref, alt = ABCB1
        result = _run(tmp_path, _lead(tmp_path, [ABCB1]), _sample([(chrom, start, ref, alt, genotype)]))

        assert _matched(result) == [(start, copies)]
        assert not [name for name in result.columns if name.startswith("file_")]


class TestHumanRepeats:
    def test_a_deletion_in_a_run_of_one_letter(self, tmp_path):
        """Module `CAAA>CAA` at 100; the file removes the same A as `AA>A` at 102. Both leave CAA."""
        info = _lead(tmp_path, [("7", 100, "CAAA", "CAA")])
        result = _run(tmp_path, info, _sample([("7", 102, "AA", "A", ["AA", "A"])]))
        assert _matched(result) == [(100, "one copy")]

    def test_a_deletion_in_a_two_letter_repeat(self, tmp_path):
        """Module `GCACA>GCA` at 200; the file writes `ACA>A` at 202. Both leave GCA."""
        info = _lead(tmp_path, [("2", 200, "GCACA", "GCA")])
        result = _run(tmp_path, info, _sample([("2", 202, "ACA", "A", ["A", "A"])]))
        assert _matched(result) == [(200, "two copies")]

    def test_an_insertion(self, tmp_path):
        """Module `TAC>TACAC` at 300; the file writes `C>CAC` at 302. Both give TACAC."""
        info = _lead(tmp_path, [("5", 300, "TAC", "TACAC")])
        result = _run(tmp_path, info, _sample([("5", 302, "C", "CAC", ["C", "CAC"])]))
        assert _matched(result) == [(300, "one copy")]
        assert result.filter(pl.col("module").is_not_null())["genotype"].to_list() == [["TAC", "TACAC"]]


class TestWhatMustNotMatch:
    def test_another_deletion_of_the_same_size_at_the_same_distance(self, tmp_path):
        """`TATGG>T` at 595 also removes four bases two bases on, and leaves GCT where the module's leaves GGG."""
        result = _run(tmp_path, _lead(tmp_path, [ABCB1]),
                      _sample([("14", ABCB1_SHIFTED[0], "TATGG", "T", ["T", "TATGG"])]))
        assert _matched(result) == []
        assert not [name for name in result.columns if name.startswith("file_")]

    def test_the_same_letters_removed_where_the_reference_between_is_not_a_repeat(self):
        """One T removed at 100 and one at 108: the A at 108 would have to be a T for these to be one change."""
        from just_dna_pipelines.annotation.indel_spelling import compare_events, site_allele_for

        site = {"ref": "AT", "alleles": {"AT", "A"}}
        assert compare_events(100, "AT", "A", 108, "AT", "A") == "different"
        assert site_allele_for(site, 100, 108, "AT", "A") is None
        # the phenotype caller's tolerance still takes it: the open fault CLAUDE.md names
        assert site_allele_for(site, 100, 108, "AT", "A", letters_suffice=True) == "A"

    def test_a_snv_site_is_never_looked_for_elsewhere(self, tmp_path):
        from just_dna_pipelines.annotation.indel_spelling import NO_RESPELLINGS, find_respellings

        info = _lead(tmp_path, [("1", 500, "A", "G")])
        sample = _sample([("1", 502, "A", "G", ["A", "G"]), ("1", 503, "AT", "A", ["A", "AT"])])
        assert find_respellings(sample, pl.scan_parquet(info.weights_url)) is NO_RESPELLINGS
        assert _matched(_run(tmp_path, info, sample)) == []

    def test_two_records_that_could_each_be_the_site_are_refused_with_the_reason(self, tmp_path):
        """`AA>A` at 101 and at 102 are both the module's `CAAA>CAA`: none is picked, and the site is not inferred."""
        from just_dna_pipelines.annotation.indel_spelling import NOT_UNIQUE, find_respellings

        info = _lead(tmp_path, [("7", 100, "CAAA", "CAA")])
        sample = _sample([("7", 101, "AA", "A", ["AA", "A"]), ("7", 102, "AA", "A", ["AA", "A"])])
        result = _run(tmp_path, info, sample, _context([("7", 101), ("7", 102)]))
        assert result.filter(pl.col("module").is_not_null()).height == 0

        found = find_respellings(sample, pl.scan_parquet(info.weights_url))
        assert found.refused.select("start", "reason").rows() == [(100, NOT_UNIQUE)]
        assert found.refused["candidates"].item() == "7:101 AA>A; 7:102 AA>A"

    def test_one_record_that_may_be_the_site_but_is_not_shown_to_be_is_refused(self, tmp_path):
        """Module `CA>C` at 100, file `AA>A` at 105: the same change only if 102-104 are all A, which no one says."""
        from just_dna_pipelines.annotation.indel_spelling import NOT_SHOWN, compare_events, find_respellings

        assert compare_events(100, "CA", "C", 105, "AA", "A") == "unproven"
        info = _lead(tmp_path, [("7", 100, "CA", "C")])
        sample = _sample([("7", 105, "AA", "A", ["AA", "A"])])
        result = _run(tmp_path, info, sample, _context([("7", 105)]))
        assert result.filter(pl.col("module").is_not_null()).height == 0, "neither a carrier nor an inferred non-carrier"

        found = find_respellings(sample, pl.scan_parquet(info.weights_url))
        assert found.refused.select("start", "reason").rows() == [(100, NOT_SHOWN)]


class TestMultiAllelicRecords:
    def test_the_alt_that_is_the_site_s_event_is_read_and_the_other_kept_as_written(self, tmp_path):
        start, ref, alt = ABCB1_SHIFTED
        other = "TATCTATCT"
        info = _lead(tmp_path, [ABCB1])

        one_copy = _run(tmp_path, info, _sample([("14", start, ref, f"{alt}|{other}", [ref, alt])]))
        assert _matched(one_copy) == [(ABCB1[1], "one copy")]

        # one copy of the deletion beside another insertion: a genotype the module has no row for
        both = _run(tmp_path, info, _sample([("14", start, ref, f"{alt}|{other}", [alt, other])]))
        assert _matched(both) == []
        at_site = both.filter(pl.col("start") == ABCB1[1])
        assert at_site["genotype"].to_list() == [sorted([ABCB1[3], other])]
        assert at_site["file_alt"].to_list() == [f"{alt}|{other}"]


class TestRestorationNeverFiresOnARespelledCarrier:
    def test_a_carrier_under_the_other_spelling_is_called_not_inferred_as_reference(self, tmp_path):
        start, ref, alt = ABCB1_SHIFTED
        result = _run(tmp_path, _lead(tmp_path, [ABCB1]), _sample([("14", start, ref, alt, [ref, alt])]),
                      _context([("14", start)]))

        rows = result.filter(pl.col("module").is_not_null())
        assert rows.select("conclusion", EVIDENCE_COLUMN).rows() == [
            (f"one copy of 14:{ABCB1[1]} GCTAT>G", EVIDENCE_CALLED)
        ]
        assert EVIDENCE_RESTORED not in result[EVIDENCE_COLUMN].to_list()

    def test_a_site_with_nothing_of_its_shape_near_is_still_restored(self, tmp_path):
        """The gate is the respelling, not the indel: an SNV call two bases on leaves the reference row inferred."""
        result = _run(tmp_path, _lead(tmp_path, [ABCB1]), _sample([("14", 13726595, "T", "C", ["C", "T"])]),
                      _context([("14", 13726595)]))
        rows = result.filter(pl.col("module").is_not_null())
        assert rows.select("conclusion", EVIDENCE_COLUMN).rows() == [
            (f"no copy of 14:{ABCB1[1]} GCTAT>G", EVIDENCE_RESTORED)
        ]

    def test_a_respelled_record_the_quality_filter_dropped_blocks_restoration_and_says_so(self, tmp_path):
        from just_dna_pipelines.annotation.hf_logic import _normalize_lead_genotype
        from just_dna_pipelines.annotation.indel_spelling import find_respellings

        start, ref, alt = ABCB1_SHIFTED
        info = _lead(tmp_path, [ABCB1])
        lead = _normalize_lead_genotype(pl.scan_parquet(info.weights_url))
        sample = _sample([("14", 13720000, "A", "G", ["A", "G"])])
        dropped = _sample([("14", start, ref, alt, [ref, alt])])
        context = _context([("14", 13720000)], dropped=[("14", start)])

        found = find_respellings(sample, lead, dropped)
        assert found.set_aside.rows() == [("14", ABCB1[1])]
        # a dropped record at the site's own position is the filter's own record of it, not a respelling
        at_site = _sample([("14", ABCB1[1], ABCB1[2], ABCB1[3], [ABCB1[2], ABCB1[3]])])
        assert find_respellings(sample, lead, at_site).set_aside.height == 0
        out, _, _ = annotate_vcf_with_module_weights(
            sample, MODULE, tmp_path / "out.parquet", module_info=info, restoration=context, respellings=found
        )
        assert pl.read_parquet(out).filter(pl.col("module").is_not_null()).height == 0
        coverage = site_coverage(lead, pl.scan_parquet(out), context, respellings=found)
        assert (coverage["read"], coverage["quality_filtered"]) == (0, 1)

        # without the dropped records the engine cannot know, and the reference row is inferred as before
        unseen = _run(tmp_path, info, sample, context)
        assert unseen.filter(pl.col("module").is_not_null())[EVIDENCE_COLUMN].to_list() == [EVIDENCE_RESTORED]


class TestCoverageReasonsStayTrue:
    def _coverage(self, tmp_path: Path, info: ModuleInfo, sample: pl.LazyFrame, called: list[tuple[str, int]]) -> dict:
        from just_dna_pipelines.annotation.hf_logic import _normalize_lead_genotype
        from just_dna_pipelines.annotation.indel_spelling import find_respellings

        lead = _normalize_lead_genotype(pl.scan_parquet(info.weights_url))
        context = _context(called)
        found = find_respellings(sample, lead)
        out, _, _ = annotate_vcf_with_module_weights(
            sample, MODULE, tmp_path / "out.parquet", module_info=info, restoration=context, respellings=found
        )
        reasons = tmp_path / "unread.parquet"
        coverage = site_coverage(lead, pl.scan_parquet(out), context, reasons_path=reasons, respellings=found)
        assert sum(v for k, v in coverage.items() if k not in ("sites", "read", "called")) == coverage["sites"] - coverage["read"]
        return {**coverage, "_reasons": pl.read_parquet(reasons).select("start", "reason").rows()}

    def test_a_respelled_site_is_read_and_counts_as_called(self, tmp_path):
        start, ref, alt = ABCB1_SHIFTED
        coverage = self._coverage(tmp_path, _lead(tmp_path, [ABCB1]),
                                  _sample([("14", start, ref, alt, [ref, alt])]), [("14", start)])
        assert (coverage["sites"], coverage["read"], coverage["called"]) == (1, 1, 1)

    def test_a_respelled_genotype_the_module_has_no_row_for_is_another_genotype(self, tmp_path):
        start, ref, alt = ABCB1_SHIFTED
        coverage = self._coverage(tmp_path, _lead(tmp_path, [ABCB1]),
                                  _sample([("14", start, ref, f"{alt}|TATCTATCT", [alt, "TATCTATCT"])]), [("14", start)])
        assert coverage["_reasons"] == [(ABCB1[1], "other_genotype")]
        assert coverage["called"] == 1

    def test_a_refused_site_says_a_nearby_indel_was_not_resolved(self, tmp_path):
        coverage = self._coverage(
            tmp_path, _lead(tmp_path, [("7", 100, "CAAA", "CAA")]),
            _sample([("7", 101, "AA", "A", ["AA", "A"]), ("7", 102, "AA", "A", ["AA", "A"])]),
            [("7", 101), ("7", 102)],
        )
        assert coverage["_reasons"] == [(100, "nearby_indel_unresolved")]
        assert coverage["called"] == 0


class TestOneDefinition:
    """`compare_events` is the proof both engines ask; these hold it to an independent check on a made-up reference."""

    REFERENCE = "TTGCACACACAGGAAAAAAACGTTAGCTATCTATCTGG"

    @staticmethod
    def _apply(reference: str, start: int, ref: str, alt: str) -> str:
        assert reference[start:start + len(ref)] == ref
        return reference[:start] + alt + reference[start + len(ref):]

    def test_every_pair_of_small_indels_is_judged_as_applying_them_to_the_reference_judges(self):
        from just_dna_pipelines.annotation.indel_spelling import compare_events

        reference = self.REFERENCE
        spellings = [
            (start, reference[start:start + size + 1], reference[start] + inserted)
            for start in range(len(reference) - 5)
            for size in (0, 1, 2, 4)
            for inserted in (("",) if size else ("A", "CA", "TCTA"))
        ]
        verdicts = {"same": 0, "different": 0, "unproven": 0}
        for a in spellings:
            for b in spellings:
                if a == b or abs(a[0] - b[0]) > 10:
                    continue
                truth = self._apply(reference, *a) == self._apply(reference, *b)
                verdict = compare_events(*a, *b)
                verdicts[verdict] += 1
                # a proof is never wrong in either direction; "unproven" is allowed to be either
                assert verdict != "same" or truth, (a, b)
                assert verdict != "different" or not truth, (a, b)
                assert compare_events(*b, *a) == verdict
        assert all(verdicts.values()), verdicts

    def test_the_phenotype_caller_asks_the_same_functions(self):
        from just_dna_pipelines.annotation import indel_spelling, phenotype_caller

        for name in ("window_candidates", "window_verdict", "translate", "is_indel_site", "INDEL_WINDOW_BP"):
            assert getattr(phenotype_caller, name) is getattr(indel_spelling, name)
        for gone in ("_same_event", "_site_allele_for", "_translate", "_is_indel_site"):
            assert not hasattr(phenotype_caller, gone), "a second definition beside the shared one"


class TestTheReportSaysHowTheFileWroteIt:
    def test_a_respelled_row_names_the_file_s_own_spelling_and_any_other_row_names_none(self):
        from just_dna_pipelines.annotation.report_logic import file_spelling, report_environment

        respelled = {"chrom": "14", "start": 13726593, "ref": "GCTAT", "file_start": 13726595,
                     "file_ref": "TATCT", "file_alt": "T|TATCTATCT"}
        assert file_spelling(respelled) == "14:13726595 TATCT>T,TATCTATCT"
        assert file_spelling({"chrom": "14", "start": 13726593, "ref": "GCTAT", "file_start": None}) is None
        assert file_spelling({"chrom": "14", "start": 13726593, "ref": "GCTAT"}) is None

        macro = report_environment().get_template("longevity_report.html.j2").module.variant_detail_table
        shown = str(macro({"conclusion": "c", "direction": "risk", "file_spelling": file_spelling(respelled)}, "s"))
        plain = str(macro({"conclusion": "c", "direction": "risk", "file_spelling": None}, "s"))
        assert "As your file writes it" in shown and "14:13726595 TATCT&gt;T,TATCTATCT" in shown
        assert "As your file writes it" not in plain
