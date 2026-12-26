"""What the ancestry models said about one sample: the ``ancestry.json`` beside it, and its state for a reader.

One record per model, each keyed on the normalized file it was computed from (size and modification time) and
on the model's version, as ``sample_ancestry.json`` is. Reading a state computes nothing: the HTTP API serves
it from the file, the registry and what is installed.
"""

import hashlib
import json
import os
import uuid
from pathlib import Path
from typing import Any, Literal, Optional

from filelock import FileLock
from pydantic import BaseModel, Field, ValidationError

from just_dna_pipelines.ancestry.artefacts import can_run, is_downloadable, is_installed, not_installed_reason
from just_dna_pipelines.ancestry.models import EUROPEAN_POPULATION, FINE_POPULATION, MODELS, SUPERPOPULATION, AncestryModel
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME
from just_dna_pipelines.species import capability_refusal

ANCESTRY_FILENAME = "ancestry.json"
ANCESTRY_FILE_VERSION = 1

RecordStatus = Literal["computed", "not_assessed"]
StateStatus = Literal["computed", "not_computed", "not_installed", "not_assessed"]

NOT_PREPARED = "its file has not been read yet: the app reads it before its first analysis"


class NormalizedFile(BaseModel):
    """The normalized parquet a result was computed from."""

    size: int
    mtime: int = Field(description="Modification time in nanoseconds")


class ModelRecord(BaseModel):
    """One model's stored answer for one sample."""

    model: str
    model_version: int
    status: RecordStatus
    reason: str = Field("", description="Why nothing was assessed; empty for a computed result")
    computed_at: str = Field(description="ISO-8601, UTC")
    normalized_file: NormalizedFile
    seconds: Optional[float] = Field(None, description="How long the run took")
    result: Optional[dict[str, Any]] = None
    read_from: Optional[dict[str, str]] = Field(None, description="For a model that reads other models' answers "
                                                "(`requires`): each such model's id with the digest of its "
                                                "record as it was read (`record_digest`); None when it read none")


class ModelState(BaseModel):
    """One model for one sample, as a reader is shown it."""

    id: str
    status: StateStatus
    reason: str = ""
    computed_at: Optional[str] = None
    stale: bool = Field(False, description="The stored result is of another normalized file or model version, or "
                                           "read another model's answer that has changed since")
    stale_reason: Literal["", "file", "model", "inputs"] = Field(
        "", description="Why it is stale: `file`, the sample was normalized again since; `model`, the model has "
                        "changed since (the file is the same); `inputs`, an answer of another model that this "
                        "one read (the continental call, the mixture) has changed since; empty when not stale")
    downloadable: bool = Field(False, description="The model's files are not on this machine and a run downloads "
                                                  "them first: with status `not_installed`, a run can be offered")
    default_for_sample: bool = Field(False, description="This is the population model to show first for this "
                                                        "sample (`SampleAncestry.default_population_model`)")
    result: Optional[dict[str, Any]] = None


class SampleAncestry(BaseModel):
    """Every model's state for one sample."""

    species_refusal: str = Field("", description="Why ancestry is not offered for this sample's species; empty for a human sample")
    default_population_model: str = Field("", description="The id of the population model to show first for this "
                                          "sample: the European model when the stored continental call is "
                                          "European with the confidence the app requires and this machine can "
                                          "run that model, else the nearest reference populations; empty when "
                                          "ancestry is not offered")
    default_population_reason: str = Field("", description="Set when the European model would be the default for "
                                           "this sample and is not, because its file is not on this machine: "
                                           "what is missing and how to get it, for a reader")
    models: list[ModelState]


def normalized_key(sample_dir: Path) -> Optional[NormalizedFile]:
    """The key of the sample's normalized parquet, or None when it has none."""
    normalized = sample_dir / NORMALIZED_PARQUET_NAME
    if not normalized.is_file():
        return None
    stat = normalized.stat()
    return NormalizedFile(size=stat.st_size, mtime=stat.st_mtime_ns)


def read_records(sample_dir: Path) -> dict[str, ModelRecord]:
    """The stored records by model id; empty when nothing was computed.

    A file that does not parse, or a record of another shape, reads as nothing computed: raised, it made every
    read of the sample a 500 and every new run fail on its first step, so the file never healed.
    """
    path = sample_dir / ANCESTRY_FILENAME
    if not path.is_file():
        return {}
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
        return {key: ModelRecord.model_validate(value) for key, value in stored["models"].items()}
    except (ValueError, KeyError, TypeError, AttributeError, ValidationError):
        return {}


def write_record(sample_dir: Path, record: ModelRecord) -> None:
    """Put one model's record into the sample's ``ancestry.json``, leaving the other models' as they are.

    Read, change and write under a file lock, through a temporary file of its own name: two jobs on one
    sample (a sample's run beside a cohort's) lost a record or failed on the other's temporary file.
    """
    path = sample_dir / ANCESTRY_FILENAME
    with FileLock(str(path.with_name(path.name + ".lock"))):
        records = read_records(sample_dir)
        records[record.model] = record
        partial = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        partial.write_text(
            json.dumps({"version": ANCESTRY_FILE_VERSION,
                        "models": {key: value.model_dump() for key, value in records.items()}}, indent=1),
            encoding="utf-8",
        )
        os.replace(partial, path)


def is_current(record: ModelRecord, model: AncestryModel, key: Optional[NormalizedFile]) -> bool:
    """True when the record answers for this normalized file and this version of the model."""
    return key is not None and record.normalized_file == key and record.model_version == model.version


def stale_reason(
    record: ModelRecord, model: AncestryModel, key: Optional[NormalizedFile], records: Optional[dict[str, ModelRecord]] = None
) -> Literal["", "file", "model", "inputs"]:
    """Why a record no longer answers for the sample: its file changed (said first, a new file needs a new run
    whatever the model), or only the model did, or an answer it read from another model did (`records`: the
    sample's stored records)."""
    if is_current(record, model, key):
        return "" if records is None or inputs_current(record, records) else "inputs"
    return "file" if key is None or record.normalized_file != key else "model"


def continental_call(record: Optional[ModelRecord]) -> tuple[str, bool]:
    """The continental group a stored `superpopulation` record names and whether the call is confident enough
    for the app to use; ("", False) when there is no computed record."""
    if record is None or record.status != "computed" or not record.result:
        return "", False
    return str(record.result.get("broad_group") or ""), bool(record.result.get("confident"))


def default_population_model(records: dict[str, ModelRecord]) -> tuple[str, str]:
    """The population model a page shows first for a sample (D14), and why it is not the European one where it
    would be: the European model for a genome the stored continental call names European with the confidence
    the app requires, the nearest reference populations for every other genome, a sample with no continental
    call yet among them. Read from what is stored, a stale call included: it changes only when a run stores
    another.

    **Only where this machine can run the European model** (its file is here, or published so that a run
    downloads it): a default nobody can compute would show every European reader an empty block first. Until
    then the nearest reference populations lead and the reason says what is missing."""
    group, confident = continental_call(records.get(SUPERPOPULATION.id))
    if not (group == "EUR" and confident):
        return FINE_POPULATION.id, ""
    european = MODELS[EUROPEAN_POPULATION.id]
    if can_run(european):
        return european.id, ""
    return FINE_POPULATION.id, (
        f"\"{european.title}\" would be shown first for this genome, whose continental group is European, but "
        f"this machine cannot run it. {not_installed_reason(european)}")


def record_digest(record: ModelRecord) -> str:
    """What a model that reads this record keeps of it (`ModelRecord.read_from`): a digest of its answer, so an
    answer made anew that says the same leaves its readers current."""
    said = json.dumps([record.model_version, record.status, record.reason, record.result], sort_keys=True)
    return hashlib.sha256(said.encode("utf-8")).hexdigest()[:16]


def inputs_current(record: ModelRecord, records: dict[str, ModelRecord]) -> bool:
    """True when every answer `record` read is still the one stored (a record that read none, or was stored
    before this was kept, reads as current)."""
    return all(model_id in records and record_digest(records[model_id]) == digest
               for model_id, digest in (record.read_from or {}).items())


def model_state(
    model: AncestryModel, record: Optional[ModelRecord], key: Optional[NormalizedFile],
    records: Optional[dict[str, ModelRecord]] = None,
) -> ModelState:
    """A model's state from its stored record (if any), the sample's normalized file and what is installed.

    A stored result is shown even when it has gone stale or the model's files have since been removed: it
    is still what was computed, and `stale` says it is not of the file as it is now.
    """
    if record is not None:
        return ModelState(
            id=model.id, status=record.status, reason=record.reason, computed_at=record.computed_at,
            stale=bool(stale_reason(record, model, key, records)), stale_reason=stale_reason(record, model, key, records),
            downloadable=is_downloadable(model), result=record.result,
        )
    if not is_installed(model):
        return ModelState(id=model.id, status="not_installed", reason=not_installed_reason(model),
                          downloadable=is_downloadable(model))
    return ModelState(id=model.id, status="not_computed", reason="" if key is not None else NOT_PREPARED)


def sample_state(sample_dir: Path, species: Optional[str]) -> SampleAncestry:
    """Every registered model's state for the sample in `sample_dir`, whose species text is `species`.

    A sample of a species ancestry is not offered for gets the reason once and every model as
    ``not_assessed``; nothing stored is shown for it.
    """
    refusal = capability_refusal(species, "ancestry")
    if refusal:
        return SampleAncestry(
            species_refusal=refusal,
            models=[ModelState(id=m.id, status="not_assessed", reason=refusal) for m in MODELS.values()],
        )
    records = read_records(sample_dir)
    key = normalized_key(sample_dir)
    default, why_not_european = default_population_model(records)
    return SampleAncestry(default_population_model=default, default_population_reason=why_not_european, models=[
        model_state(m, records.get(m.id), key, records).model_copy(update={"default_for_sample": m.id == default})
        for m in MODELS.values()
    ])
