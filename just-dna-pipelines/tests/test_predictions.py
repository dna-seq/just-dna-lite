"""Genome prediction models: base encoding, reference windows, variant selection, scores, report, job config.

Ground truth is computed in each test from the data it builds (a FASTA written here, a parquet
written here) or, where a test reads the real GRCh38 FASTA or the real model, it skips when that file
is not on this machine.
"""

import gzip
import json
import threading
from collections.abc import Iterator
from functools import partial
from types import SimpleNamespace
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from dagster import materialize, validate_run_config
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.report_logic import report_environment
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.module_config import QualityFilters
from just_dna_pipelines.annotation.io_managers import annotation_cache_io_manager
from just_dna_pipelines.predictions import download, models, reference, scoring
from just_dna_pipelines.predictions.assets import grch38_reference_fasta
from just_dna_pipelines.predictions.download import ensure_model_files, model_dir, model_files_present
from just_dna_pipelines.predictions.models import (
    DEFAULT_PREDICTION_MODEL,
    HEAD_DNASE,
    HEAD_NTV3,
    HEAD_SPLICE,
    KRONGENOME_64BP_10X6H,
    KRONGENOME_F,
    PREDICTION_MODELS,
    REGISTERED_MODELS,
    UNPUBLISHED_REVISION,
    ModelNotPublishedError,
    PredictionModel,
    get_prediction_model,
    is_superseded,
    model_refusal,
    require_runnable_default,
)
from just_dna_pipelines.predictions.reference import (
    REFERENCE_FASTA_ENV,
    ReferenceGenome,
    download_reference_fasta,
    encode_bases,
    ensure_reference_fasta,
    reference_fasta_candidates,
)
from just_dna_pipelines.predictions.report import PredictionRun, build_report_context, render_prediction_report
from just_dna_pipelines.predictions.run_config import (
    MAX_REGION_BP,
    PREDICTION_ASSET,
    PREDICTION_JOB,
    REFERENCE_ASSET,
    VARIANT_SET_ANNOTATED,
    VARIANT_SET_REGION,
    RegionError,
    parse_region,
    prediction_run_config,
)
from just_dna_pipelines.predictions.scoring import (
    RESULT_SCHEMA,
    SPLICE_SPAN_BP,
    TOP_TRACKS,
    TRACK_BIN_BP,
    ModelSession,
    TrackChannels,
    intra_op_threads,
    prepare_window,
    rank_results,
    result_schema,
    score_variants,
    variant_scores,
)
from just_dna_pipelines.predictions.variants import (
    REASON_INDEL,
    REASON_MITOCHONDRIAL,
    REASON_NOT_CARRIED,
    STATUS_NOT_ASSESSED,
    STATUS_SCORED,
    VARIANT_SCHEMA,
    annotated_variants,
    classify_variants,
    region_variants,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SMALL_VCF = REPO_ROOT / "data" / "input" / "tests" / "antku_small.vcf"
RNG = np.random.default_rng(20261120)


def _random_sequence(length: int, soft_masked_from: int | None = None) -> str:
    seq = "".join(RNG.choice(list("ACGT"), size=length))
    if soft_masked_from is not None:
        seq = seq[:soft_masked_from] + seq[soft_masked_from:].lower()
    return seq


@pytest.fixture
def small_fasta(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """A FASTA with a chr-prefixed contig (soft-masked tail, one N), an unprefixed one and chrM."""
    contigs = {
        "chr1": _random_sequence(1200, soft_masked_from=800),
        "2": _random_sequence(120),
        "chrM": _random_sequence(80),
    }
    contigs["chr1"] = contigs["chr1"][:150] + "N" + contigs["chr1"][151:]
    path = tmp_path / "ref.fa"
    with path.open("w", encoding="ascii") as handle:
        for name, seq in contigs.items():
            handle.write(f">{name} test contig\n")
            for i in range(0, len(seq), 60):
                handle.write(seq[i : i + 60] + "\n")
    return path, contigs


# ── base encoding ────────────────────────────────────────────────────────────────────────────────


def test_bases_encode_as_the_model_card_states() -> None:
    sequence = "ACGTNacgtnRYK-"
    expected = [0, 1, 2, 3, 4, 0, 1, 2, 3, 4, 4, 4, 4, 4]
    codes = encode_bases(sequence)
    assert codes.dtype == np.int64
    assert codes.tolist() == expected


# ── reference windows ───────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("query", ["1", "chr1", "CHR1"])
def test_contig_names_meet_through_normalize_chrom(small_fasta: tuple[Path, dict[str, str]], query: str) -> None:
    path, contigs = small_fasta
    reference = ReferenceGenome(path)
    assert reference.contig(query) == "chr1"
    assert reference.contig_length(query) == len(contigs["chr1"])
    assert reference.contig("MT") == "chrM"
    assert reference.contig("17") is None


@pytest.mark.parametrize("pos", [9, 10, 150, 151, 800, 801, 1192])
def test_window_puts_the_one_based_position_at_the_centre(small_fasta: tuple[Path, dict[str, str]], pos: int) -> None:
    path, contigs = small_fasta
    reference = ReferenceGenome(path)
    size = 16
    window = reference.window("1", pos, size)
    seq = contigs["chr1"]
    assert window == seq[pos - 1 - size // 2 : pos - 1 - size // 2 + size]
    assert window[size // 2] == seq[pos - 1]
    # Soft-masking is kept in the window and folded only by the encoder.
    assert encode_bases(window).tolist() == encode_bases(window.upper()).tolist()


@pytest.mark.parametrize("pos", [1, 8, 9, 1192, 1193, 1200])
def test_a_window_that_leaves_the_contig_is_none(small_fasta: tuple[Path, dict[str, str]], pos: int) -> None:
    path, contigs = small_fasta
    reference = ReferenceGenome(path)
    size = 16
    first, last = pos - size // 2, pos - size // 2 + size - 1
    inside = first >= 1 and last <= len(contigs["chr1"])
    assert (reference.window("1", pos, size) is not None) == inside


def _row(chrom: str, pos: int, ref: str, alt: str, genotype: str | None = None) -> dict:
    return {name: None for name in VARIANT_SCHEMA} | {"chrom": chrom, "pos": pos, "ref": ref, "alt": alt, "genotype": genotype}


def test_prepare_window_builds_reference_and_alternate_rows(small_fasta: tuple[Path, dict[str, str]]) -> None:
    path, contigs = small_fasta
    reference = ReferenceGenome(path)
    pos, size = 100, 16
    ref_base = contigs["chr1"][pos - 1].upper()
    alt_base = next(b for b in "ACGT" if b != ref_base)
    batch, reason = prepare_window(_row("chr1", pos, ref_base, alt_base), reference, size)
    assert reason is None
    assert batch.shape == (2, size)
    diff = np.flatnonzero(batch[0] != batch[1])
    assert diff.tolist() == [size // 2]
    assert batch[1, size // 2] == encode_bases(alt_base)[0]
    assert batch[0].tolist() == encode_bases(contigs["chr1"][pos - 1 - size // 2 : pos - 1 - size // 2 + size]).tolist()


def test_ref_mismatch_contig_end_and_unknown_contig_are_not_assessed(small_fasta: tuple[Path, dict[str, str]]) -> None:
    path, contigs = small_fasta
    reference = ReferenceGenome(path)
    pos = 100
    true_base = contigs["chr1"][pos - 1].upper()
    wrong = next(b for b in "ACGT" if b != true_base)
    alt = next(b for b in "ACGT" if b not in (true_base, wrong))
    batch, reason = prepare_window(_row("1", pos, wrong, alt), reference, 16)
    assert batch is None and f"reference genome's {true_base}" in reason
    batch, reason = prepare_window(_row("1", 3, contigs["chr1"][2].upper(), "A"), reference, 16)
    assert batch is None and "runs past the end of chromosome 1" in reason
    batch, reason = prepare_window(_row("17", 50, "A", "C"), reference, 16)
    assert batch is None and "no contig named 17" in reason
    # An N in the reference is never equal to a stated REF base.
    batch, reason = prepare_window(_row("1", 151, "A", "C"), reference, 16)
    assert batch is None and "reference genome's N" in reason


def _real_fasta() -> Path | None:
    return next((p for p in reference_fasta_candidates() if p.is_file()), None)


@pytest.mark.skipif(_real_fasta() is None, reason=f"no GRCh38 FASTA here (set {REFERENCE_FASTA_ENV})")
def test_normalized_start_is_the_one_based_vcf_pos_against_grch38(tmp_path: Path) -> None:
    """The normalized parquet's ``start`` indexes the FASTA directly: every SNV's REF matches there.

    The same check one base to the left fails for most rows, so the test can tell the two apart.
    """
    snvs = (
        pl.scan_parquet(normalize_vcf(SMALL_VCF, QualityFilters(), tmp_path, run_tag="test").output_path)
        .filter((pl.col("ref").str.len_chars() == 1) & (pl.col("alt").str.len_chars() == 1))
        .select("chrom", "start", "ref")
        .collect()
    )
    assert snvs.height > 50
    reference = ReferenceGenome(_real_fasta())
    at_start = [reference.bases(r["chrom"], r["start"], r["start"]).upper() == r["ref"] for r in snvs.to_dicts()]
    one_left = [reference.bases(r["chrom"], r["start"] - 1, r["start"] - 1).upper() == r["ref"] for r in snvs.to_dicts()]
    assert all(at_start)
    assert sum(one_left) < len(one_left) / 2


# ── variant sets ────────────────────────────────────────────────────────────────────────────────


def test_classify_explodes_alleles_and_gives_every_skip_a_reason() -> None:
    rows = pl.DataFrame(
        [
            _row("1", 100, "A", "G", "A/G"),  # candidate
            _row("1", 200, "A", "AT", "A/AT"),  # insertion
            _row("MT", 300, "A", "G", "G/G"),  # mitochondrial
            _row("2", 400, "C", "T|G", "T/G"),  # multi-allelic, both carried
            _row("2", 500, "C", "T|G", "C/T"),  # multi-allelic, G not carried
            _row("3", 600, "G", "A", "G/A"),  # candidate, past a cap of 3
        ],
        schema=VARIANT_SCHEMA,
        orient="row",
    )
    out = classify_variants(rows, max_variants=3)
    assert out.columns == list(VARIANT_SCHEMA)
    keyed = {(r["chrom"], r["pos"], r["alt"]): r for r in out.to_dicts()}
    assert set(keyed) == {
        ("1", 100, "G"), ("1", 200, "AT"), ("MT", 300, "G"), ("2", 400, "T"), ("2", 400, "G"),
        ("2", 500, "T"), ("2", 500, "G"), ("3", 600, "A"),
    }
    assert keyed[("1", 200, "AT")]["reason"] == REASON_INDEL
    assert keyed[("MT", 300, "G")]["reason"] == REASON_MITOCHONDRIAL
    assert keyed[("2", 500, "G")]["reason"] == REASON_NOT_CARRIED
    candidates = [k for k, r in keyed.items() if r["status"] is None]
    assert candidates == [("1", 100, "G"), ("2", 400, "T"), ("2", 400, "G")]
    assert "cap of 3" in keyed[("3", 600, "A")]["reason"]
    assert all((r["status"] == STATUS_NOT_ASSESSED) == (r["reason"] is not None) for r in keyed.values())
    # No cap: every candidate stays.
    assert classify_variants(rows, max_variants=0).filter(pl.col("status").is_null()).height == 5


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("chr7:117,559,000-117,560,000", ("7", 117_559_000, 117_560_000)),
        ("X:5-5", ("X", 5, 5)),
        ("chrM:1-100", ("MT", 1, 100)),
    ],
)
def test_parse_region_reads_one_based_inclusive_spans(text: str, expected: tuple[str, int, int]) -> None:
    assert parse_region(text) == expected


@pytest.mark.parametrize("text", ["7", "7:10", "7:20-10", "7:0-5", f"1:1-{MAX_REGION_BP + 1}", "7:a-b", "ζ"])
def test_parse_region_refuses_malformed_or_oversized_regions(text: str) -> None:
    with pytest.raises(RegionError):
        parse_region(text)


def test_region_variants_take_rows_inside_the_region_from_the_normalized_parquet(tmp_path: Path) -> None:
    parquet = tmp_path / "user_vcf_normalized.parquet"
    frame = pl.DataFrame(
        {
            "chrom": ["1", "1", "1", "1", "2"],
            "start": [99, 100, 150, 201, 120],
            "end": [99, 100, 152, 201, 120],
            "rsid": ["", "rs1", "", "rs3", "rs4"],
            "ref": ["A", "C", "GTA", "T", "A"],
            "alt": ["G", "T", "G", "C", "C"],
            "genotype": [["A", "G"], ["C", "T"], ["GTA", "G"], ["C", "C"], ["A", "C"]],
        },
        schema_overrides={"start": pl.UInt32, "end": pl.UInt32},
    )
    frame.write_parquet(parquet)
    out = region_variants(parquet, "chr1:100-200")
    expected = frame.filter((pl.col("chrom") == "1") & pl.col("start").is_between(100, 200))
    assert out.get_column("pos").to_list() == expected.get_column("start").cast(pl.Int64).to_list()
    assert out.get_column("rsid").to_list() == ["rs1", None]
    assert out.get_column("genotype").to_list() == ["C/T", "GTA/G"]
    assert region_variants(parquet, "5:1-1000").is_empty()


def _weights_frame(module: str) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "chrom": ["1", "1", "2", "3"],
            "start": [100, 200, 300, 400],
            "rsid": ["", "", "", ""],
            f"rsid_{module}": ["rs100", "rs200", "rs300", None],
            "ref": ["A", "C", "G", "T"],
            "alt": ["G", "T", None, "C"],
            "genotype": [["A", "G"], ["C", "T"], ["G", "G"], ["T", "C"]],
            "module": [module, module, module, None],  # the last row matched nothing
            "weight": [0.5, -1.5, 0.2, None],
            "genotype_evidence": ["called", "called", "restored_hom_ref", None],
        },
        schema_overrides={"start": pl.UInt32},
    )


def test_annotated_variants_keep_matched_called_rows_merged_across_modules(tmp_path: Path) -> None:
    modules_dir = tmp_path / "modules"
    modules_dir.mkdir()
    entries = []
    for module in ("zz_test_module_a", "zz_test_module_b"):
        path = modules_dir / f"{module}_weights.parquet"
        frame = _weights_frame(module)
        if module.endswith("b"):
            frame = frame.with_columns(pl.when(pl.col("start") == 100).then(2.5).otherwise(pl.col("weight")).alias("weight"))
        frame.write_parquet(path)
        entries.append({"module": module, "lead_table": "weights", "weights_path": str(path)})
    (modules_dir / "manifest.json").write_text(
        json.dumps({"user_name": "u", "sample_name": "s", "source_vcf": "s.vcf", "modules": entries}), encoding="utf-8"
    )
    out = annotated_variants(modules_dir)
    # Matched and called: positions 100 and 200, each once, naming both modules.
    assert out.get_column("pos").to_list() == [100, 200]  # by largest |weight|: 2.5 then 1.5
    assert out.get_column("max_abs_weight").to_list() == [2.5, 1.5]
    assert out.get_column("rsid").to_list() == ["rs100", "rs200"]
    assert set(out.get_column("modules").to_list()) == {"zz_test_module_a, zz_test_module_b"}
    assert out.get_column("status").null_count() == out.height
    assert annotated_variants(tmp_path / "missing").is_empty()


# ── scores ──────────────────────────────────────────────────────────────────────────────────────


def _channels() -> TrackChannels:
    return TrackChannels(
        splice=("donor +", "acceptor +", "donor -", "acceptor -"),
        dnase_ids=("D1", "D2", "D3"),
        dnase_biosamples=("liver", "K562", "H1"),
        ntv3_ids=("ENCSR1", "ntv3_rat:SRR1", "ENCSR2", "ENCSR3", "ENCSR4"),
        ntv3_human=(0, 2, 3, 4),
    )


def test_a_window_too_small_for_the_scoring_spans_is_refused(small_fasta: tuple[Path, dict[str, str]]) -> None:
    path, _ = small_fasta
    model = KRONGENOME_F.model_copy(update={"window": TRACK_BIN_BP})
    with pytest.raises(ValueError, match="window"):
        score_variants(pl.DataFrame(schema=VARIANT_SCHEMA), ReferenceGenome(path), _FakeSession(TRACK_BIN_BP), model, _channels())


def test_variant_scores_pick_the_biggest_change_near_the_variant() -> None:
    window, center = 1024, 512
    base = {
        "x_splice": RNG.uniform(0, 0.01, size=(window, 4)).astype(np.float32),
        "x_dnase": RNG.uniform(0, 1, size=(window, 3)).astype(np.float32),
        "ntv3": RNG.uniform(0, 5, size=(window, 5)).astype(np.float32),
    }
    alt = {k: v.copy() for k, v in base.items()}
    alt["x_splice"][center + 7, 2] -= 0.004  # a loss inside the span
    alt["x_splice"][center + SPLICE_SPAN_BP + 3, 0] += 0.9  # larger, but outside the span
    alt["x_dnase"][center - TRACK_BIN_BP // 2 : center + TRACK_BIN_BP // 2, 1] += 2.0
    alt["ntv3"][center - TRACK_BIN_BP // 2 : center + TRACK_BIN_BP // 2, 1] += 50.0  # rat track: ignored
    alt["ntv3"][center - TRACK_BIN_BP // 2 : center + TRACK_BIN_BP // 2, 3] += 4.0
    scores = variant_scores(base, alt, center, _channels())
    expected_splice = float(alt["x_splice"][center + 7, 2]) - float(base["x_splice"][center + 7, 2])
    assert scores["splice_channel"] == "donor -"
    assert scores["splice_offset_bp"] == 7
    assert scores["splice_change"] == pytest.approx(expected_splice)
    assert scores["splice_delta"] == pytest.approx(abs(expected_splice))
    half = TRACK_BIN_BP // 2
    ref_mean = base["x_dnase"][center - half : center + half, 1].mean(dtype=np.float64)
    alt_mean = alt["x_dnase"][center - half : center + half, 1].mean(dtype=np.float64)
    assert scores["dnase_track"] == "D2" and scores["dnase_biosample"] == "K562"
    assert scores["dnase_delta"] == pytest.approx(np.log1p(alt_mean) - np.log1p(ref_mean))
    tracks = [t["track"] for t in scores["top_tracks"]]
    assert len(tracks) == TOP_TRACKS and tracks[0] == "ENCSR3" and "ntv3_rat:SRR1" not in tracks


class _FakeSession(ModelSession):
    """Alternate-window outputs differ from the reference only in donor + at the variant, by a known amount."""

    def __init__(self, window: int) -> None:
        super().__init__(Path("unused.onnx"))
        self.window = window
        self.calls = 0
        self.provider = "fake"

    def run(self, bases: np.ndarray) -> dict[str, np.ndarray]:
        self.calls += 1
        rows = bases.shape[0]
        out = {
            "x_splice": np.zeros((rows, self.window, 4), dtype=np.float32),
            "x_dnase": np.zeros((rows, self.window, 3), dtype=np.float32),
            "ntv3": np.zeros((rows, self.window, 5), dtype=np.float32),
        }
        if self.calls % 2 == 0:  # the second call of each variant is the alternate window
            out["x_splice"][0, self.window // 2, 0] = 0.25
        return out


def test_score_variants_keeps_every_row_and_scores_only_candidates(small_fasta: tuple[Path, dict[str, str]]) -> None:
    path, contigs = small_fasta
    reference = ReferenceGenome(path)
    window = 2 * TRACK_BIN_BP
    model = KRONGENOME_F.model_copy(update={"window": window})
    good = contigs["chr1"][499].upper()
    rows = pl.DataFrame(
        [
            _row("1", 500, good, next(b for b in "ACGT" if b != good), "x"),
            _row("1", 2, contigs["chr1"][1].upper(), "A", "x"),  # window off the contig start
            _row("1", 200, "A", "AT", "A/AT"),
        ],
        schema=VARIANT_SCHEMA,
        orient="row",
    )
    classified = classify_variants(rows.with_columns(pl.lit(None, dtype=pl.String).alias("genotype")), max_variants=10)
    session = _FakeSession(window)
    results = rank_results(score_variants(classified, reference, session, model, _channels()))
    assert results.schema == pl.Schema(RESULT_SCHEMA)
    assert results.height == rows.height
    assert session.calls == 2  # reference and alternate, one row each
    assert results.get_column("status").to_list() == [STATUS_SCORED, STATUS_NOT_ASSESSED, STATUS_NOT_ASSESSED]
    top = results.row(0, named=True)
    assert top["splice_delta"] == pytest.approx(0.25) and top["splice_channel"] == "donor +" and top["splice_offset_bp"] == 0
    assert results.filter(pl.col("status") == STATUS_NOT_ASSESSED).get_column("reason").null_count() == 0


def test_a_run_with_nothing_to_score_never_loads_the_model(small_fasta: tuple[Path, dict[str, str]]) -> None:
    path, _ = small_fasta
    session = ModelSession(Path("does-not-exist.onnx"))
    rows = classify_variants(pl.DataFrame([_row("1", 200, "A", "AT", "A/AT")], schema=VARIANT_SCHEMA, orient="row"), 5)
    results = score_variants(rows, ReferenceGenome(path), session, KRONGENOME_F, _channels())
    assert results.get_column("status").to_list() == [STATUS_NOT_ASSESSED]
    assert session.load_seconds == 0.0 and session.provider.startswith("not loaded")


# ── report ──────────────────────────────────────────────────────────────────────────────────────


def _run(scored: int, not_assessed: int) -> PredictionRun:
    return PredictionRun(
        model_id=KRONGENOME_F.id, user_name="u", sample_name="Ünïcode sample", variant_set=VARIANT_SET_REGION,
        region="7:1-100", max_variants=5, provider="CPUExecutionProvider", model_load_seconds=12.0,
        scoring_seconds=80.0, reference_fasta="/x/Homo_sapiens.GRCh38.dna.primary_assembly.fa",
        splice_span_bp=SPLICE_SPAN_BP, track_bin_bp=TRACK_BIN_BP, top_tracks=TOP_TRACKS,
        candidates=scored, scored=scored, not_assessed=not_assessed, generated_at="2026-11-20 12:00 CET",
        parquet_path="/x/krongenome_variant_effects.parquet",
    )


def _results() -> pl.DataFrame:
    scored = {
        **_row("7", 1000, "A", "G", "A/G"), "rsid": "rs123", "gene": "CFTR", "status": STATUS_SCORED,
        "splice_delta": 0.31, "splice_change": -0.31, "splice_channel": "acceptor_plus", "splice_offset_bp": -2,
        "dnase_delta": 0.05, "dnase_track": "D1", "dnase_biosample": "liver",
        "top_tracks": [{"track": "ENCSR628PLS", "delta": 0.4}],
    }
    weaker = {**scored, "pos": 2000, "rsid": "not-an-rsid", "splice_delta": 0.01, "splice_change": 0.01}
    no_scores = {k: None for k in RESULT_SCHEMA if k not in VARIANT_SCHEMA}
    skipped = {**_row("7", 3000, "A", "AT", "A/AT"), "status": STATUS_NOT_ASSESSED, "reason": REASON_INDEL, **no_scores}
    # Two rows past a cap of 1, with the reason the classifier itself writes.
    capped = classify_variants(
        pl.DataFrame([_row("8", p, "C", "T", "C/T") for p in (10, 20, 30)], schema=VARIANT_SCHEMA, orient="row"), 1
    ).filter(pl.col("status") == STATUS_NOT_ASSESSED)
    past_cap = [{**r, "rsid": f"rs9{r['pos']}", **no_scores} for r in capped.to_dicts()]
    return rank_results(pl.DataFrame([skipped, weaker, scored, *past_cap], schema=RESULT_SCHEMA, orient="row"))


def test_report_ranks_scored_rows_and_lists_not_assessed_with_reasons(tmp_path: Path) -> None:
    results = _results()
    run = _run(scored=2, not_assessed=1)
    context = build_report_context(results, run, KRONGENOME_F)
    assert [r["variant"] for r in context["scored"]] == ["7:1,000 A>G", "7:2,000 A>G"]
    assert context["scored"][0]["rsid_url"] == "https://www.ncbi.nlm.nih.gov/snp/rs123"
    assert context["scored"][1]["rsid_url"] is None  # never a link for a malformed id
    out = render_prediction_report(results, run, KRONGENOME_F, tmp_path / "reports" / "r.html")
    html = out.read_text(encoding="utf-8")
    assert html == report_environment().get_template("variant_effects_report.html.j2").render(**context)
    assert html.index("rs123") < html.index("not-an-rsid") < html.index(REASON_INDEL)
    assert html.index("Your results") < html.index("How to read this") < html.index("Technical details")
    assert "acceptor site, + strand" in html
    assert "/x/" not in html and "krongenome_variant_effects.parquet" in html  # file names, never server paths
    # Rows past the cap are one sentence and a fold, not a reason repeated on every row.
    assert [r["rsid"] for r in context["over_cap"]] == ["rs920", "rs930"]
    assert [r["reason"] for r in context["not_assessed"]] == [REASON_INDEL]
    assert "2 more variants were past this" in html and html.count("rs920") == 2  # link text and href
    assert html.count("raise the cap to score it") == 0
    for fact in (KRONGENOME_F.revision, KRONGENOME_F.licence, KRONGENOME_F.author, KRONGENOME_F.model_card_url,
                 "CPUExecutionProvider", "Ünïcode sample", "not a clinical tool", "Nothing here was measured in your cells"):
        assert fact in html, fact
    assert "—" not in html  # no em-dashes in report prose
    assert 'href="https://www.ncbi.nlm.nih.gov/snp/not-an-rsid"' not in html


def test_report_with_nothing_scored_says_so(tmp_path: Path) -> None:
    results = _results().filter(pl.col("status") == STATUS_NOT_ASSESSED)
    html = render_prediction_report(results, _run(0, 1), KRONGENOME_F, tmp_path / "r.html").read_text(encoding="utf-8")
    assert "No variant could be scored" in html and REASON_INDEL in html


# ── model files ─────────────────────────────────────────────────────────────────────────────────


class _FakeHub:
    """Stands in for HfFileSystem: serves each requested file as ``size`` bytes and counts fetches."""

    sizes: dict[str, int] = {}
    fetched: list[str] = []

    def __init__(self, token: object = None) -> None:
        pass

    def info(self, remote: str) -> dict:
        return {"size": self.sizes[remote.rsplit("/", 1)[1]]}

    def get(self, remote: str, local: str) -> None:
        name = remote.rsplit("/", 1)[1]
        type(self).fetched.append(name)
        Path(local).write_bytes(b"x" * self.sizes[name])


def test_model_files_fetch_only_what_is_missing_or_truncated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download, "HfFileSystem", _FakeHub)
    _FakeHub.sizes = {name: 10 + i for i, name in enumerate(KRONGENOME_F.files)}
    _FakeHub.fetched = []
    directory = model_dir(KRONGENOME_F, tmp_path)
    directory.mkdir(parents=True)
    complete, truncated = KRONGENOME_F.files[0], KRONGENOME_F.files[1]
    (directory / complete).write_bytes(b"x" * _FakeHub.sizes[complete])
    (directory / truncated).write_bytes(b"x")
    assert ensure_model_files(KRONGENOME_F, tmp_path) == directory
    assert set(_FakeHub.fetched) == set(KRONGENOME_F.files) - {complete}
    assert all((directory / n).stat().st_size == _FakeHub.sizes[n] for n in KRONGENOME_F.files)
    assert not list(directory.glob("*.downloading"))
    assert directory == tmp_path / "models" / KRONGENOME_F.repo_id / KRONGENOME_F.revision


def test_a_cached_model_needs_no_network(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    directory = model_dir(KRONGENOME_F, tmp_path)
    directory.mkdir(parents=True)
    for name in KRONGENOME_F.files:
        (directory / name).write_bytes(b"x")

    def _no_hub(token: object = None) -> None:
        raise AssertionError("HuggingFace was asked for a model that is already cached")

    monkeypatch.setattr(download, "HfFileSystem", _no_hub)
    assert model_files_present(KRONGENOME_F, tmp_path)
    assert ensure_model_files(KRONGENOME_F, tmp_path) == directory


# ── fetching the reference FASTA ───────────────────────────────────────────────────────────────


@pytest.fixture
def fasta_server(small_fasta: tuple[Path, dict[str, str]], tmp_path: Path) -> Iterator[str]:
    """A real HTTP server with the small FASTA gzipped (``ref.fa.gz``) and cut short (``cut.fa.gz``)."""
    served = tmp_path / "served"
    served.mkdir()
    packed = gzip.compress(small_fasta[0].read_bytes())
    (served / "ref.fa.gz").write_bytes(packed)
    (served / "cut.fa.gz").write_bytes(packed[: len(packed) // 2])
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(served)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    thread.join()


def test_a_downloaded_fasta_is_uncompressed_indexed_and_readable(
    fasta_server: str, small_fasta: tuple[Path, dict[str, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reference, "COPY_CHUNK_BYTES", 500)
    monkeypatch.setattr(reference, "PROGRESS_EVERY_BYTES", 1)
    progress: list[int] = []
    destination = tmp_path / "référence ü" / "GRCh38.fa"
    assert download_reference_fasta(destination, f"{fasta_server}/ref.fa.gz", progress.append) == destination
    assert destination.read_bytes() == small_fasta[0].read_bytes()
    assert destination.with_name("GRCh38.fa.fai").is_file()
    assert progress == sorted(progress) and progress[-1] == destination.stat().st_size
    genome = ReferenceGenome(destination)
    assert genome.bases("1", 1, 60) == small_fasta[1]["chr1"][:60]
    genome.close()
    assert sorted(p.name for p in destination.parent.iterdir()) == ["GRCh38.fa", "GRCh38.fa.fai"]


@pytest.mark.parametrize("name", ["cut.fa.gz", "missing.fa.gz"])
def test_a_cut_or_missing_download_leaves_nothing_under_the_final_name(fasta_server: str, tmp_path: Path, name: str) -> None:
    destination = tmp_path / "cache" / "GRCh38.fa"
    with pytest.raises((EOFError, FileNotFoundError)):
        download_reference_fasta(destination, f"{fasta_server}/{name}")
    assert list(destination.parent.iterdir()) == []


def test_an_existing_fasta_is_used_without_a_download(
    small_fasta: tuple[Path, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def _no_download(*args: object, **kwargs: object) -> Path:
        raise AssertionError("downloaded a FASTA that was already there")

    monkeypatch.setenv(REFERENCE_FASTA_ENV, str(small_fasta[0]))
    monkeypatch.setattr(reference, "download_reference_fasta", _no_download)
    assert ensure_reference_fasta() == small_fasta[0]


def test_the_reference_asset_fetches_into_the_cache_when_none_exists(
    fasta_server: str, small_fasta: tuple[Path, dict[str, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = tmp_path / "cache"
    fetch = reference.download_reference_fasta
    monkeypatch.delenv(REFERENCE_FASTA_ENV, raising=False)
    monkeypatch.setattr(reference, "get_cache_dir", lambda: cache)
    monkeypatch.setattr(
        reference, "download_reference_fasta", lambda dest, on_progress=None: fetch(dest, f"{fasta_server}/ref.fa.gz", on_progress)
    )
    result = materialize([grch38_reference_fasta], resources={"annotation_cache_io_manager": annotation_cache_io_manager})
    assert result.success
    fasta = result.output_for_node(REFERENCE_ASSET)
    assert fasta == reference.cached_reference_fasta_path() and fasta.is_relative_to(cache)
    assert fasta.read_bytes() == small_fasta[0].read_bytes()

    # A second materialization finds it and fetches nothing.
    monkeypatch.setattr(reference, "download_reference_fasta", lambda *a, **k: pytest.fail("fetched twice"))
    again = materialize([grch38_reference_fasta], resources={"annotation_cache_io_manager": annotation_cache_io_manager})
    assert again.output_for_node(REFERENCE_ASSET) == fasta


# ── models and job config ───────────────────────────────────────────────────────────────────────


def test_model_registry_entries_are_complete_and_keyed_by_id() -> None:
    assert set(PREDICTION_MODELS) == {m.id for m in PREDICTION_MODELS.values()}
    for model in PREDICTION_MODELS.values():
        assert len(model.revision) == 40 and model.onnx_file in model.files
        assert model.window > 0 and model.window % 2 == 0
    with pytest.raises(KeyError):
        get_prediction_model("no-such-model")


@pytest.mark.parametrize("region", [None, "7:117559000-117560000"])
def test_the_prediction_run_config_validates_against_its_job(region: str | None) -> None:
    config = prediction_run_config(variant_set=VARIANT_SET_REGION if region else VARIANT_SET_ANNOTATED, region=region)
    assert set(config["ops"]) == {PREDICTION_ASSET}
    job = defs.resolve_job_def(PREDICTION_JOB)
    validate_run_config(job, config)
    assert {node.name for node in job.graph.node_defs} == {REFERENCE_ASSET, PREDICTION_ASSET}


# ── a second model: heads read by name, and a model that is not published yet ──────────────────────

# KronGenome 64bp 10x6h's graph has 18 outputs and no ``ntv3``: the two a run reads and these 16, named by
# its builder. The two sit in the middle here, where reading by position would miss them.
OTHER_OUTPUTS: tuple[str, ...] = (
    "base_logits", "x_dnase196b", "x_rna462b", "x_chip492b", "x_genes", "x_chiptf", "x_chiphr", "x_tss890",
    "x_atac105", "x_dnase303r", "x_rna42r", "x_cage1198", "x_spl216", "x_eclip1026", "x_bench9", "x_methyl127",
)
EIGHTEEN_OUTPUTS: tuple[str, ...] = (*OTHER_OUTPUTS[:7], HEAD_DNASE, *OTHER_OUTPUTS[7:12], HEAD_SPLICE, *OTHER_OUTPUTS[12:])
OUTPUT_CHANNELS: dict[str, int] = {HEAD_SPLICE: 4, HEAD_DNASE: 13}
DNASE_BUMP_TRACK = 5


class _EighteenOutputGraph:
    """Stands in for ``onnxruntime.InferenceSession``: 18 named outputs, none of them ``ntv3``.

    It returns exactly the outputs it is asked for, by name, and records each request. Every second call
    (the alternate window) raises donor + at the variant by 0.25 and one DNase track's bin by 1.0.
    """

    requests: list[list[str] | None] = []

    def __init__(self, path: str, sess_options: SimpleNamespace, providers: list[str]) -> None:
        self.providers = providers
        self.calls = 0
        if getattr(sess_options, "optimized_model_filepath", None):
            Path(sess_options.optimized_model_filepath).write_bytes(b"optimized")

    def get_providers(self) -> list[str]:
        return self.providers

    def get_outputs(self) -> list[SimpleNamespace]:
        return [SimpleNamespace(name=name) for name in EIGHTEEN_OUTPUTS]

    def run(self, output_names: list[str] | None, feeds: dict[str, np.ndarray]) -> list[np.ndarray]:
        type(self).requests.append(output_names)
        self.calls += 1
        rows, window = feeds["bases"].shape
        names = list(EIGHTEEN_OUTPUTS) if output_names is None else output_names
        arrays = {name: np.zeros((rows, window, OUTPUT_CHANNELS.get(name, 2)), dtype=np.float32) for name in names}
        if self.calls % 2 == 0:
            half = TRACK_BIN_BP // 2
            arrays[HEAD_SPLICE][0, window // 2, 0] = 0.25
            arrays[HEAD_DNASE][0, window // 2 - half : window // 2 + half, DNASE_BUMP_TRACK] = 1.0
        return [arrays[name] for name in names]


@pytest.fixture
def eighteen_output_runtime(monkeypatch: pytest.MonkeyPatch) -> type[_EighteenOutputGraph]:
    """ONNX Runtime replaced by the 18-output graph, so ``ModelSession`` itself is what runs."""
    _EighteenOutputGraph.requests = []
    fake = SimpleNamespace(
        __version__="0.0-test",
        InferenceSession=_EighteenOutputGraph,
        SessionOptions=SimpleNamespace,
        GraphOptimizationLevel=SimpleNamespace(ORT_DISABLE_ALL=0, ORT_ENABLE_EXTENDED=2),
        get_available_providers=lambda: [scoring.CPU_PROVIDER],
    )
    monkeypatch.setattr(scoring, "ort", fake)
    return _EighteenOutputGraph


@pytest.mark.parametrize(("allowed", "machine", "expected"), [(4, 40, 4), (40, 40, 0), (1, 64, 1), (8, None, 0)])
def test_the_session_s_thread_pool_is_the_cpu_set_only_when_it_is_narrower_than_the_machine(
    monkeypatch: pytest.MonkeyPatch, allowed: int, machine: int | None, expected: int
) -> None:
    """A Slurm job on 4 of 40 cores gets 4 threads; an unrestricted machine is left to ONNX Runtime (0)."""
    monkeypatch.setattr(scoring.os, "sched_getaffinity", lambda pid: set(range(allowed)), raising=False)
    monkeypatch.setattr(scoring.os, "cpu_count", lambda: machine)
    assert intra_op_threads() == expected


def _model_dir_without_ntv3(directory: Path) -> Path:
    """The model's own description of its graph, in F's layout, with no ``ntv3`` output."""
    directory.mkdir(parents=True)
    splice = ["donor_plus", "acceptor_plus", "donor_minus", "acceptor_minus"]
    dnase = [f"ENCFF{i:03d}" for i in range(OUTPUT_CHANNELS[HEAD_DNASE])]
    channels = {HEAD_SPLICE: splice, HEAD_DNASE: dnase}
    meta = {"outputs": [{"name": name, "channels": channels.get(name, [])} for name in EIGHTEEN_OUTPUTS]}
    tracks = [{"file": file, "biosample": f"tissue {i}"} for i, file in enumerate(dnase)]
    (directory / "onnx_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    (directory / "channels.json").write_text(json.dumps({"xheads": {"dnase": {"tracks": tracks}}}), encoding="utf-8")
    (directory / "model.onnx").write_bytes(b"not a graph")
    return directory


def _one_snv(contigs: dict[str, str]) -> pl.DataFrame:
    good = contigs["chr1"][499].upper()
    rows = pl.DataFrame(
        [_row("1", 500, good, next(b for b in "ACGT" if b != good), "x"), _row("1", 200, "A", "AT", "A/AT")],
        schema=VARIANT_SCHEMA, orient="row",
    )
    return classify_variants(rows.with_columns(pl.lit(None, dtype=pl.String).alias("genotype")), max_variants=10)


def test_a_graph_of_eighteen_outputs_without_ntv3_gives_splice_and_dnase_and_no_track_column(
    small_fasta: tuple[Path, dict[str, str]], tmp_path: Path, eighteen_output_runtime: type[_EighteenOutputGraph]
) -> None:
    path, contigs = small_fasta
    window = 2 * TRACK_BIN_BP
    model = KRONGENOME_64BP_10X6H.model_copy(update={"window": window})
    assert HEAD_NTV3 not in model.heads and HEAD_NTV3 not in EIGHTEEN_OUTPUTS and len(set(EIGHTEEN_OUTPUTS)) == 18
    assert not set(model.heads) & set(OTHER_OUTPUTS)  # x_dnase196b and x_spl216 are other outputs, not the heads
    directory = _model_dir_without_ntv3(tmp_path / "model")
    channels = TrackChannels.from_model_dir(directory)
    assert channels.ntv3_ids == () and channels.ntv3_human == ()
    session = ModelSession(directory / model.onnx_file, outputs=model.heads)
    results = rank_results(score_variants(_one_snv(contigs), ReferenceGenome(path), session, model, channels))

    # Asked by name, and only for the heads the model declares: the other 16 outputs are never copied.
    assert eighteen_output_runtime.requests == [list(model.heads), list(model.heads)]
    assert results.schema == pl.Schema(result_schema(model.heads))
    assert set(RESULT_SCHEMA) - set(results.columns) == {"top_tracks"}  # no NTv3 column, not an empty one
    assert results.get_column("status").to_list() == [STATUS_SCORED, STATUS_NOT_ASSESSED]
    top = results.row(0, named=True)
    assert top["splice_delta"] == pytest.approx(0.25) and top["splice_channel"] == "donor_plus"
    assert top["dnase_delta"] == pytest.approx(np.log1p(1.0))
    assert (top["dnase_track"], top["dnase_biosample"]) == (channels.dnase_ids[DNASE_BUMP_TRACK], f"tissue {DNASE_BUMP_TRACK}")

    # The parquet a run writes holds the same columns, and the report has no track section.
    results.write_parquet(tmp_path / "out.parquet")
    assert pl.read_parquet_schema(tmp_path / "out.parquet").keys() == result_schema(model.heads).keys()
    run = _run(scored=1, not_assessed=1).model_copy(update={"model_id": model.id, "top_tracks": None})
    context = build_report_context(results, run, model)
    assert context["show_tracks"] is False and context["scored"][0]["top_tracks"] == []
    html = render_prediction_report(results, run, model, tmp_path / "r.html").read_text(encoding="utf-8")
    for absent in ("Largest track changes", "NTv3", "Track changes", "other measured signals", "None", "AUROC"):
        assert absent not in html, absent
    for said in ("Splice change", "DNase change", "donor site, + strand", f"tissue {DNASE_BUMP_TRACK}", "<code>x_splice</code>",
                 model.title, model.revision, model.collection_url, "step 320,000", "somewhat lower than its benchmark figures"):
        assert said in html, said


def test_a_head_a_model_declares_but_its_graph_lacks_stops_the_run(
    small_fasta: tuple[Path, dict[str, str]], tmp_path: Path, eighteen_output_runtime: type[_EighteenOutputGraph]
) -> None:
    """KronGenome F's heads on the 18-output graph: the missing NTv3 output is an error, never a zero."""
    path, contigs = small_fasta
    model = KRONGENOME_F.model_copy(update={"window": 2 * TRACK_BIN_BP})
    directory = _model_dir_without_ntv3(tmp_path / "model")
    session = ModelSession(directory / model.onnx_file, outputs=model.heads)
    with pytest.raises(ValueError, match=f"no output named {HEAD_NTV3}"):
        score_variants(_one_snv(contigs), ReferenceGenome(path), session, model, TrackChannels.from_model_dir(directory))
    assert eighteen_output_runtime.requests == []


def test_a_model_with_every_head_keeps_its_track_column_and_report_section(tmp_path: Path) -> None:
    """KronGenome F is unchanged: the full schema, the track column, its own evidence sentence."""
    assert KRONGENOME_F.heads == (HEAD_SPLICE, HEAD_DNASE, HEAD_NTV3)
    assert result_schema(KRONGENOME_F.heads) == RESULT_SCHEMA and "top_tracks" in RESULT_SCHEMA
    html = render_prediction_report(_results(), _run(2, 1), KRONGENOME_F, tmp_path / "r.html").read_text(encoding="utf-8")
    for said in ("Largest track changes", "ENCSR628PLS", "NTv3 tracks of human samples", "other measured signals",
                 "AUROC of 0.923", "step 96,000"):
        assert said in html, said


def _unpublished_copy() -> PredictionModel:
    return KRONGENOME_F.model_copy(update={"id": "zz_unpublished", "revision": UNPUBLISHED_REVISION})


def test_a_model_with_no_pinned_revision_is_refused_with_the_reason_and_never_fetched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _no_hub(token: object = None) -> None:
        raise AssertionError("HuggingFace was asked for a model that is not published")

    monkeypatch.setattr(download, "HfFileSystem", _no_hub)
    model = _unpublished_copy()
    assert not model.is_published
    with pytest.raises(ModelNotPublishedError, match="not published yet") as refusal:
        ensure_model_files(model, tmp_path)
    assert model.title in str(refusal.value) and model.repo_id in str(refusal.value)
    assert list(tmp_path.iterdir()) == []  # not even a directory named after the placeholder
    # Files someone put where the placeholder would point do not make it runnable.
    planted = tmp_path / "models" / model.repo_id / model.revision
    planted.mkdir(parents=True)
    for name in model.files:
        (planted / name).write_bytes(b"x")
    assert not model_files_present(model, tmp_path)
    with pytest.raises(ModelNotPublishedError):
        ensure_model_files(model, tmp_path)


@pytest.mark.parametrize("revision", [UNPUBLISHED_REVISION, "", "main", KRONGENOME_F.revision[:39], KRONGENOME_F.revision.upper()])
def test_only_a_full_commit_sha_counts_as_published(revision: str) -> None:
    assert KRONGENOME_F.is_published
    assert not KRONGENOME_F.model_copy(update={"revision": revision}).is_published


def test_an_unpublished_model_is_never_offered_runnable_or_the_default() -> None:
    assert DEFAULT_PREDICTION_MODEL in PREDICTION_MODELS
    assert list(PREDICTION_MODELS) == [m.id for m in REGISTERED_MODELS if m.is_published]
    assert all(m.is_published for m in PREDICTION_MODELS.values())
    assert len({m.id for m in REGISTERED_MODELS}) == len(REGISTERED_MODELS)
    assert len({m.output_stem for m in REGISTERED_MODELS}) == len(REGISTERED_MODELS)
    for model in REGISTERED_MODELS:
        if model.is_published:
            assert model_refusal(model.id) == "" and get_prediction_model(model.id) is model
            continue
        assert model.id not in PREDICTION_MODELS
        assert "not published yet" in model_refusal(model.id)
        with pytest.raises(ModelNotPublishedError, match="not published yet"):
            get_prediction_model(model.id)
    assert model_refusal("no-such-model").startswith("Unknown prediction model")
    # The check the registry runs on itself when it loads: an unpublished or unregistered default is refused.
    unpublished = _unpublished_copy()
    require_runnable_default(KRONGENOME_F.id, (KRONGENOME_F, unpublished))
    with pytest.raises(ValueError, match="not published yet"):
        require_runnable_default(unpublished.id, (KRONGENOME_F, unpublished))
    with pytest.raises(ValueError, match="not registered"):
        require_runnable_default("no-such-model", (KRONGENOME_F, unpublished))


def test_the_second_model_s_entry_states_what_its_builder_gave() -> None:
    model = KRONGENOME_64BP_10X6H
    assert model in REGISTERED_MODELS and model.repo_id == "just-dna-seq/KronGenome-64bp-10x6h"
    assert model.heads == (HEAD_SPLICE, HEAD_DNASE) and not model.has_head(HEAD_NTV3)
    assert (model.window, model.checkpoint_step) == (KRONGENOME_F.window, 320_000)
    assert (model.licence, model.author, model.onnx_file) == (KRONGENOME_F.licence, KRONGENOME_F.author, "model.onnx")
    assert model.onnx_file in model.files and model.output_stem != KRONGENOME_F.output_stem
    assert not KRONGENOME_F.output_stem.startswith(model.output_stem) and not model.output_stem.startswith(KRONGENOME_F.output_stem)
    # The card text and the report text each say all of it on their own.
    for text in (model.summary, f"{model.research_note} {model.evidence_note}"):
        lowered = text.lower()
        for said in ("research model", "intermediate", "step 320,000", "131,072 bases", "somewhat lower than its benchmark figures"):
            assert said in lowered, (said, text)
        assert "1 mb" in lowered or "1,000,000 bases" in lowered
        assert "155" not in text and "track" not in lowered  # nothing of a head it does not have


def test_the_default_is_the_64_base_model_and_f_is_superseded_but_still_runs() -> None:
    """D12 (docs/DECISIONS.md): KronGenome F is no longer the platform's model; it stays for its old reports."""
    new = KRONGENOME_64BP_10X6H
    assert DEFAULT_PREDICTION_MODEL == new.id == "krongenome_64bp_10x6h"
    assert new.is_published and new.revision == "67f59d4b8029c7c7e1cba5cb4bd9d73aa8acdb1c"
    assert new.title == "KronGenome 64bp 10x6h" and new.collection_url.startswith("https://huggingface.co/collections/just-dna-seq/")
    assert list(PREDICTION_MODELS) == [KRONGENOME_F.id, new.id]
    assert is_superseded(KRONGENOME_F) and not is_superseded(new)
    assert get_prediction_model(KRONGENOME_F.id) is KRONGENOME_F and model_refusal(KRONGENOME_F.id) == ""
    assert prediction_run_config()["ops"][PREDICTION_ASSET]["config"]["model_id"] == new.id


def test_f_reads_as_superseded_only_once_its_successor_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    assert KRONGENOME_F.superseded_by == KRONGENOME_64BP_10X6H.id and KRONGENOME_F.id in PREDICTION_MODELS
    assert is_superseded(KRONGENOME_F) is (DEFAULT_PREDICTION_MODEL == KRONGENOME_64BP_10X6H.id)
    monkeypatch.setattr(models, "DEFAULT_PREDICTION_MODEL", KRONGENOME_64BP_10X6H.id)
    assert is_superseded(KRONGENOME_F) and not is_superseded(KRONGENOME_64BP_10X6H)
    monkeypatch.setattr(models, "DEFAULT_PREDICTION_MODEL", KRONGENOME_F.id)
    assert not is_superseded(KRONGENOME_F)


# ── the real model ──────────────────────────────────────────────────────────────────────────────


@pytest.mark.slow
@pytest.mark.skipif(
    not model_files_present(KRONGENOME_F) or _real_fasta() is None,
    reason="KronGenome F not cached (uv run pipelines predict fetch-model) or no GRCh38 FASTA",
)
def test_krongenome_scores_one_real_snv() -> None:
    """One SNV through the real ONNX graph (minutes on a CPU): finite scores, human tracks only."""
    reference = ReferenceGenome(_real_fasta())
    pos = 117_559_600  # chr7, inside CFTR
    ref_base = reference.bases("7", pos, pos).upper()
    alt_base = next(b for b in "ACGT" if b != ref_base)
    rows = classify_variants(pl.DataFrame([_row("7", pos, ref_base, alt_base, f"{ref_base}/{alt_base}")], schema=VARIANT_SCHEMA, orient="row"), 1)
    directory = model_dir(KRONGENOME_F)
    session = ModelSession(directory / KRONGENOME_F.onnx_file)
    channels = TrackChannels.from_model_dir(directory)
    results = score_variants(rows, reference, session, KRONGENOME_F, channels)
    row = results.row(0, named=True)
    assert row["status"] == STATUS_SCORED, row["reason"]
    assert 0.0 <= row["splice_delta"] <= 1.0
    assert np.isfinite(row["dnase_delta"])
    assert len(row["top_tracks"]) == TOP_TRACKS
    assert all(":" not in t["track"] for t in row["top_tracks"])
    assert session.provider in ("CPUExecutionProvider", "CUDAExecutionProvider")


@pytest.mark.slow
@pytest.mark.skipif(
    not model_files_present(KRONGENOME_64BP_10X6H) or _real_fasta() is None,
    reason="KronGenome 64bp 10x6h not cached (uv run pipelines predict fetch-model) or no GRCh38 FASTA",
)
def test_the_64_base_model_s_real_files_have_the_two_heads_and_score_one_real_snv() -> None:
    """The real graph, read by name: 18 outputs without NTv3, of which a run asks for two (minutes on a CPU)."""
    model = KRONGENOME_64BP_10X6H
    directory = model_dir(model)
    meta = {o["name"]: o for o in json.loads((directory / "onnx_meta.json").read_text(encoding="utf-8"))["outputs"]}
    assert set(meta) == {*model.heads, *OTHER_OUTPUTS} and HEAD_NTV3 not in meta
    channels = TrackChannels.from_model_dir(directory)
    assert channels.splice == ("donor_plus", "acceptor_plus", "donor_minus", "acceptor_minus")
    assert len(channels.dnase_ids) == len(channels.dnase_biosamples) == 13 and channels.ntv3_ids == ()
    if model_files_present(KRONGENOME_F):  # the same 13 DNase files in the same order as F
        assert channels.dnase_ids == TrackChannels.from_model_dir(model_dir(KRONGENOME_F)).dnase_ids

    reference = ReferenceGenome(_real_fasta())
    pos = 117_559_600  # chr7, inside CFTR
    ref_base = reference.bases("7", pos, pos).upper()
    alt_base = next(b for b in "ACGT" if b != ref_base)
    rows = classify_variants(pl.DataFrame([_row("7", pos, ref_base, alt_base, f"{ref_base}/{alt_base}")], schema=VARIANT_SCHEMA, orient="row"), 1)
    session = ModelSession(directory / model.onnx_file, outputs=model.heads)
    results = score_variants(rows, reference, session, model, channels)
    assert results.schema == pl.Schema(result_schema(model.heads)) and "top_tracks" not in results.columns
    row = results.row(0, named=True)
    assert row["status"] == STATUS_SCORED, row["reason"]
    assert 0.0 <= row["splice_delta"] <= 1.0 and row["splice_channel"] in channels.splice
    assert np.isfinite(row["dnase_delta"]) and row["dnase_track"] in channels.dnase_ids
