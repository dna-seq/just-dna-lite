"""Per-variant effect scores from a sequence-to-function ONNX graph: reference window vs alternate.

For each single-base substitution the model reads two windows of ``model.window`` bases centred on
the variant (index ``window // 2``): the reference sequence, and the same sequence with the
alternate base at the centre. Each goes through the graph as a call of one row: a batch of two took
5.7 GB at peak against 3.3 GB for one, for about 7% less time (measured on the 16-core desktop), and
the app shares that machine's memory. The scores compare the two outputs near the variant:

- **splice delta**: the largest absolute change in any of the four splice-site probabilities
  (donor and acceptor, each strand) within ``SPLICE_SPAN_BP`` bases either side of the variant, the
  same span SpliceAI's delta scores use. Kept with its sign (gain or loss), channel and offset.
- **DNase delta**: for each of the 13 DNase tracks, ``log1p`` of the mean predicted signal over the
  ``TRACK_BIN_BP`` bases centred on the variant (the bin and transform the model card evaluates
  tracks on), alternate minus reference; the track with the largest absolute change is reported.
- **top tracks**, only for a model that has the NTv3 head: the same binned ``log1p`` change for the
  NTv3 tracks of human samples (ids without a species prefix; the other NTv3 tracks belong to other
  species and say nothing about a human genome), the ``TOP_TRACKS`` largest by absolute change.

**Outputs are read by name, and only the heads the model declares** (``PredictionModel.heads``): a
graph may have many more outputs (KronGenome 64bp has 18) and they are neither asked for nor copied.
A model without the NTv3 head gets no ``top_tracks`` column (``result_schema``), never an empty or
zero one; a head the model declares but its graph lacks stops the run, naming both.

Before any of that, a variant whose window leaves its contig, whose contig the reference lacks, or
whose VCF REF differs from the reference base is ``not_assessed`` with the reason.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl
from eliot import log_message, start_action

from just_dna_pipelines.predictions.models import (
    HEAD_DNASE,
    HEAD_NTV3,
    HEAD_SPLICE,
    REQUIRED_HEADS,
    PredictionModel,
)
from just_dna_pipelines.predictions.reference import ReferenceGenome, encode_bases
from just_dna_pipelines.predictions.runtime import NO_RUNTIME
from just_dna_pipelines.predictions.variants import (
    STATUS_NOT_ASSESSED,
    STATUS_SCORED,
    VARIANT_SCHEMA,
)

try:
    import onnxruntime as ort
except ImportError:  # an Intel Mac: no build exists (predictions/runtime.py), and the app loads without it
    ort = None

SPLICE_SPAN_BP = 50
TRACK_BIN_BP = 128
TOP_TRACKS = 3

GPU_PROVIDER = "CUDAExecutionProvider"
CPU_PROVIDER = "CPUExecutionProvider"

ALL_HEADS: tuple[str, ...] = (HEAD_SPLICE, HEAD_DNASE, HEAD_NTV3)

# The score columns each head gives. A model's parquet holds the columns of its own heads only.
HEAD_SCORE_SCHEMA: dict[str, dict[str, pl.DataType]] = {
    HEAD_SPLICE: {
        "splice_delta": pl.Float64,
        "splice_change": pl.Float64,
        "splice_channel": pl.String,
        "splice_offset_bp": pl.Int64,
    },
    HEAD_DNASE: {
        "dnase_delta": pl.Float64,
        "dnase_track": pl.String,
        "dnase_biosample": pl.String,
    },
    HEAD_NTV3: {
        "top_tracks": pl.List(pl.Struct({"track": pl.String, "delta": pl.Float64})),
    },
}


def score_schema(heads: tuple[str, ...]) -> dict[str, pl.DataType]:
    """The score columns of a model with these heads, in the fixed order splice, DNase, tracks."""
    return {name: dtype for head in ALL_HEADS if head in heads for name, dtype in HEAD_SCORE_SCHEMA[head].items()}


def result_schema(heads: tuple[str, ...]) -> dict[str, pl.DataType]:
    """The schema of a run's parquet for a model with these heads."""
    return {**VARIANT_SCHEMA, **score_schema(heads)}


# A model with every head (KronGenome F).
SCORE_SCHEMA: dict[str, pl.DataType] = score_schema(ALL_HEADS)
RESULT_SCHEMA: dict[str, pl.DataType] = result_schema(ALL_HEADS)


@dataclass(frozen=True)
class TrackChannels:
    """Names of the graph's output channels, read from the model's own ``onnx_meta.json`` / ``channels.json``.

    The NTv3 names are empty for a graph without that output; whether they are used is the model's
    ``heads`` to say, not this class's.
    """

    splice: tuple[str, ...]
    dnase_ids: tuple[str, ...]
    dnase_biosamples: tuple[str, ...]
    ntv3_ids: tuple[str, ...] = ()
    ntv3_human: tuple[int, ...] = ()

    @classmethod
    def from_model_dir(cls, directory: Path) -> "TrackChannels":
        meta = json.loads((directory / "onnx_meta.json").read_text(encoding="utf-8"))
        channels = json.loads((directory / "channels.json").read_text(encoding="utf-8"))
        outputs = {o["name"]: o for o in meta["outputs"]}
        dnase = channels["xheads"]["dnase"]
        biosample = {t["file"]: t["biosample"] for t in dnase["tracks"]}
        dnase_ids = tuple(outputs[HEAD_DNASE]["channels"])
        ntv3_ids = tuple(outputs[HEAD_NTV3]["channels"]) if HEAD_NTV3 in outputs else ()
        return cls(
            splice=tuple(outputs[HEAD_SPLICE]["channels"]),
            dnase_ids=dnase_ids,
            dnase_biosamples=tuple(biosample.get(i, i) for i in dnase_ids),
            ntv3_ids=ntv3_ids,
            ntv3_human=tuple(i for i, track in enumerate(ntv3_ids) if ":" not in track),
        )


NOT_LOADED = "not loaded (nothing to score)"


def optimized_graph_path(onnx_path: Path, provider: str) -> Path:
    """Where the session's optimized graph is kept, per ONNX Runtime version and provider.

    Building a session optimizes the exported graph, which took about six minutes on a busy CPU;
    loading the saved result takes seconds. An optimized graph is only valid for the runtime version
    and provider that wrote it, so both are in the name.
    """
    tag = f"ort{ort.__version__}-{provider.removesuffix('ExecutionProvider').lower()}"
    return onnx_path.with_name(f"{onnx_path.stem}.optimized.{tag}.onnx")


def intra_op_threads() -> int:
    """How many threads the session may use, or 0 to leave it to ONNX Runtime.

    ONNX Runtime sizes its pool from the machine's cores. Inside a Slurm job, a container or ``taskset``
    the process is allowed fewer: on 4 of a node's 40 cores it started 40 threads, failed to pin each
    (``pthread_setaffinity_np failed``) and ran them all on the 4. So when the process's CPU set is
    narrower than the machine, the pool is that size. On an unrestricted machine nothing changes.
    """
    if not hasattr(os, "sched_getaffinity"):  # macOS, Windows
        return 0
    allowed = len(os.sched_getaffinity(0))
    return allowed if allowed < (os.cpu_count() or allowed) else 0


class ModelSession:
    """An ONNX Runtime session on the best provider this install offers (CUDA, else CPU).

    Loaded on the first ``run``: a run whose variants were all set aside before scoring should not
    pay for it. The first load on a machine writes the optimized graph beside the model
    (``optimized_graph_path``); later loads read it with no further optimization.

    ``outputs`` names the graph outputs a run reads (the model's ``heads``): only those are asked of
    the graph, so the others cost no copy, and one the graph lacks stops the load with both lists.
    Without it every output is returned.
    """

    def __init__(self, onnx_path: Path, outputs: tuple[str, ...] | None = None) -> None:
        self.onnx_path = onnx_path
        self.outputs = outputs
        self.load_seconds = 0.0
        self.provider = NOT_LOADED
        self._session: ort.InferenceSession | None = None
        self._output_names: list[str] = []

    def _load(self) -> ort.InferenceSession:
        if ort is None:
            raise RuntimeError(NO_RUNTIME)
        available = ort.get_available_providers()
        providers = [p for p in (GPU_PROVIDER,) if p in available] + [CPU_PROVIDER]
        cached = optimized_graph_path(self.onnx_path, providers[0])
        options = ort.SessionOptions()
        threads = intra_op_threads()
        if threads:
            options.intra_op_num_threads = threads
        started = time.perf_counter()
        if cached.is_file():
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
            session = ort.InferenceSession(str(cached), sess_options=options, providers=providers)
        else:
            partial = cached.with_name(f"{cached.name}.{os.getpid()}.partial")
            options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED
            options.optimized_model_filepath = str(partial)
            session = ort.InferenceSession(str(self.onnx_path), sess_options=options, providers=providers)
            partial.replace(cached)
        self.load_seconds = time.perf_counter() - started
        self.provider = session.get_providers()[0]
        graph_outputs = [o.name for o in session.get_outputs()]
        self._output_names = graph_outputs if self.outputs is None else list(self.outputs)
        missing = [name for name in self._output_names if name not in graph_outputs]
        if missing:
            raise ValueError(
                f"The graph {self.onnx_path.name} has no output named {', '.join(missing)}. "
                f"Its outputs: {', '.join(graph_outputs)}."
            )
        log_message(
            message_type="prediction_model_loaded",
            provider=self.provider,
            seconds=round(self.load_seconds, 1),
            optimized_graph=str(cached),
        )
        return session

    def run(self, bases: np.ndarray) -> dict[str, np.ndarray]:
        if self._session is None:
            self._session = self._load()
        arrays = self._session.run(self._output_names, {"bases": bases})
        return dict(zip(self._output_names, arrays, strict=True))


def _not_assessed(row: dict, reason: str) -> dict:
    return {**row, "status": STATUS_NOT_ASSESSED, "reason": reason}


def _empty_scores(heads: tuple[str, ...] = ALL_HEADS) -> dict:
    return {name: None for name in score_schema(heads)}


def require_heads(heads: tuple[str, ...], outputs: dict[str, np.ndarray], model: PredictionModel) -> None:
    """Stop when a head cannot be scored: one this code has no score for, or one the graph did not return."""
    unknown = [head for head in heads if head not in HEAD_SCORE_SCHEMA]
    if unknown:
        raise ValueError(f"{model.title} declares heads this app has no score for: {', '.join(unknown)}.")
    absent = [head for head in REQUIRED_HEADS if head not in heads]
    if absent:
        raise ValueError(f"{model.title} must have the heads {', '.join(REQUIRED_HEADS)}; missing: {', '.join(absent)}.")
    missing = [head for head in heads if head not in outputs]
    if missing:
        raise ValueError(
            f"{model.title} declares the output {', '.join(missing)}, which its graph did not return. "
            f"Returned: {', '.join(sorted(outputs))}."
        )


def _binned_log1p(values: np.ndarray, center: int) -> np.ndarray:
    """``log1p`` of the mean over the ``TRACK_BIN_BP`` bases centred on ``center``, per track."""
    half = TRACK_BIN_BP // 2
    return np.log1p(np.maximum(values[center - half : center + half].mean(axis=0, dtype=np.float64), 0.0))


def _top_tracks(ref_out: dict[str, np.ndarray], alt_out: dict[str, np.ndarray], center: int, channels: TrackChannels) -> list[dict]:
    human = np.asarray(channels.ntv3_human, dtype=np.int64)
    ntv3 = _binned_log1p(alt_out[HEAD_NTV3][:, human], center) - _binned_log1p(ref_out[HEAD_NTV3][:, human], center)
    top = np.argsort(-np.abs(ntv3), kind="stable")[:TOP_TRACKS]
    return [{"track": channels.ntv3_ids[int(human[i])], "delta": float(ntv3[i])} for i in top]


def variant_scores(
    ref_out: dict[str, np.ndarray],
    alt_out: dict[str, np.ndarray],
    center: int,
    channels: TrackChannels,
    heads: tuple[str, ...] = ALL_HEADS,
) -> dict:
    """The scores of one variant from the graph's outputs for its reference and alternate windows.

    Each array is one row of the batch: ``[window, channels]``, looked up by output name. ``heads`` is
    the model's (``score_variants`` always passes it; the default is a model with every head): the
    result has ``top_tracks`` only when NTv3 is among them, and nothing reads that output otherwise.
    """
    lo, hi = center - SPLICE_SPAN_BP, center + SPLICE_SPAN_BP + 1
    splice = alt_out[HEAD_SPLICE][lo:hi].astype(np.float64) - ref_out[HEAD_SPLICE][lo:hi].astype(np.float64)
    pos_idx, chan_idx = np.unravel_index(int(np.argmax(np.abs(splice))), splice.shape)
    dnase = _binned_log1p(alt_out[HEAD_DNASE], center) - _binned_log1p(ref_out[HEAD_DNASE], center)
    dnase_idx = int(np.argmax(np.abs(dnase)))
    tracks = {"top_tracks": _top_tracks(ref_out, alt_out, center, channels)} if HEAD_NTV3 in heads else {}
    return {
        "splice_delta": float(abs(splice[pos_idx, chan_idx])),
        "splice_change": float(splice[pos_idx, chan_idx]),
        "splice_channel": channels.splice[chan_idx],
        "splice_offset_bp": int(pos_idx) - SPLICE_SPAN_BP,
        "dnase_delta": float(dnase[dnase_idx]),
        "dnase_track": channels.dnase_ids[dnase_idx],
        "dnase_biosample": channels.dnase_biosamples[dnase_idx],
        **tracks,
    }


def prepare_window(row: dict, reference: ReferenceGenome, window: int) -> tuple[np.ndarray | None, str | None]:
    """The encoded reference/alternate pair ``[2, window]`` for a candidate SNV, or the reason it has none."""
    chrom, pos, ref, alt = row["chrom"], int(row["pos"]), row["ref"].upper(), row["alt"].upper()
    if reference.contig(chrom) is None:
        return None, f"The reference genome has no contig named {chrom}."
    sequence = reference.window(chrom, pos, window)
    if sequence is None:
        length = reference.contig_length(chrom)
        return None, (
            f"The {window:,}-base window centred here runs past the end of chromosome {chrom} "
            f"({length:,} bases long)."
        )
    center = window // 2
    genome_base = sequence[center].upper()
    if genome_base != ref:
        return None, f"The file's reference base {ref} differs from the reference genome's {genome_base} at this position."
    ref_codes = encode_bases(sequence)
    alt_codes = ref_codes.copy()
    alt_codes[center] = encode_bases(alt)[0]
    return np.stack([ref_codes, alt_codes]), None


def score_variants(
    variants: pl.DataFrame,
    reference: ReferenceGenome,
    session: ModelSession,
    model: PredictionModel,
    channels: TrackChannels,
    on_progress: Callable[[int, int], None] | None = None,
) -> pl.DataFrame:
    """Score every candidate row (``status`` null) and return all rows in ``result_schema(model.heads)``.

    Rows already ``not_assessed`` pass through with null scores. Each scored variant is two graph calls
    of one row: the reference window, then the alternate window.
    """
    heads = model.heads
    schema = result_schema(heads)
    if model.window < 2 * max(SPLICE_SPAN_BP + 1, TRACK_BIN_BP):
        raise ValueError(f"A {model.window}-base window is too small for the scoring spans of this model.")
    center = model.window // 2
    rows = variants.to_dicts()
    candidates = sum(1 for r in rows if r["status"] is None)
    done = 0
    results: list[dict] = []
    with start_action(action_type="score_variants", model=model.id, candidates=candidates, provider=session.provider):
        for row in rows:
            if row["status"] is not None:
                results.append({**row, **_empty_scores(heads)})
                continue
            batch, reason = prepare_window(row, reference, model.window)
            if batch is None:
                results.append({**_not_assessed(row, reason), **_empty_scores(heads)})
                continue
            started = time.perf_counter()
            ref_out = {name: values[0] for name, values in session.run(batch[0:1]).items()}
            alt_out = {name: values[0] for name, values in session.run(batch[1:2]).items()}
            require_heads(heads, ref_out, model)
            scores = variant_scores(ref_out, alt_out, center, channels, heads)
            results.append({**row, "status": STATUS_SCORED, "reason": None, **scores})
            done += 1
            log_message(
                message_type="variant_scored",
                chrom=row["chrom"],
                pos=row["pos"],
                seconds=round(time.perf_counter() - started, 2),
            )
            if on_progress is not None:
                on_progress(done, candidates)
    return pl.DataFrame(results, schema=schema, orient="row") if results else pl.DataFrame(schema=schema)


def rank_results(results: pl.DataFrame) -> pl.DataFrame:
    """Scored rows first, by splice delta (the score with a published benchmark), then DNase change.

    Ties fall back to position and allele so the order is the same on every run.
    """
    return results.with_columns(
        (pl.col("status") == STATUS_SCORED).alias("_scored"), pl.col("dnase_delta").abs().alias("_dnase_abs")
    ).sort(
        ["_scored", "splice_delta", "_dnase_abs", "chrom", "pos", "alt"],
        descending=[True, True, True, False, False, False],
        nulls_last=True,
    ).drop("_scored", "_dnase_abs")
