"""The prediction models this app can run, as a list of entries rather than branches in code.

Each entry says where the model lives on HuggingFace (pinned to one commit), which files a run needs,
what it is called on screen, its licence, its fixed input window and **which heads its graph has**
(``heads``, the graph's output names). Scoring, the parquet's columns, the report and both UIs ask the
entry for a head before they show anything of it: a model without the NTv3 head has no track column
and no track section, never a zero. Nothing else keys on a model name.

Two lists:

- ``REGISTERED_MODELS`` is every entry written here, published or not.
- ``PREDICTION_MODELS`` is what the app offers, fetches and runs: the entries pinned to a HuggingFace
  commit. An entry whose ``revision`` is still ``UNPUBLISHED_REVISION`` (how a model is written here
  before its repository exists) is in neither a picker nor a run; asking for it by id is refused with
  ``unpublished_reason``.

Which model is the default is the one assignment of ``DEFAULT_PREDICTION_MODEL`` below. A model that
names its successor in ``superseded_by`` reads as superseded once that successor is the default; it
stays in the list, so the reports it wrote are still recognised and still name it.
"""

import re

from pydantic import BaseModel, Field

HEAD_SPLICE = "x_splice"
HEAD_DNASE = "x_dnase"
HEAD_NTV3 = "ntv3"
# Every variant is ranked by these two, so every model must have them; NTv3 is optional.
REQUIRED_HEADS: tuple[str, ...] = (HEAD_SPLICE, HEAD_DNASE)

# The revision of a model whose HuggingFace repository does not exist yet. Replace it, in the model's
# own entry, with the 40-character commit sha of the upload; until then the model is not offered.
UNPUBLISHED_REVISION = "not-published-yet"
_COMMIT_SHA = re.compile(r"[0-9a-f]{40}")


class ModelNotPublishedError(LookupError):
    """A registered model whose files cannot be fetched yet: its entry has no pinned revision."""


class PredictionModel(BaseModel):
    """One sequence-to-function model, pinned to a HuggingFace revision."""

    id: str = Field(description="Stable key used in run config, file names and the UI.")
    title: str
    summary: str = Field(description="The model card's text in the model picker.")
    repo_id: str
    revision: str = Field(description="HuggingFace commit sha the files are fetched at, or UNPUBLISHED_REVISION.")
    files: tuple[str, ...] = Field(description="Files a run needs, fetched one by one.")
    onnx_file: str = "model.onnx"
    window: int = Field(description="Bases the ONNX graph reads per row (fixed in the graph).")
    heads: tuple[str, ...] = Field(description="The graph outputs this model has and a run reads, by name.")
    checkpoint_step: int
    author: str
    licence: str
    licence_url: str
    output_stem: str = Field(description="Prefix of the parquet and report file names.")
    research_note: str = Field(description="What the model is and is not, shown in the report.")
    evidence_note: str = Field("", description="What is known of how well its scores hold, shown after the research note.")
    seconds_per_variant: int = Field(description="Measured CPU time for one variant (two windows), for the cost text.")
    first_load_minutes: int = Field(description="Measured time to build the session the first time on a machine.")
    superseded_by: str | None = Field(None, description="Id of the model that replaces this one as the default.")
    collection_url: str | None = Field(None, description="The HuggingFace collection the model belongs to, linked from its card.")

    @property
    def model_card_url(self) -> str:
        return f"https://huggingface.co/{self.repo_id}"

    @property
    def is_published(self) -> bool:
        """True when the revision is a full commit sha; a placeholder, a branch name or a typo is not."""
        return _COMMIT_SHA.fullmatch(self.revision) is not None

    def has_head(self, head: str) -> bool:
        return head in self.heads


KRONGENOME_F = PredictionModel(
    id="krongenome_f",
    title="KronGenome F",
    summary=(
        "KronLSTM sequence-to-function model (54.6 M parameters) that predicts splice sites, "
        "DNase accessibility and 155 functional tracks from 131,072 bases of DNA."
    ),
    repo_id="just-dna-seq/KronGenome-F-1Mb",
    revision="9acfb4dad8c281e8eac65e97f056c1c338463cb1",
    # model.safetensors is the PyTorch route; the ONNX graph needs no torch.
    files=("model.onnx", "onnx_meta.json", "channels.json", "config.json", "README.md"),
    window=131_072,
    heads=(HEAD_SPLICE, HEAD_DNASE, HEAD_NTV3),
    checkpoint_step=96_000,
    author="Anton Kulaga",
    licence="CC BY-NC 4.0",
    licence_url="https://creativecommons.org/licenses/by-nc/4.0/",
    output_stem="krongenome_variant_effects",
    research_note=(
        "KronGenome F is a research model, and this is an intermediate training checkpoint "
        "(step 96,000 of a run scheduled to 380,000). Its splice-site prediction is well behind "
        "AlphaGenome at this checkpoint. It is not a clinical tool."
    ),
    evidence_note=(
        "Its author reports that its splice change separated disease-causing from harmless "
        "ClinVar variants near splice sites with an AUROC of 0.923 on chromosomes held out from training, against 0.839 "
        "for distance to the splice site alone; that evaluation is small (174 disease-causing variants) and not yet "
        "published."
    ),
    seconds_per_variant=90,  # 68 to 96 s on the 16-core desktop at nice 19
    first_load_minutes=6,
    superseded_by="krongenome_64bp_10x6h",
)

# The platform's model since D12 (docs/DECISIONS.md), in place of KronGenome F. Its id and file stem carry
# "10x6h" (10 layers, 6 memory heads) because the organisation holds a second 64-base model.
# Its graph has 18 outputs. A run asks for `heads` by name and never touches the other 16:
# base_logits, x_dnase196b, x_rna462b, x_chip492b, x_genes, x_chiptf, x_chiphr, x_tss890, x_atac105,
# x_dnase303r, x_rna42r, x_cage1198, x_spl216, x_eclip1026, x_bench9, x_methyl127. None has a score here;
# one becomes a head only with a score in `scoring.HEAD_SCORE_SCHEMA` and a place in the report.
# No benchmark figure belongs in its texts until the maintainer approves one.
KRONGENOME_64BP_10X6H = PredictionModel(
    id="krongenome_64bp_10x6h",
    title="KronGenome 64bp 10x6h",
    summary=(
        "KronGenome with 64-base bins, 10 layers and 6 memory heads (59.4 M parameters): predicts splice sites "
        "and DNase accessibility from 131,072 bases of DNA. A research model at an intermediate checkpoint "
        "(step 320,000), trained on 1 Mb of context and run here on 131,072 bases, so its scores here "
        "are somewhat lower than its benchmark figures."
    ),
    repo_id="just-dna-seq/KronGenome-64bp-10x6h",
    revision="67f59d4b8029c7c7e1cba5cb4bd9d73aa8acdb1c",
    files=("model.onnx", "onnx_meta.json", "channels.json", "config.json", "README.md"),
    window=131_072,
    # It has no NTv3 head.
    heads=(HEAD_SPLICE, HEAD_DNASE),
    checkpoint_step=320_000,
    author="Anton Kulaga",
    licence="CC BY-NC 4.0",
    licence_url="https://creativecommons.org/licenses/by-nc/4.0/",
    output_stem="krongenome_64bp_10x6h_variant_effects",
    research_note=(
        "KronGenome 64bp 10x6h is a research model, and this is an intermediate training checkpoint "
        "(step 320,000; the run was scheduled to 380,000 and stopped at 327,000). It is not a clinical tool."
    ),
    evidence_note=(
        "It was trained and benchmarked on windows of 1,000,000 bases and reads 131,072 bases here, so its "
        "scores here are somewhat lower than its benchmark figures."
    ),
    # Its builder: 23 s a window on 4 CPU threads. Here, on 4 cores of a cluster node (2026-12-25): 43 s for
    # one variant, 13 minutes to build the session the first time, 25 s to load it after, 7.3 GB at peak.
    seconds_per_variant=46,
    first_load_minutes=18,
    collection_url="https://huggingface.co/collections/just-dna-seq/krongenome-6b2e90306769c17fe3c3ae93",
)

REGISTERED_MODELS: tuple[PredictionModel, ...] = (KRONGENOME_F, KRONGENOME_64BP_10X6H)
PREDICTION_MODELS: dict[str, PredictionModel] = {model.id: model for model in REGISTERED_MODELS if model.is_published}

# THE DEFAULT MODEL: this one line (D12 moved it from KRONGENOME_F.id on 2026-12-25). A model that names
# the default in `superseded_by` reads as superseded everywhere (`is_superseded`) and still runs.
DEFAULT_PREDICTION_MODEL = KRONGENOME_64BP_10X6H.id


def unpublished_reason(model: PredictionModel) -> str:
    """Why an unpublished model cannot be fetched or run, for whoever asked for it by id."""
    return (
        f"{model.title} is not published yet: its HuggingFace repository ({model.repo_id}) has no pinned "
        "revision here, so it cannot be fetched or run."
    )


def require_runnable_default(default_id: str, registered: tuple[PredictionModel, ...]) -> None:
    """Refuse a default that is not a published, registered model (checked when this module loads)."""
    by_id = {model.id: model for model in registered}
    if default_id not in by_id:
        raise ValueError(f"The default prediction model {default_id!r} is not registered. Known: {sorted(by_id)}")
    if not by_id[default_id].is_published:
        raise ValueError(f"The default prediction model cannot be {default_id!r}. {unpublished_reason(by_id[default_id])}")


require_runnable_default(DEFAULT_PREDICTION_MODEL, REGISTERED_MODELS)


def is_superseded(model: PredictionModel) -> bool:
    """True once the model this one names as its successor is the default."""
    return model.superseded_by is not None and model.superseded_by == DEFAULT_PREDICTION_MODEL


def model_refusal(model_id: str) -> str:
    """Why a run cannot use this model id, or "" when it can."""
    if model_id in PREDICTION_MODELS:
        return ""
    unpublished = {model.id: model for model in REGISTERED_MODELS if not model.is_published}
    if model_id in unpublished:
        return unpublished_reason(unpublished[model_id])
    return f"Unknown prediction model {model_id!r}. Known: {', '.join(sorted(PREDICTION_MODELS))}"


def get_prediction_model(model_id: str) -> PredictionModel:
    """The model a run may use; an unknown id names the ones that exist, an unpublished one says why not."""
    if model_id in PREDICTION_MODELS:
        return PREDICTION_MODELS[model_id]
    reason = model_refusal(model_id)
    if reason.startswith("Unknown"):
        raise KeyError(f"Unknown prediction model {model_id!r}. Known: {sorted(PREDICTION_MODELS)}")
    raise ModelNotPublishedError(reason)
