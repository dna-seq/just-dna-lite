"""A finished job started again with what it was asked for (every kind an analysis has).

Each kind goes through the function that started it, so every check is made again on the samples as they are now: a
sample deleted since, or given another species, is refused in the same words as a first run. Nothing is copied from the
old job's outcome.
"""

from __future__ import annotations

from just_dna_pipelines.lite_mcp import ancestry_ops, cohort_ops, conversion_data, jobs, prediction_ops, reading, server
from just_dna_pipelines.lite_mcp.cohort_ops import Invalid
from just_dna_pipelines.lite_mcp.jobs import JobRecord
from just_dna_pipelines.lite_mcp.prediction_ops import Busy

#: The kinds that can be started again. A download, an export and a module build are not analyses: each is started
#: where its file is.
RERUN_KINDS: tuple[str, ...] = ("annotation", "comparison", "prs", "ancestry", "prediction", "normalize", "conversion_data")


def run_again(job_id: str, read_file_again: bool = False) -> JobRecord:
    """A new job asking what *job_id* asked. *read_file_again* (an annotation's alone) normalizes each file anew.
    `Busy` while the job is still going, `Invalid` for a kind that is not started again here."""
    old = server.read_job(job_id)     # a worker that died is not still going
    if old.kind not in RERUN_KINDS:
        raise Invalid(f"A {old.kind.replace('_', ' ')} job is not run again from here: start it where its file is")
    if read_file_again and old.kind != "annotation":
        raise Invalid("Only an annotation can read its files again")
    if old.status in jobs.ACTIVE:
        raise Busy(f"Job {job_id} is still going")
    # A file given by its path or an alias became a sample: name that one, as later runs of it do.
    names = {s.requested: s.sample_id or s.requested for s in old.samples}
    members = list(names.values())
    if old.kind == "conversion_data":
        started = conversion_data.start()
    elif old.kind == "normalize":
        started = reading.start_reading(old.request.user, members)
    elif old.comparison is not None:
        started = cohort_ops.start_comparison(old.comparison.user, members, old.comparison.labels, old.comparison.allow_mismatch)
    elif old.prs is not None:
        started = cohort_ops.start_member_scoring(old.prs.user, members, old.prs.pgs_ids, old.prs.basis)
    elif old.ancestry is not None:
        started = ancestry_ops.start_member_ancestry(old.ancestry.user, members, ancestry_ops.AncestryStart(
            models=old.ancestry.model_ids, intervals=old.ancestry.intervals))
    elif old.prediction is not None:
        user, sample = cohort_ops.parse_sample_id(old.prediction.sample_id)
        started = prediction_ops.start_prediction(user, sample, prediction_ops.PredictionStart(
            **old.prediction.model_dump(include={"model_id", "variant_set", "region", "max_variants"})))
    else:
        asked = old.request
        started = jobs.read_job(server.start_annotation(
            samples=members, modules=asked.modules, user=asked.user, ensembl=asked.ensembl,
            reuse_normalized=not read_file_again, pgs_ids=asked.pgs_ids,
            vcf_samples={names[k]: v for k, v in asked.vcf_samples.items() if k in names}).job_id)
    return started
