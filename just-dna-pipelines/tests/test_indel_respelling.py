"""An indel the file spells at another position than the module is still read (`annotation.indel_spelling`).

Inside a repeat one deletion or insertion has several valid spellings. The per-position engine joined on
position and `ref`, so a carrier whose file wrote the other spelling read as not listed, and on a whole-genome
file the module's reference row was then inferred for them. Every engine case below runs the real
`annotate_vcf_with_module_weights` on a module written at test time and a sample frame in the normalized
parquet's shape; on the engine as it was, the shifted spellings match nothing and the carrier's reference row is inferred.
"""

from __future__ import annotations

import dataclasses
import random
from pathlib import Path
from typing import Optional

import polars as pl
import pytest
from just_prs.prs import GenotypeInputMode

from just_dna_pipelines.annotation import compare_report, indel_spelling, phenotype_caller
from just_dna_pipelines.annotation.hf_logic import _normalize_lead_genotype, annotate_vcf_with_module_weights
from just_dna_pipelines.annotation.hf_modules import ModuleInfo
from just_dna_pipelines.annotation.indel_spelling import (
    DROPPED_NOT_SHOWN,
    NO_RESPELLINGS,
    NOT_SHOWN,
    NOT_UNIQUE,
    compare_events,
    find_respellings,
    site_allele_for,
)
from just_dna_pipelines.annotation.report_logic import (
    _build_variant,
    apply_directionality,
    file_spelling,
    report_environment,
)
from just_dna_pipelines.annotation.restoration import (
    CHIP_REFUSAL,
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
        site = {"ref": "AT", "alleles": {"AT", "A"}}
        assert compare_events(100, "AT", "A", 108, "AT", "A") == "different"
        assert site_allele_for(site, 100, 108, "AT", "A") is None
        # the phenotype caller's tolerance still takes it: the open fault CLAUDE.md names
        assert site_allele_for(site, 100, 108, "AT", "A", letters_suffice=True) == "A"

    def test_a_snv_site_is_never_looked_for_elsewhere(self, tmp_path):
        info = _lead(tmp_path, [("1", 500, "A", "G")])
        sample = _sample([("1", 502, "A", "G", ["A", "G"]), ("1", 503, "AT", "A", ["A", "AT"])])
        assert find_respellings(sample, pl.scan_parquet(info.weights_url)) is NO_RESPELLINGS
        assert _matched(_run(tmp_path, info, sample)) == []

    def test_two_records_that_could_each_be_the_site_are_refused_with_the_reason(self, tmp_path):
        """`AA>A` at 101 and at 102 are both the module's `CAAA>CAA`: none is picked, and the site is not inferred."""
        info = _lead(tmp_path, [("7", 100, "CAAA", "CAA")])
        sample = _sample([("7", 101, "AA", "A", ["AA", "A"]), ("7", 102, "AA", "A", ["AA", "A"])])
        result = _run(tmp_path, info, sample, _context([("7", 101), ("7", 102)]))
        assert result.filter(pl.col("module").is_not_null()).height == 0

        found = find_respellings(sample, pl.scan_parquet(info.weights_url))
        assert found.refused.select("start", "reason").rows() == [(100, NOT_UNIQUE)]
        assert found.refused["candidates"].item() == "7:101 AA>A; 7:102 AA>A"

    def test_one_record_that_may_be_the_site_but_is_not_shown_to_be_is_refused(self, tmp_path):
        """Module `CA>C` at 100, file `AA>A` at 105: the same change only if 102-104 are all A, which no one says."""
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

    def _dropped_run(self, tmp_path: Path, info: ModuleInfo, dropped_record: tuple[str, int, str, str, list[str]],
                     far_call: int) -> tuple[indel_spelling.Respellings, pl.DataFrame, dict]:
        """A sample whose only record near the site was dropped by the quality filter: the findings, the
        engine's output and the coverage, with the dropped calls passed as a run passes them."""
        lead = _normalize_lead_genotype(pl.scan_parquet(info.weights_url))
        chrom = dropped_record[0]
        sample = _sample([(chrom, far_call, "A", "G", ["A", "G"])])
        context = _context([(chrom, far_call)], dropped=[(chrom, dropped_record[1])])
        found = find_respellings(sample, lead, _sample([dropped_record]))
        out, _, _ = annotate_vcf_with_module_weights(
            sample, MODULE, tmp_path / "out.parquet", module_info=info, restoration=context, respellings=found
        )
        reasons = tmp_path / "unread.parquet"
        coverage = site_coverage(lead, pl.scan_parquet(out), context, reasons_path=reasons, respellings=found)
        return found, pl.read_parquet(out), {**coverage, "_reasons": pl.read_parquet(reasons).select("start", "reason").rows()}

    def test_a_dropped_record_shown_to_be_the_event_blocks_restoration_as_quality_filtered(self, tmp_path):
        start, ref, alt = ABCB1_SHIFTED
        info = _lead(tmp_path, [ABCB1])
        found, result, coverage = self._dropped_run(tmp_path, info, ("14", start, ref, alt, [ref, alt]), 13720000)

        assert found.set_aside.rows() == [("14", ABCB1[1])] and found.refused.height == 0
        assert result.filter(pl.col("module").is_not_null()).height == 0, "neither read nor inferred"
        assert coverage["_reasons"] == [(ABCB1[1], "quality_filtered")]

        lead = _normalize_lead_genotype(pl.scan_parquet(info.weights_url))
        sample = _sample([("14", 13720000, "A", "G", ["A", "G"])])
        # a dropped record at the site's own position is the filter's own record of it, not a respelling
        at_site = _sample([("14", ABCB1[1], ABCB1[2], ABCB1[3], [ABCB1[2], ABCB1[3]])])
        assert find_respellings(sample, lead, at_site).set_aside.height == 0
        # without the dropped records the engine cannot know, and the reference row is inferred as before
        unseen = _run(tmp_path, info, sample, _context([("14", 13720000)], dropped=[("14", start)]))
        assert unseen.filter(pl.col("module").is_not_null())[EVIDENCE_COLUMN].to_list() == [EVIDENCE_RESTORED]

    def test_a_dropped_record_only_possibly_the_event_blocks_restoration_as_unresolved(self, tmp_path):
        """Module `CA>C` at 100, a dropped `AA>A` at 105: "read here, not clearly enough" would claim it is this
        change, which nothing shows. It is not inferred as reference either."""
        info = _lead(tmp_path, [("7", 100, "CA", "C")])
        found, result, coverage = self._dropped_run(tmp_path, info, ("7", 105, "AA", "A", ["AA", "A"]), 5000)

        assert found.set_aside.height == 0
        assert found.refused.select("start", "reason", "candidates").rows() == [(100, DROPPED_NOT_SHOWN, "7:105 AA>A")]
        assert result.filter(pl.col("module").is_not_null()).height == 0, "neither read nor inferred"
        assert coverage["_reasons"] == [(100, "nearby_indel_unresolved")]
        assert coverage["quality_filtered"] == 0


class TestCoverageReasonsStayTrue:
    def _coverage(self, tmp_path: Path, info: ModuleInfo, sample: pl.LazyFrame, called: list[tuple[str, int]]) -> dict:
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


def _made_up_reference(rng: random.Random, length: int = 60) -> str:
    """Stretches of repeats of period one to four between short stretches of anything."""
    parts: list[str] = []
    while sum(map(len, parts)) < length:
        if rng.random() < 0.6:
            period = rng.randint(1, 4)
            unit = "".join(rng.choice("ACGT") for _ in range(period))
            parts.append(unit * rng.randint(2, 8) + unit[: rng.randint(0, period - 1)])
        else:
            parts.append("".join(rng.choice("ACGT") for _ in range(rng.randint(1, 6))))
    return "".join(parts)


def _some_spelling(rng: random.Random, reference: str, near: Optional[int] = None) -> tuple[int, str, str]:
    """A change of length somewhere in the reference: a deletion or insertion anchored on the left, an insertion
    after the first base, a deletion anchored on the right, or letters replaced by another number of letters; the
    `ref` is one to nine bases, so often padded well past the change."""
    while True:
        start = rng.randint(1, len(reference) - 12) if near is None else near + rng.randint(-10, 10)
        if not 1 <= start <= len(reference) - 12:
            continue
        size = rng.choice([1, 1, 2, 2, 3, 4, 5, 6, 9])
        ref = reference[start:start + size]
        kind = rng.random()
        if kind < 0.35:
            alt = ref[: rng.randint(1, max(1, size - 1))]
        elif kind < 0.6:
            copied = reference[start + size: start + size + rng.randint(1, 4)]
            alt = ref + (copied if rng.random() < 0.6 and copied else "".join(rng.choice("ACGT") for _ in range(rng.randint(1, 4))))
        elif kind < 0.75:
            alt = ref[0] + "".join(rng.choice("ACGT") for _ in range(rng.randint(1, 3))) + ref[1:]
        elif kind < 0.85:
            alt = ref[rng.randint(0, size - 1):]
        else:
            alt = "".join(rng.choice("ACGT") for _ in range(rng.randint(1, 7)))
        if len(alt) != len(ref):
            return start, ref, alt


def _applied(reference: str, start: int, ref: str, alt: str) -> str:
    assert reference[start:start + len(ref)] == ref
    return reference[:start] + alt + reference[start + len(ref):]


def _other_spellings(reference: str, spelling: tuple[int, str, str]) -> list[tuple[int, str, str]]:
    """Every other way to write the same change within ten bases with a `ref` of one to six bases, found by
    trying each start and length: what is left of the result before and after must be the reference's own."""
    result = _applied(reference, *spelling)
    change = len(spelling[2]) - len(spelling[1])
    found = []
    for start in range(max(1, spelling[0] - 10), min(len(reference) - 6, spelling[0] + 10) + 1):
        for size in range(1, 7):
            if size + change < 1:
                continue
            if result[:start] == reference[:start] and result[start + size + change:] == reference[start + size:]:
                other = (start, reference[start:start + size], result[start:start + size + change])
                if other != spelling:
                    found.append(other)
    return found


class TestOneDefinition:
    """`compare_events` is the proof both engines ask. Truth here is independent of it: each spelling applied to a
    reference the function never sees."""

    def test_a_proof_is_never_wrong_over_thousands_of_pairs_of_changes_in_repeats(self):
        """Deletions, insertions, right-anchored and padded spellings and replacements, in repeats of period one
        to four (the independent review's generator, 2026-12-25, with a fixed seed). `same` must be the same
        sequence, `different` must not be, and the answer must not depend on which spelling is the module's;
        `unproven` may be either, and is the price of reading no FASTA."""
        rng = random.Random(20261225)
        verdicts = {"same": 0, "different": 0, "unproven": 0}
        same_in_truth = 0
        for _ in range(150):
            reference = _made_up_reference(rng)
            for _ in range(30):
                a = _some_spelling(rng, reference)
                others = _other_spellings(reference, a)
                # a third of the pairs are one change written twice, where it can be; the rest are two changes
                b = rng.choice(others) if others and rng.random() < 0.33 else _some_spelling(rng, reference, near=a[0])
                if a == b:
                    continue
                truth = _applied(reference, *a) == _applied(reference, *b)
                verdict = compare_events(*a, *b)
                verdicts[verdict] += 1
                same_in_truth += truth
                assert verdict != "same" or truth, (reference, a, b)
                assert verdict != "different" or not truth, (reference, a, b)
                assert compare_events(*b, *a) == verdict, (reference, a, b)
                # lower case in a file is the same base
                assert compare_events(a[0], a[1].lower(), a[2].lower(), *b) == verdict
        assert sum(verdicts.values()) > 4000 and all(verdicts.values()), verdicts
        assert verdicts["same"] > 500, "the generator must make equal pairs often enough to test the proof"
        assert verdicts["same"] <= same_in_truth

    def test_a_record_whose_ref_contradicts_the_site_s_is_never_the_same_change(self):
        """Two spellings that overlap must name the same bases there: `GCTAT>G` and a record reading `TACCT` two
        bases on cannot both be this reference."""
        assert compare_events(100, "GCTAT", "G", 102, "TATCT", "T") == "same"
        assert compare_events(100, "GCTAT", "G", 102, "TACCT", "T") == "different"
        assert compare_events(100, "GCTAT", "G", 102, "TATCT", "TA") == "different"   # three bases removed, not four

    def test_the_phenotype_caller_asks_the_same_functions(self):
        for name in ("window_candidates", "window_verdict", "translate", "is_indel_site", "INDEL_WINDOW_BP"):
            assert getattr(phenotype_caller, name) is getattr(indel_spelling, name)
        for gone in ("_same_event", "_site_allele_for", "_translate", "_is_indel_site"):
            assert not hasattr(phenotype_caller, gone), "a second definition beside the shared one"


class TestTheReportSaysHowTheFileWroteIt:
    def test_a_respelled_row_names_the_file_s_own_spelling_and_any_other_row_names_none(self):
        respelled = {"chrom": "14", "start": 13726593, "ref": "GCTAT", "file_start": 13726595,
                     "file_ref": "TATCT", "file_alt": "T|TATCTATCT"}
        assert file_spelling(respelled) == "14:13726595 TATCT>T,TATCTATCT"
        assert file_spelling({"chrom": "14", "start": 13726593, "ref": "GCTAT", "file_start": None}) is None
        assert file_spelling({"chrom": "14", "start": 13726593, "ref": "GCTAT"}) is None

        macro = report_environment().get_template("longevity_report.html.j2").module.variant_detail_table
        shown = str(macro({"conclusion": "c", "direction": "risk", "file_spelling": file_spelling(respelled)}, "s"))
        plain = str(macro({"conclusion": "c", "direction": "risk", "file_spelling": None}, "s"))
        assert "As the file writes it" in shown and "14:13726595 TATCT&gt;T,TATCTATCT" in shown
        assert "As the file writes it" not in plain

    def test_a_comparison_joins_a_person_read_from_another_spelling_with_one_read_as_written(self):
        """One person's output has the file-spelling columns and the other's has not: the rows still meet at the
        module's position, and only the first carries the file's spelling."""
        base = {"rsid": None, "variant_key": "14:13726593:GCTAT:G", "gene": "ABCB1", "module": "m", "weight": 0.0,
                "state": "significant", "direction": "risk", "phenotype": "one copy", "chrom": "14",
                "start": 13726593, "ref": "GCTAT", "genotype": ["G", "GCTAT"]}
        respelled = _build_variant({**base, "file_start": 13726595, "file_ref": "TATCT", "file_alt": "T",
                                    "file_genotype": ["T", "TATCT"]}, {})
        as_written = _build_variant(dict(base), {})

        def module(rows: list[dict]) -> dict:
            return {"module_name": "m", "display_name": "M", "variants": rows,
                    "summary": {"total_variants": len(rows), "directional": apply_directionality(rows), "weighted": False,
                                "total_positive": 0, "total_negative": 0, "total_weight": 0.0}}

        merged = compare_report.merge_module([module([respelled]), module([as_written])], ["Rex", "Fido"])
        rows = merged["variants"]
        assert [(v["sample_label"], v["compare_kind"], v["genotype_str"]) for v in rows] == [
            ("Rex", "same", "G/GCTAT"), ("Fido", "same", "G/GCTAT")]
        assert [v["file_spelling"] for v in rows] == ["14:13726595 TATCT>T", None]
        positions = compare_report.compare_positions(rows, 2, ["Rex", "Fido"])
        assert len(positions) == 1, "one position for the two people, not one per spelling"


class TestAnArrayCallsetWithAShiftedIndel:
    """A VCF written from a chip export (`callset_type: array`) is a chip for restoration and a VCF for its
    records: an indel it spells at another position is read as any VCF's is, and nothing is inferred."""

    def _chip(self, called: list[tuple[str, int]]) -> RestorationContext:
        return dataclasses.replace(_context(called), chip_refused=CHIP_REFUSAL)

    def test_the_shifted_spelling_is_read_as_the_module_s_row_and_nothing_is_inferred(self, tmp_path):
        start, ref, alt = ABCB1_SHIFTED
        other_site = ("14", 20_000_000, "GA", "G")              # a second indel site, nothing of its shape near
        info = _lead(tmp_path, [ABCB1, other_site])
        sample = _sample([("14", start, ref, alt, [ref, alt])])
        context = self._chip([("14", start)])
        assert not context.enabled                              # a chip never restores
        lead = _normalize_lead_genotype(pl.scan_parquet(info.weights_url))
        found = find_respellings(sample, lead)
        out, _, _ = annotate_vcf_with_module_weights(
            sample, MODULE, tmp_path / "out.parquet", module_info=info, restoration=context, respellings=found)
        result = pl.read_parquet(out)
        rows = result.filter(pl.col("module").is_not_null())
        assert rows.select("conclusion", EVIDENCE_COLUMN).rows() == [(f"one copy of 14:{ABCB1[1]} GCTAT>G", EVIDENCE_CALLED)]
        assert (rows["file_start"][0], rows["file_ref"][0], rows["file_alt"][0]) == (start, ref, alt)
        assert EVIDENCE_RESTORED not in result[EVIDENCE_COLUMN].to_list()
        reasons = tmp_path / "unread.parquet"
        coverage = site_coverage(lead, pl.scan_parquet(out), context, reasons_path=reasons, respellings=found)
        assert (coverage["sites"], coverage["read"], coverage["called"]) == (2, 1, 1)
        # The site with nothing near is not on the chip: not "restoration off", not an unresolved indel.
        assert pl.read_parquet(reasons).select("start", "reason").rows() == [(other_site[1], "not_on_chip")]
        assert (coverage["nearby_indel_unresolved"], coverage["restoration_off"]) == (0, 0)

    def test_an_unresolved_nearby_indel_keeps_its_own_reason_on_a_chip(self, tmp_path):
        info = _lead(tmp_path, [("7", 100, "CAAA", "CAA")])
        sample = _sample([("7", 101, "AA", "A", ["AA", "A"]), ("7", 102, "AA", "A", ["AA", "A"])])
        context = self._chip([("7", 101), ("7", 102)])
        lead = _normalize_lead_genotype(pl.scan_parquet(info.weights_url))
        found = find_respellings(sample, lead)
        out, _, _ = annotate_vcf_with_module_weights(
            sample, MODULE, tmp_path / "out.parquet", module_info=info, restoration=context, respellings=found)
        coverage = site_coverage(lead, pl.scan_parquet(out), context, respellings=found)
        assert (coverage["nearby_indel_unresolved"], coverage["not_on_chip"]) == (1, 0)
