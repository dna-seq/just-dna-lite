"""
Annotator Modules - Dynamic discovery and utilities.

Discovers available annotation modules by scanning configured sources
(HuggingFace, GitHub, HTTP, S3, or any fsspec-compatible URL) at startup.
Sources are configured in modules.yaml (see module_config.py).
"""

import hashlib
import json
import re
from enum import Enum
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal, Optional

import polars as pl
from eliot import log_message
from just_dna_format.integrity import IntegrityError, verify_manifest
from just_dna_format.manifest import ModuleManifest, read_manifest
from pydantic import BaseModel, Field, model_validator

from just_dna_pipelines.annotation.module_cache import (
    invalidate_module_cache_on_version_change,
)
from just_dna_pipelines.module_config import (
    DEFAULT_REPOS,
    LEAD_TABLES,
    MODULES_CONFIG,
    Source,
    spec_version,
)
from just_dna_pipelines.species import (
    DEFAULT_ASSEMBLY,
    HUMAN_ID,
    ModuleRequirement,
    RequirementSource,
    annotation_refusal,
    module_requirement,
)


# Backward-compatible aliases sourced from modules.yaml
HF_DEFAULT_REPOS: list[str] = DEFAULT_REPOS
HF_REPO_ID: str = HF_DEFAULT_REPOS[0] if HF_DEFAULT_REPOS else ""

# Tables available in each module
MODULE_TABLES = ["annotations", "studies", "weights", "sources"]


class ModuleInfo(BaseModel):
    """Information about a discovered annotation module.

    Discovery used to probe for `weights.parquet` alone, which made a pharmacogenomics module
    (pharm_variants-led) undiscoverable, and therefore unpublishable to HuggingFace at all. A
    module's *lead table* is whichever family in `LEAD_TABLES` it actually carries; read `lead_url`
    unless you specifically need weights.
    """
    name: str
    repo_id: str  # HF repo ID or source URL
    source_url: str = ""  # Original source URL from config
    path: str  # Base path for the module data
    # Which 0.4 table family carries this module's rows, and where it lives. For the common
    # weights-led module these are "weights" and the same URL as `weights_url`.
    lead_table: str = "weights"
    lead_url: str = ""
    # None for a module led by a 0.4 table. Read `lead_url` unless you specifically need weights.
    weights_url: Optional[str] = None
    annotations_url: Optional[str] = None
    studies_url: Optional[str] = None
    # Licensing provenance for the data this module redistributes. Every module the compiler emits
    # carries one, and a report that embeds a module's curated prose owes its attribution — so this
    # is discovered rather than left to a consumer that happens to know the file is there.
    sources_url: Optional[str] = None
    # `clin_sig_concordance.parquet` (format 0.7, RM130): per `(variant_key, genotype)`, whether the
    # clinical authorities consulted agree with each other about this subject. The report badges a
    # `discordant` row beside its ClinVar tier. Attested like the other side parquets; `None` when
    # the module carries no concordance record, which is every module published before 0.7.
    concordance_url: Optional[str] = None
    # `clinical_assertions.parquet` (format 0.6, RM25): per allele and ClinVar record, the call, the
    # review status in ClinVar's words and its star rating. The report shows the stars beside a ClinVar
    # finding (RM14: a one-star single submission read the same as an expert panel's). `None` for a
    # module built without the enricher's assertion pass, which is every module published so far.
    clinical_assertions_url: Optional[str] = None
    # `pgs.parquet` (format 0.4): the PGS Catalog scores the module declares, which the report scores for the
    # sample and shows in the module's section (RM16, `module_prs`). `None` for a module declaring none.
    pgs_url: Optional[str] = None
    # Compound-phenotype tables (format 0.7): a phenotype like APOE ε-status or an HFE compound-het
    # finding is a function of several sites read together, not a per-position match. `haplotypes`
    # defines the variants of each named allele; `diplotypes` enumerates allele-pair → phenotype;
    # `allele_function` (+ `activity_phenotype`) is the score-and-bin combiner. Attested like the
    # other side parquets. All `None` on a weights- or pharm-led module, which is every module we
    # ship today — `module_kind()` reads these to decide a module is phenotype-shaped.
    haplotypes_url: Optional[str] = None
    diplotypes_url: Optional[str] = None
    allele_function_url: Optional[str] = None
    activity_phenotype_url: Optional[str] = None
    # `haplotype_open_positions.parquet` (format 0.14, RM669): positions a named haplotype leaves open, any
    # of the listed bases. Part of the haplotype's definition, so the phenotype caller reads it beside
    # `haplotypes` (`load_phenotype_definition`); a reader that skips it takes the reference base there and
    # rules out real carriers (RM694). `None` on every module compiled before 0.14.
    haplotype_open_positions_url: Optional[str] = None
    # The meta-table (format 0.8, RM28/RM323/RM324/RM327): `meta.parquet` holds one row per authored
    # `meta.csv` row (a combination of members, with what it states and whether a matching combination
    # replaces its members' findings); `meta_resolved.parquet` holds the per-target facts after
    # precedence (`tier`, `age_of_action`, `tradeoff`, ...). Attested like the other side parquets;
    # `None` on a module with no `meta.csv`, which is every module published before 0.8.
    meta_url: Optional[str] = None
    meta_resolved_url: Optional[str] = None
    # A prediction model (format 0.12, our RM24): `model_terms.parquet` holds each position's coefficient per
    # outcome and each outcome's intercept; the model's link and outcome rows are scored rows of `meta.parquet`.
    # `score_references.parquet` describes an identity model's score in reference groups. Read by
    # `model_caller`; `has_prediction_model` says whether there is a model to evaluate.
    model_terms_url: Optional[str] = None
    score_references_url: Optional[str] = None
    logo_url: Optional[str] = None
    metadata_url: Optional[str] = None
    # What the source's own `manifest.json` states about these bytes, when it publishes one.
    #
    # Discovery already fetches and validates that manifest — `_attested_files` needs
    # `artifact.files` to decide which tables the module really has — and used to discard the rest
    # of it three lines later. `read_module_provenance` then answered `(None, None, None)` for
    # every remotely-discovered module, so a report rendered *Not stated* for data we had held in
    # memory and thrown away. Keeping these three costs nothing beyond the read already paid for.
    #
    # **All three stay tri-state.** `None` means the source did not state it — a module published
    # under 0.3 carries no manifest at all — and never "unversioned", "unverified" or "these
    # weights are comparable to another module's". A local install still answers from the manifest
    # on disk, which is the richer path; these are the remote fallback.
    # Set by the report alone, on its own copy: the results it shows were read with another build of the module, so
    # this build's explanations are not put beside them (`report_logic.info_for_results`).
    texts_withheld: bool = False
    manifest_version: Optional[str] = None
    manifest_digest: Optional[str] = None
    manifest_weighting: Optional[str] = None
    # Where a local copy came from. The registry stamps `published_at` (and fills
    # `identity.namespace`) on the manifest it serves, so a Catalog install carries both, while a
    # local compile has neither. The install directory's `{namespace}__{name}` key cannot answer
    # this: `__` is legal inside a module name. Read by `module_source`.
    manifest_published_at: Optional[str] = None
    manifest_namespace: Optional[str] = None
    # The compiler's own warnings for these bytes (``manifest.compilation.warnings_summary``), kept
    # from the manifest discovery already fetched. The phenotype report surfaces them verbatim beside
    # a call, since a phase-ambiguity warning the compiler raised is exactly what a reader of an
    # ``ambiguous`` diplotype needs. Empty when the source states no manifest (tri-state: not "none
    # were raised", but "not stated").
    manifest_compilation_warnings: list[str] = Field(default_factory=list)
    # The species and assembly the module is for (RM22): a `species.SPECIES` id (or the stated text when it
    # names no known species; empty when unknown) and an assembly label. Discovery fills them through
    # `species.module_requirement`: the manifest read by the format's `module_species` (0.14), else
    # `modules.yaml`'s `module_metadata`, else human on GRCh38. `species_source` says where it came from, in the
    # format's own words where the format read it (`stated`, `pre_0_14_default`, `genome_build`, `unknown`).
    # **Both are checked**: `species_refusal` refuses a run naming a module of another species, and the engine
    # leaves out a module on another assembly than the sample is analysed on (`builds.module_assembly_refusal`).
    # A human sample is always analysed on GRCh38 (a GRCh37 file is lifted at normalization), so the
    # comparison is with that, never with the build the file declared.
    species: str = HUMAN_ID
    assembly: str = DEFAULT_ASSEMBLY
    species_source: RequirementSource = "default"

    @property
    def requirement(self) -> ModuleRequirement:
        return ModuleRequirement(species=self.species, assembly=self.assembly, source=self.species_source)

    @model_validator(mode="after")
    def _default_lead_to_weights(self) -> "ModuleInfo":
        """A ModuleInfo built with only `weights_url` is weights-led.

        Callers predating the lead-table concept construct ModuleInfo directly, and so does anything
        deserializing a stored one. Without this they would get an empty `lead_url` and read nothing.
        """
        if not self.lead_url and self.weights_url:
            self.lead_url = self.weights_url
        return self


def _get_hf_filesystem() -> "HfFileSystem":
    """Create an HfFileSystem with optional token."""
    from huggingface_hub import HfFileSystem, get_token
    token = get_token()
    return HfFileSystem(token=token)


def _get_fsspec_filesystem(protocol: str, url: str) -> "AbstractFileSystem":
    """Create an fsspec filesystem for the given protocol."""
    import fsspec
    if protocol in ("http", "https"):
        return fsspec.filesystem("http", client_kwargs={"trust_env": True})
    if protocol == "github":
        # github://org/repo -> extract org and repo
        path_part = url.split("://", 1)[1] if "://" in url else url
        parts = path_part.strip("/").split("/")
        if len(parts) >= 2:
            return fsspec.filesystem("github", org=parts[0], repo=parts[1])
        raise ValueError(f"Invalid GitHub URL: {url}")
    return fsspec.filesystem(protocol)


def _build_url(protocol: str, path: str) -> str:
    """Build a full URL from protocol and path.

    **A local path is returned bare, never as a `file:` URI.** `f"file://{path}"` is only
    accidentally correct: on POSIX the path opens with `/`, so the result is `file:///data/…` —
    three slashes, an empty authority. On Windows it opens with a drive letter, so the result is
    `file://C:/Users/…` and `C:` is parsed as the URI *hostname*, which the object_store crate
    behind `pl.scan_parquet` rejects outright::

        failed to create CloudLocation: unsupported: non-empty hostname for 'file:' URI: 'C:'

    That made every locally-registered module (a registry install or a local compile — the
    registered-modules dir is a bare absolute path in `modules.yaml`) unannotatable on Windows,
    while discovery still found and listed it, so the run went green with the module silently
    missing from the report. Polars reads a native path on both platforms, and the rest of this
    repo already assumes a local module's URL is bare — see `local_module_dir`.
    """
    if protocol == "hf":
        return f"hf://{path}"
    if protocol in ("http", "https"):
        return path  # Already a full URL
    if protocol == "file":
        return path  # Native path: `file://` + a drive letter is not a valid URI
    return f"{protocol}://{path}"


#: The manifest, when a source publishes one, is the authority on what the module *contains*.
_MANIFEST_NAME: str = "manifest.json"


def _manifest_as_written(fs: "AbstractFileSystem", base_path: str) -> Optional[dict]:
    """A source's `manifest.json` as plain JSON, for what it states even when this app cannot validate it.

    A manifest a newer format wrote (a 0.13 reader refuses one carrying 0.14's warning codes) fell back to
    probing, and with it went the module's own statement of its species and build: a dog module's manifest with
    one unknown code was discovered as human on GRCh38 and offered to a person (the preview trial, 2026-12-24).
    What the file states about whom it is for is read as written; nothing else of an unvalidated manifest is.
    """
    manifest_path = f"{base_path}/{_MANIFEST_NAME}"
    if not fs.exists(manifest_path):
        return None
    try:
        stated = json.loads(fs.cat_file(manifest_path))
    except (OSError, ValueError) as exc:
        log_message(message_type="warning", action="unparseable_remote_manifest", path=manifest_path, reason=str(exc))
        return None
    return stated if isinstance(stated, dict) else None


def _remote_manifest(fs: "AbstractFileSystem", base_path: str) -> Optional["ModuleManifest"]:
    """The source's validated `manifest.json`, or `None` when it publishes none / an unreadable one.

    Split out of `_attested_files` so the whole manifest survives the read. Discovery has always
    paid for this fetch and parse — `artifact.files` is what decides the module's *kind* — and then
    kept one field. Everything else it states about the module (`identity.version`,
    `artifact.digest`, the `weighting` block) was fetched and dropped, which is why every
    HF-discovered module reported no provenance at all.

    A manifest we cannot read must not make a real module undiscoverable, so a failure falls back
    to probing — the path every pre-0.6 module takes anyway — and says so rather than degrading
    silently.
    """
    manifest_path = f"{base_path}/{_MANIFEST_NAME}"
    if not fs.exists(manifest_path):
        return None
    try:
        raw = fs.cat_file(manifest_path)
        return ModuleManifest.model_validate_json(raw)
    except Exception as exc:
        log_message(
            message_type="warning",
            action="unreadable_remote_manifest",
            path=manifest_path,
            reason=str(exc),
        )
        return None


def _attested_names(manifest: Optional["ModuleManifest"]) -> Optional[frozenset[str]]:
    """The parquet basenames a manifest attests, or `None` when there is no manifest.

    `None` rather than an empty set, for the reason `_attested_files` gives: an empty set would read
    as "this module contains nothing", and every module on HuggingFace today has no manifest.
    """
    if manifest is None:
        return None
    return frozenset(
        Path(entry.name).name for entry in (manifest.artifact.files if manifest.artifact else [])
    )


def _attested_files(fs: "AbstractFileSystem", base_path: str) -> Optional[frozenset[str]]:
    """The parquet basenames `manifest.json` attests, or `None` when the source publishes no manifest.

    **This is the list `artifact.digest` is computed over, so it is what the module *is*** — and the
    difference from listing the directory is not cosmetic (just-dna-format INTEGRATION_0_6 § 2.8, the
    one change that document asks a consumer to make rather than making upstream).

    The publisher's `upload_folder` **adds and replaces but never removes**. So a module whose table
    set *shrank* between releases — a SNP-core module re-authored as a table-only PGx module — leaves
    the previous release's `weights.parquet` sitting at the path beside a manifest that does not
    attest it. A probe for named files still finds a SNP core: the old release's. Nothing is
    mis-hashed and verification would pass; the module is mis-**typed**, and on the discovery path,
    which fetches no manifest, a fossil is indistinguishable from a live table. Reading the attested
    list closes that for every module including the ones already published, which no publisher-side
    fix can reach.

    `None` (rather than an empty set) is what keeps this safe to adopt now: every module on
    HuggingFace today was published under 0.3 and carries no manifest at all, so the caller falls
    back to probing. An empty set would read as "this module contains nothing".

    Cost is one `fs.exists` plus, at most, one small read per module directory.

    Kept as the named predicate for callers that want only the file list; `_remote_manifest` is the
    one that reads, and `_probe_module_at_path` goes through it so the rest of the manifest is not
    discarded.
    """
    return _attested_names(_remote_manifest(fs, base_path))


def _find_lead_table(
    fs: "AbstractFileSystem", base_path: str, attested: Optional[frozenset[str]] = None
) -> Optional[str]:
    """Return the name of the table family leading this directory, or None if it is not a module.

    When the module publishes a manifest, the answer comes from `artifact.files` — see
    `_attested_files` for why a leftover parquet from an earlier release would otherwise decide the
    module's *kind*. Otherwise it probes, which is the pre-0.6 path.
    """
    for table in LEAD_TABLES:
        name = f"{table}.parquet"
        if attested is not None:
            if name in attested:
                return table
            continue
        if fs.exists(f"{base_path}/{name}"):
            return table
    return None


# Defined here rather than beside `read_module_provenance`, its other caller: discovery runs at
# import time (`MODULE_INFOS = discover_hf_modules()` below) and `_probe_module_at_path` calls
# this, so a definition further down the file is not yet bound. The symptom is not an ImportError
# — `discover_modules_from_source` catches it — but every source failing with
# "name '_weighting_summary' is not defined" and discovery returning nothing.
def _weighting_summary(manifest: "ModuleManifest") -> Optional[str]:
    """The module's `weighting` block as one line of its author's own words, or `None`.

    All three fields are free text on purpose (a closed vocabulary would have had to be guessed at),
    so they are rendered verbatim and never parsed. `None` when the block is absent **or** when every
    field in it is empty: an empty block establishes nothing, and rendering it as a present statement
    would be worse than rendering nothing.
    """
    block = getattr(manifest, "weighting", None)
    if block is None:
        return None
    parts = [
        f"{label}: {value.strip()}"
        for label, value in (
            ("scale", block.scale),
            ("method", block.method),
            ("note", block.note),
        )
        if value and value.strip()
    ]
    return " · ".join(parts) or None


def _compilation_warnings(manifest: "ModuleManifest") -> list[str]:
    """The compiler's warnings for this artifact (``compilation.warnings_summary``), as a list.

    ``warnings_summary`` is a human-readable roll-up the compiler writes; the phenotype report shows
    it verbatim beside a call. Returns ``[]`` when there is no manifest or the compiler wrote none —
    which the report keeps distinct from "not stated" by only reaching here when a manifest exists.
    """
    compilation = getattr(manifest, "compilation", None)
    if compilation is None:
        return []
    summary = getattr(compilation, "warnings_summary", None)
    if not summary:
        return []
    if isinstance(summary, str):
        return [summary]
    return [str(item) for item in summary]


def _probe_module_at_path(
    fs: "AbstractFileSystem",
    base_path: str,
    protocol: str,
    module_name: str,
    source_url: str,
    repo_id: str,
) -> Optional[ModuleInfo]:
    """
    Probe a directory for module files (weights.parquet, a 0.4 lead table, etc.).

    Returns ModuleInfo if any table in LEAD_TABLES exists, None otherwise.

    **Which tables the module has is decided by `manifest.artifact.files` where a manifest exists**,
    and by probing where it does not (every module published under 0.3, which is all of ours today).
    See `_attested_files`: the publisher never removes a file, so a directory can hold a union of two
    releases and a probe would read a previous release's table as a live one.
    """
    manifest = _remote_manifest(fs, base_path)
    attested = _attested_names(manifest)
    lead_table = _find_lead_table(fs, base_path, attested)
    if lead_table is None:
        return None
    lead_path = f"{base_path}/{lead_table}.parquet"

    def _has(name: str) -> bool:
        if attested is not None:
            return name in attested
        return fs.exists(f"{base_path}/{name}")

    annotations_path = f"{base_path}/annotations.parquet"
    studies_path = f"{base_path}/studies.parquet"
    sources_path = f"{base_path}/sources.parquet"
    concordance_path = f"{base_path}/clin_sig_concordance.parquet"
    clinical_assertions_path = f"{base_path}/clinical_assertions.parquet"
    pgs_path = f"{base_path}/pgs.parquet"
    haplotypes_path = f"{base_path}/haplotypes.parquet"
    diplotypes_path = f"{base_path}/diplotypes.parquet"
    allele_function_path = f"{base_path}/allele_function.parquet"
    activity_phenotype_path = f"{base_path}/activity_phenotype.parquet"
    haplotype_open_positions_path = f"{base_path}/haplotype_open_positions.parquet"
    meta_path = f"{base_path}/meta.parquet"
    meta_resolved_path = f"{base_path}/meta_resolved.parquet"
    model_terms_path = f"{base_path}/model_terms.parquet"
    score_references_path = f"{base_path}/score_references.parquet"
    metadata_json_path = f"{base_path}/metadata.json"
    metadata_yaml_path = f"{base_path}/metadata.yaml"

    # Logo can be .png, .jpg, or .jpeg
    logo_url = None
    for ext in ("png", "jpg", "jpeg"):
        logo_candidate = f"{base_path}/logo.{ext}"
        if fs.exists(logo_candidate):
            logo_url = _build_url(protocol, logo_candidate)
            break

    # Metadata can be .json or .yaml
    resolved_metadata_url = None
    if fs.exists(metadata_json_path):
        resolved_metadata_url = _build_url(protocol, metadata_json_path)
    elif fs.exists(metadata_yaml_path):
        resolved_metadata_url = _build_url(protocol, metadata_yaml_path)

    lead_url = _build_url(protocol, lead_path)
    # The validated manifest, else the file as written: whom a module is for is never lost with its validation.
    requirement = module_requirement(
        manifest if manifest is not None else _manifest_as_written(fs, base_path),
        MODULES_CONFIG.module_metadata.get(module_name),
    )
    return ModuleInfo(
        name=module_name,
        repo_id=repo_id,
        source_url=source_url,
        path=base_path,
        lead_table=lead_table,
        lead_url=lead_url,
        weights_url=lead_url if lead_table == "weights" else None,
        # These three are parquets inside `artifact.digest`, so `_has` consults the attested list.
        # `logo`/`metadata` below are deliberately left probing: neither is in `ARTIFACT_PARQUETS`,
        # so a manifest says nothing about them and asking it would drop the logo off every module.
        annotations_url=_build_url(protocol, annotations_path) if _has("annotations.parquet") else None,
        studies_url=_build_url(protocol, studies_path) if _has("studies.parquet") else None,
        sources_url=_build_url(protocol, sources_path) if _has("sources.parquet") else None,
        concordance_url=(
            _build_url(protocol, concordance_path) if _has("clin_sig_concordance.parquet") else None
        ),
        clinical_assertions_url=(
            _build_url(protocol, clinical_assertions_path)
            if _has("clinical_assertions.parquet")
            else None
        ),
        pgs_url=_build_url(protocol, pgs_path) if _has("pgs.parquet") else None,
        # Compound-phenotype tables, attested the same way — all in ARTIFACT_PARQUETS since 0.7.
        haplotypes_url=_build_url(protocol, haplotypes_path) if _has("haplotypes.parquet") else None,
        diplotypes_url=_build_url(protocol, diplotypes_path) if _has("diplotypes.parquet") else None,
        allele_function_url=(
            _build_url(protocol, allele_function_path) if _has("allele_function.parquet") else None
        ),
        activity_phenotype_url=(
            _build_url(protocol, activity_phenotype_path) if _has("activity_phenotype.parquet") else None
        ),
        haplotype_open_positions_url=(
            _build_url(protocol, haplotype_open_positions_path)
            if _has("haplotype_open_positions.parquet")
            else None
        ),
        meta_url=_build_url(protocol, meta_path) if _has("meta.parquet") else None,
        meta_resolved_url=(
            _build_url(protocol, meta_resolved_path) if _has("meta_resolved.parquet") else None
        ),
        model_terms_url=_build_url(protocol, model_terms_path) if _has("model_terms.parquet") else None,
        score_references_url=(
            _build_url(protocol, score_references_path) if _has("score_references.parquet") else None
        ),
        logo_url=logo_url,
        metadata_url=resolved_metadata_url,
        # Stated, not checked: the digest is what the module *claims*, exactly as on the local path.
        manifest_version=(manifest.identity.version or None) if manifest else None,
        manifest_digest=(manifest.artifact.digest or None) if manifest and manifest.artifact else None,
        manifest_weighting=_weighting_summary(manifest) if manifest else None,
        manifest_published_at=(manifest.published_at or None) if manifest else None,
        manifest_namespace=(manifest.identity.namespace or None) if manifest else None,
        manifest_compilation_warnings=_compilation_warnings(manifest) if manifest else [],
        species=requirement.species,
        assembly=requirement.assembly,
        species_source=requirement.source,
    )


def _discover_hf_source(source: Source) -> dict[str, ModuleInfo]:
    """Discover modules from a HuggingFace source."""
    repo_id = source.hf_repo_id
    if not repo_id:
        return {}

    fs = _get_hf_filesystem()
    base_path = f"datasets/{repo_id}/data"
    module_infos: dict[str, ModuleInfo] = {}

    # Auto-detect or use explicit kind
    kind = source.kind

    if kind == "module" or (kind is None and not fs.exists(base_path)):
        # Single module: check for a lead table at data root or repo root.
        #
        # `_probe_module_at_path` is the whole test, rather than `_find_lead_table` first and then a
        # probe. It used to be both, and the duplicate decided *which candidate to stop at*: the probe
        # answers from `manifest.artifact.files` where a manifest exists, so a directory holding only
        # an unattested leftover parquet satisfied the outer check, returned no ModuleInfo, and
        # `break` then skipped the candidate that would have worked.
        for candidate_path in (base_path, f"datasets/{repo_id}"):
            name = source.name or repo_id.split("/")[-1]
            info = _probe_module_at_path(fs, candidate_path, "hf", name, source.url, repo_id)
            if info:
                module_infos[name] = info
                break
        return module_infos

    # Collection: scan subfolders
    if not fs.exists(base_path):
        return module_infos

    entries = fs.ls(base_path, detail=True)
    for entry in entries:
        if entry["type"] == "directory":
            folder_name = entry["name"].split("/")[-1]
            if folder_name in module_infos:
                continue
            info = _probe_module_at_path(fs, entry["name"], "hf", folder_name, source.url, repo_id)
            if info:
                module_infos[folder_name] = info

    return module_infos


def _discover_fsspec_source(source: Source) -> dict[str, ModuleInfo]:
    """Discover modules from a generic fsspec source."""
    protocol = source.protocol
    fs = _get_fsspec_filesystem(protocol, source.url)
    module_infos: dict[str, ModuleInfo] = {}

    # Determine the base path (strip protocol prefix)
    if "://" in source.url:
        raw_path = source.url.split("://", 1)[1]
    else:
        raw_path = source.url

    # For GitHub, strip org/repo from the path for fs operations
    if protocol == "github":
        parts = raw_path.strip("/").split("/")
        base_path = "/".join(parts[2:]) if len(parts) > 2 else ""
    else:
        base_path = raw_path.rstrip("/")

    kind = source.kind

    if kind == "module":
        name = source.name or base_path.split("/")[-1] if base_path else "unknown"
        info = _probe_module_at_path(fs, base_path, protocol, name, source.url, source.url)
        if info:
            module_infos[name] = info
        return module_infos

    # Auto-detect: is the root itself a single module? The probe is the test (see the HF branch
    # above) — asking `_find_lead_table` first would let an unattested leftover parquet at the root
    # return "yes, a module" and then return nothing, skipping the collection scan below.
    if kind is None:
        name = source.name or base_path.split("/")[-1] if base_path else "unknown"
        info = _probe_module_at_path(fs, base_path, protocol, name, source.url, source.url)
        if info:
            module_infos[name] = info
            return module_infos

    # Collection: scan subfolders
    _VERSION_RE = re.compile(r"^v(\d+)$")
    entries = fs.ls(base_path, detail=True) if base_path else fs.ls("", detail=True)
    for entry in entries:
        entry_type = entry.get("type", "")
        if entry_type == "directory":
            folder_name = entry["name"].split("/")[-1]
            if folder_name in module_infos:
                continue
            # Try flat layout first: {name}/weights.parquet
            info = _probe_module_at_path(fs, entry["name"], protocol, folder_name, source.url, source.url)
            if info:
                module_infos[folder_name] = info
                continue
            # Versioned layout: {name}/v{N}/weights.parquet — find highest
            try:
                sub_entries = fs.ls(entry["name"], detail=True)
            except Exception:
                continue
            best_version = -1
            best_path: Optional[str] = None
            for sub in sub_entries:
                if sub.get("type") == "directory":
                    sub_name = sub["name"].split("/")[-1]
                    m = _VERSION_RE.match(sub_name)
                    if m and int(m.group(1)) > best_version:
                        best_version = int(m.group(1))
                        best_path = sub["name"]
            if best_path:
                info = _probe_module_at_path(fs, best_path, protocol, folder_name, source.url, source.url)
                if info:
                    module_infos[folder_name] = info

    return module_infos


def discover_modules_from_source(source: Source) -> dict[str, ModuleInfo]:
    """
    Discover modules from a single source.

    Dispatches to HF-specific or generic fsspec discovery based on the source URL.
    """
    try:
        if source.is_hf:
            return _discover_hf_source(source)
        return _discover_fsspec_source(source)
    except Exception as e:
        log_message(
            message_type="warning",
            action="discover_modules_from_source",
            source_url=source.url,
            message=f"Failed to discover modules from {source.url}: {e}",
        )
        return {}


def discover_all_modules() -> dict[str, ModuleInfo]:
    """
    Discover modules from all configured sources in modules.yaml.

    Earlier sources take precedence on name collisions.
    """
    all_modules: dict[str, ModuleInfo] = {}
    for source in MODULES_CONFIG.sources:
        discovered = discover_modules_from_source(source)
        for name, info in discovered.items():
            if name not in all_modules:
                all_modules[name] = info
                continue
            # Earlier-source-wins is the rule, but it was silent, and the shipped `modules.yaml`
            # lists the HuggingFace collection first while `_ensure_local_source` appends. So a
            # module you register locally under a name already published — ten of those names are
            # present by default — is shadowed by the remote one and annotates with somebody else's
            # bytes, with nothing anywhere saying so. Reported by just-module-creator, 2026-08-20.
            shadowed = all_modules[name]
            if shadowed.lead_url == info.lead_url:
                continue
            log_message(
                message_type="warning",
                action="module_name_collision",
                module=name,
                using=shadowed.lead_url,
                shadowed=info.lead_url,
                reason=(
                    "two sources supply a module with this name; the earlier source wins. Rename "
                    "the local module if you meant to use it instead of the published one."
                ),
            )

    log_message(
        message_type="info",
        action="discover_all_modules",
        modules=list(all_modules.keys()),
        sources=[s.url for s in MODULES_CONFIG.sources],
    )
    return all_modules


def discover_hf_modules(repo_ids: Optional[list[str]] = None) -> dict[str, ModuleInfo]:
    """
    Discover modules from HuggingFace repositories.

    Backward-compatible wrapper. If repo_ids is provided, scans those repos.
    Otherwise uses all configured sources from modules.yaml.

    Args:
        repo_ids: Optional list of HF repo IDs. If None, uses all configured sources.

    Returns:
        Mapping of module names to ModuleInfo.
    """
    if repo_ids is not None:
        # Explicit repo list: build Source objects and discover
        module_infos: dict[str, ModuleInfo] = {}
        for repo_id in repo_ids:
            source = Source(url=repo_id)
            discovered = discover_modules_from_source(source)
            for name, info in discovered.items():
                if name not in module_infos:
                    module_infos[name] = info
        return module_infos

    # Default: use all configured sources
    return discover_all_modules()


# On a version bump, drop stale HF-cached module snapshots BEFORE the first
# discovery/read, so a republished module isn't shadowed by an old cached revision.
# Cache housekeeping must never break import — swallow any failure.
try:
    invalidate_module_cache_on_version_change()
except Exception as _cache_exc:  # noqa: BLE001 - best-effort housekeeping
    log_message(
        message_type="warning",
        action="module_cache_invalidation_failed",
        error=str(_cache_exc),
    )

# Cache discovered modules at import time
MODULE_INFOS: dict[str, ModuleInfo] = discover_hf_modules()
DISCOVERED_MODULES: list[str] = sorted(list(MODULE_INFOS.keys()))


def refresh_modules() -> dict[str, ModuleInfo]:
    """Reload modules.yaml from disk, re-discover all modules, and update globals.

    This allows runtime registration/unregistration of custom modules
    without restarting the process.

    Returns:
        The refreshed MODULE_INFOS dict.
    """
    import just_dna_pipelines.module_config as mc
    global MODULES_CONFIG, HF_REPO_ID

    mc.MODULES_CONFIG = mc._load_config()
    mc.DEFAULT_REPOS[:] = [
        s.hf_repo_id for s in mc.MODULES_CONFIG.sources
        if s.is_hf and s.hf_repo_id is not None
    ]
    MODULES_CONFIG = mc.MODULES_CONFIG
    DEFAULT_REPOS[:] = mc.DEFAULT_REPOS
    HF_DEFAULT_REPOS[:] = mc.DEFAULT_REPOS
    HF_REPO_ID = HF_DEFAULT_REPOS[0] if HF_DEFAULT_REPOS else ""

    fresh = discover_all_modules()
    # Update existing entries and add new ones first (readers always see
    # valid data), then remove stale keys.  The previous clear()+update()
    # pattern left an empty window that caused crashes when other threads
    # read MODULE_INFOS concurrently (e.g. PRS background task).
    MODULE_INFOS.update(fresh)
    for stale_key in list(MODULE_INFOS.keys()):
        if stale_key not in fresh:
            MODULE_INFOS.pop(stale_key, None)
    DISCOVERED_MODULES[:] = sorted(MODULE_INFOS.keys())

    log_message(
        message_type="info",
        action="refresh_modules",
        modules=list(DISCOVERED_MODULES),
    )
    return MODULE_INFOS


class ModuleTable(str, Enum):
    """Tables available in each annotator module."""
    ANNOTATIONS = "annotations"
    STUDIES = "studies"
    WEIGHTS = "weights"
    SOURCES = "sources"
    CONCORDANCE = "clin_sig_concordance"
    CLINICAL_ASSERTIONS = "clinical_assertions"
    PGS = "pgs"
    # Compound-phenotype tables (format 0.7); read by the phenotype caller, not the weights engine.
    HAPLOTYPES = "haplotypes"
    DIPLOTYPES = "diplotypes"
    ALLELE_FUNCTION = "allele_function"
    ACTIVITY_PHENOTYPE = "activity_phenotype"
    # Positions a haplotype leaves open (format 0.14); read by the phenotype caller with HAPLOTYPES.
    HAPLOTYPE_OPEN_POSITIONS = "haplotype_open_positions"
    # The meta-table (format 0.8); read by the report, never by the engine.
    META = "meta"
    META_RESOLVED = "meta_resolved"
    # A prediction model's terms and its score's reference groups (format 0.12); read by `model_caller`.
    MODEL_TERMS = "model_terms"
    SCORE_REFERENCES = "score_references"
    # Whichever table family carries this module's rows — weights for most, pharm_variants for a
    # pharmacogenomics module. Ask for this rather than WEIGHTS unless you truly need weights.
    LEAD = "lead"


# The lead-table families a phenotype module can be led by. `diplotypes` outranks `haplotypes` in
# `LEAD_TABLES`, so an enumerative module leads with `diplotypes`; a score-and-bin one may lead with
# `activity_phenotype` or `allele_function`. `haplotypes` alone (no combiner) is `"unsupported"`.
# Defined above `module_kind` (which reads it) on purpose — a helper a discovery-time function needs
# must be defined before it, per the pattern the rest of this module documents.
_PHENOTYPE_LEAD_TABLES = frozenset(
    # `haplotype_open_positions` (format 0.14) leads only a directory holding nothing else of these: it has
    # no haplotypes table, so no combiner, and reads as "unsupported", never as a variant module.
    {"diplotypes", "haplotypes", "allele_function", "activity_phenotype", "haplotype_open_positions"}
)


def module_kind(info: ModuleInfo) -> str:
    """Classify a module as ``"variant"``, ``"phenotype"``, ``"model"``, or ``"unsupported"``.

    A **model** module is led by ``model_terms`` and carries the ``meta`` table that states its link
    (``has_prediction_model``): ``model_caller`` evaluates it. Without that table it is ``"unsupported"``.

    A **phenotype** module is one the diplotype caller (``phenotype_caller``) handles rather than
    the per-position weights engine: its rows describe named alleles read together, not one match
    per site. The test is deliberately about the *combiner tables*, not the family name:

    * the lead table is one of the phenotype families, **and**
    * it carries a ``haplotypes`` table (which defines each allele's variants), **and**
    * it carries either ``diplotypes`` (enumerative combiner) or both ``allele_function`` and
      ``activity_phenotype`` (the score-and-bin combiner).

    Routing on the lead table keeps a weights- or pharm-led module — including a mixed one that
    happens to also ship a haplotypes table — on the ``"variant"`` path. ``"unsupported"`` is a
    phenotype-family lead with no usable combiner: it is neither the caller's job nor the weights
    engine's, and it stays a recorded skip exactly as it is today.
    """
    if info.lead_table == "model_terms":
        return "model" if has_prediction_model(info) else "unsupported"
    if info.lead_table not in _PHENOTYPE_LEAD_TABLES:
        return "variant"
    if has_pair_combiner(info):
        return "phenotype"
    return "unsupported"


def has_pair_combiner(info: ModuleInfo) -> bool:
    """Whether the module carries what the diplotype caller needs, whatever its lead table.

    A ``haplotypes`` table plus a combiner: ``diplotypes`` (enumerative), or both
    ``allele_function`` and ``activity_phenotype`` (score and bin). A phenotype-led module with it is
    a phenotype module (``module_kind``); a weights-led one with it (Longevity Map 2.0.0 reads APOE as
    its ε pair) goes through the weights engine **and** the caller (RM8).
    """
    has_enumerative = info.diplotypes_url is not None
    has_score_and_bin = (
        info.allele_function_url is not None and info.activity_phenotype_url is not None
    )
    return info.haplotypes_url is not None and (has_enumerative or has_score_and_bin)


def has_prediction_model(info: ModuleInfo) -> bool:
    """Whether the module carries a prediction model the model caller can evaluate, whatever its lead table.

    ``model_terms`` (the coefficients) plus ``meta`` (the scored rows stating each model's link and outcomes).
    ``model_terms`` comes after every variant family in ``LEAD_TABLES``, so a module that also has variant rows is weights-led: it goes
    through the weights engine **and** the model caller, as a module with haplotype pairs does (RM8).
    """
    return info.model_terms_url is not None and info.meta_url is not None


class SpeciesMismatchError(ValueError):
    """The modules asked for are not for the sample's species (`species_refusal`'s reason)."""


def species_refusal(sample_species: Optional[str], module_names: list[str]) -> str:
    """Why these modules may not run on a sample of this species, or `""` when they may (RM22): another
    species, or an unknown one. A module on another assembly is left out by the engine, one module at a time
    (`builds.module_assembly_refusal`).

    The one verdict every way of starting an annotation asks before anything runs: the MCP's and the API's
    `start_annotation`, `annotation_runner.run_annotation` and the engine itself. A name discovery does not
    know is left to the caller's own check.
    """
    known = {name: MODULE_INFOS[name].requirement for name in module_names if name in MODULE_INFOS}
    return annotation_refusal(sample_species, known)


def require_modules_fit(sample_species: Optional[str], module_names: list[str]) -> None:
    """Raise `SpeciesMismatchError` with `species_refusal`'s reason when there is one."""
    refused = species_refusal(sample_species, module_names)
    if refused:
        raise SpeciesMismatchError(refused)


def get_module_info(module_name: str) -> ModuleInfo:
    """Get ModuleInfo for a specific module."""
    if module_name not in MODULE_INFOS:
        raise ValueError(f"Module {module_name} not found in discovered modules")
    return MODULE_INFOS[module_name]


def get_module_table_url(module_name: str, table: str | ModuleTable, module_info: Optional[ModuleInfo] = None) -> str:
    """
    Get the URL for a specific module table.

    Args:
        module_name: Name of the module (e.g., "longevitymap")
        table: Table name or ModuleTable enum
        module_info: Optional ModuleInfo. If not provided, uses global MODULE_INFOS.
    """
    info = module_info or get_module_info(module_name)
    table_name = table.value if isinstance(table, ModuleTable) else table

    # "lead" is the alias; the family's own name resolves the same way, so a caller iterating table
    # names gets the real URL rather than the protocol-less fallback at the end of this function.
    if table_name in ("lead", info.lead_table):
        return info.lead_url
    elif table_name == "weights":
        if not info.weights_url:
            raise ValueError(
                f"Module {module_name} has no weights table — it is led by {info.lead_table}. "
                f"Ask for ModuleTable.LEAD instead."
            )
        return info.weights_url
    elif table_name == "annotations":
        if not info.annotations_url:
            raise ValueError(f"Module {module_name} does not have an annotations table")
        return info.annotations_url
    elif table_name == "studies":
        if not info.studies_url:
            raise ValueError(f"Module {module_name} does not have a studies table")
        return info.studies_url
    elif table_name == "sources":
        if not info.sources_url:
            raise ValueError(f"Module {module_name} does not have a sources table")
        return info.sources_url
    elif table_name == "clin_sig_concordance":
        if not info.concordance_url:
            raise ValueError(f"Module {module_name} does not have a clin_sig_concordance table")
        return info.concordance_url
    elif table_name == "clinical_assertions":
        if not info.clinical_assertions_url:
            raise ValueError(f"Module {module_name} does not have a clinical_assertions table")
        return info.clinical_assertions_url
    elif table_name == "pgs":
        if not info.pgs_url:
            raise ValueError(f"Module {module_name} does not have a pgs table")
        return info.pgs_url
    elif table_name == "haplotypes":
        if not info.haplotypes_url:
            raise ValueError(f"Module {module_name} does not have a haplotypes table")
        return info.haplotypes_url
    elif table_name == "diplotypes":
        if not info.diplotypes_url:
            raise ValueError(f"Module {module_name} does not have a diplotypes table")
        return info.diplotypes_url
    elif table_name == "allele_function":
        if not info.allele_function_url:
            raise ValueError(f"Module {module_name} does not have an allele_function table")
        return info.allele_function_url
    elif table_name == "activity_phenotype":
        if not info.activity_phenotype_url:
            raise ValueError(f"Module {module_name} does not have an activity_phenotype table")
        return info.activity_phenotype_url
    elif table_name == "haplotype_open_positions":
        if not info.haplotype_open_positions_url:
            raise ValueError(f"Module {module_name} does not have a haplotype_open_positions table")
        return info.haplotype_open_positions_url
    elif table_name == "meta":
        if not info.meta_url:
            raise ValueError(f"Module {module_name} does not have a meta table")
        return info.meta_url
    elif table_name == "meta_resolved":
        if not info.meta_resolved_url:
            raise ValueError(f"Module {module_name} does not have a meta_resolved table")
        return info.meta_resolved_url
    elif table_name == "model_terms":
        if not info.model_terms_url:
            raise ValueError(f"Module {module_name} does not have a model_terms table")
        return info.model_terms_url
    elif table_name == "score_references":
        if not info.score_references_url:
            raise ValueError(f"Module {module_name} does not have a score_references table")
        return info.score_references_url

    # Fallback for unknown tables
    return f"{info.path}/{table_name}.parquet"


def scan_module_table(
    module_name: str,
    table: str | ModuleTable,
    cache_dir: Optional[str] = None,
    module_info: Optional[ModuleInfo] = None,
) -> pl.LazyFrame:
    """
    Lazily scan a module table.

    Uses Polars' native support for various storage backends.

    Args:
        module_name: Name of the module (e.g., "longevitymap")
        table: Which table to load (annotations, studies, weights)
        cache_dir: Optional local cache directory
        module_info: Optional ModuleInfo for the module

    Returns:
        LazyFrame for memory-efficient processing
    """
    url = get_module_table_url(module_name, table, module_info=module_info)
    return pl.scan_parquet(url)


def scan_module_weights(module_name: str) -> pl.LazyFrame:
    """Convenience function to scan a module's weights table."""
    return scan_module_table(module_name, ModuleTable.WEIGHTS)


def scan_module_annotations(module_name: str) -> pl.LazyFrame:
    """Convenience function to scan a module's annotations table."""
    return scan_module_table(module_name, ModuleTable.ANNOTATIONS)


def scan_module_studies(module_name: str) -> pl.LazyFrame:
    """Convenience function to scan a module's studies table."""
    return scan_module_table(module_name, ModuleTable.STUDIES)


def get_all_modules() -> list[str]:
    """Return all discovered modules."""
    return DISCOVERED_MODULES.copy()


def validate_module(module_name: str) -> bool:
    """Check if a module name is valid (exists in discovered modules)."""
    return module_name.lower() in [m.lower() for m in DISCOVERED_MODULES]


def validate_modules(module_names: list[str]) -> list[str]:
    """
    Validate and filter a list of module names.

    Returns only valid modules that exist in DISCOVERED_MODULES.
    """
    valid = []
    for name in module_names:
        name_lower = name.lower()
        for discovered in DISCOVERED_MODULES:
            if discovered.lower() == name_lower:
                valid.append(discovered)
                break
    return valid


def local_module_path(url: str) -> Optional[Path]:
    """The filesystem path a module URL names, or ``None`` when it names a remote one.

    The one predicate for "are these bytes on this machine", so that a caller does not have to
    guess at prefixes. A local module's URL is a bare absolute path (`_build_url` returns the path
    unchanged for the `file` protocol), and `startswith("/")` — the test three call sites used to
    apply — answers *False* for every Windows path, so a locally-installed module was rendered as
    a HuggingFace one there and its logo was never served. A legacy `file://` URL is still
    accepted: an artifact written before the fix may carry one.
    """
    if not url:
        return None
    if "://" in url and not url.startswith("file://"):
        return None  # hf://, http(s)://, s3://, github://, …
    raw = url[len("file://"):] if url.startswith("file://") else url
    if not raw:
        return None
    # Absolute in *either* grammar, so the answer does not change with the interpreter's platform:
    # `Path("C:/Users/…").is_absolute()` is False on POSIX and True on Windows, and a test that can
    # only run on one of them is no fence at all. There is no false positive to trade away — a
    # relative path is relative in both grammars — and the URL was produced by fsspec on the same
    # machine that is now asking, so the native reading is the one that matters in production.
    if not (PurePosixPath(raw).is_absolute() or PureWindowsPath(raw).is_absolute()):
        return None
    return Path(raw)


def is_local_module_url(url: str) -> bool:
    """Whether the URL names a module on this filesystem. See `local_module_path`."""
    return local_module_path(url) is not None


def local_module_dir(info: Optional[ModuleInfo]) -> Optional[Path]:
    """The module's directory when its bytes live on this filesystem, else ``None``.

    A registry install or a local compile is a real directory under the registered-modules dir
    (the local source's URL is a bare absolute path, so `ModuleInfo.path` is that directory). An
    HF- or HTTP-discovered module has a relative or remote base path and no local directory —
    `scan_module_table` goes straight to the parquet URL and never fetches a manifest.
    """
    if info is None:
        return None
    path = Path(info.path)
    if not path.is_absolute() or not path.is_dir():
        return None
    return path


ModuleSource = Literal["hf", "catalog", "local", "remote"]


def module_source(info: Optional[ModuleInfo]) -> Optional[ModuleSource]:
    """Where a discovered module's bytes came from, for the analysis UI's source tag.

    ``hf`` and ``remote`` are read in place from a configured source; ``catalog`` and ``local`` are
    directories on this machine, told apart by the manifest: a registry download carries the
    server's ``published_at``, a local compile does not. ``None`` when discovery knows nothing
    about the module.
    """
    if info is None:
        return None
    if local_module_dir(info) is None:
        return "hf" if info.lead_url.startswith("hf://") else "remote"
    return "catalog" if info.manifest_published_at else "local"


def _read_manifest_or_reason(path: Path) -> tuple[Optional[ModuleManifest], str]:
    """The validated manifest, or ``None`` and why it could not be read."""
    try:
        return read_manifest(path), ""
    except (ValueError, OSError) as exc:
        return None, str(exc)


def _stated_version_and_digest(path: Path) -> tuple[Optional[str], Optional[str]]:
    """``identity.version`` and ``artifact.digest`` exactly as a manifest states them, unvalidated."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    identity = raw.get("identity") or {}
    artifact = raw.get("artifact") or {}
    return identity.get("version") or None, artifact.get("digest") or None


def read_module_provenance(
    info: Optional[ModuleInfo],
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """``(version, artifact digest, weighting)`` for the module, as far as the source states them.

    `None` means *not established*, never "unversioned" or "unverified".

    Two sources answer, in order. A local install or a local compile puts `manifest.json` on disk
    and is the richer path — it can also fall back to the authored spec for a version the compiler
    left null. A remote source answers from whatever its published manifest stated at discovery
    time, which `ModuleInfo` now carries: discovery already fetched and validated that manifest to
    decide the module's kind, and used to drop everything but the file list, so a remotely
    discovered module reported *Not stated* for facts we had already read. A module published
    before manifests existed — every one of ours on HuggingFace today — still answers `None` to all
    three, which is the honest answer rather than a degraded one.

    The digest is the value the module **claims** — read from its manifest, not recomputed here.
    Whether the files match it is `check_module_files`, a separate answer the engine records beside
    it; only that answer may be presented to a reader as a check.

    `weighting` is the module's own statement of what its authored `weight` column *means* — scale,
    method, free-text note (format 0.6, RM92). It exists because `weight` is a bare float with no
    unit column, so nothing in a pre-0.6 artifact could say what scale it runs on; the report shows a
    per-module net weight, and a reader cannot interpret that number without it. **Absent is
    `None`, and `None` means the module has not said — never that its weights are comparable to
    anything else's.**
    """
    module_dir = local_module_dir(info)
    if module_dir is None:
        # No manifest on disk. Fall back to what the remote source's own manifest stated, which is
        # `None` on all three for a source that publishes none.
        if info is None:
            return (None, None, None)
        return (info.manifest_version, info.manifest_digest, info.manifest_weighting)

    manifest_path = module_dir / "manifest.json"
    version: Optional[str] = None
    digest: Optional[str] = None
    weighting: Optional[str] = None
    if manifest_path.exists():
        manifest, reason = _read_manifest_or_reason(manifest_path)
        if manifest is not None:
            version = manifest.identity.version or None
            digest = manifest.artifact.digest or None
            weighting = _weighting_summary(manifest)
        else:
            log_message(
                message_type="warning",
                action="unreadable_module_manifest",
                path=str(manifest_path),
                reason=reason,
            )
            # One field failing strict validation (a registry install whose namespace is `author-A`,
            # not lowercase) used to discard the whole manifest, so the report said *Not stated* for a
            # version and digest the file states plainly. Both are the module's own claim, which is
            # all this table records, so read them as written.
            version, digest = _stated_version_and_digest(manifest_path)

    # The compiler leaves `identity.version` null — the registry stamps identity at publish time —
    # so a locally-compiled module's version lives only in the authored spec.
    if version is None:
        version = spec_version(module_dir) or None

    # A local manifest that is silent on a field must not lose what discovery already read from the
    # source. Never the reverse: an on-disk manifest describes the bytes we actually annotated with.
    if info is not None:
        version = version or info.manifest_version
        digest = digest or info.manifest_digest
        weighting = weighting or info.manifest_weighting

    return (version, digest, weighting)


def module_readme_hash(module_dir: Optional[Path]) -> tuple[Optional[str], Optional[bool]]:
    """The README a report read, as the module's publisher recorded it, and whether the file here is that one.

    A module's README sits outside ``artifact.digest`` and ``content_signature`` on purpose (correcting a caveat is
    a patch, never a new content identity), and its own hash is ``manifest.readme.sha256``. The report takes
    section intros, the heritability table and trait descriptions from it, so two renders of one digest can say
    different things: on 2026-12-24 a copy downloaded at 03:27 and one at 12:30 had the same digest, the same
    tables and different READMEs, and a report's record could not tell them apart.

    Returns ``(recorded sha256, matches)``: the recorded hash without its ``sha256:`` prefix, None where the
    manifest states none; ``matches`` is None where there is no recorded hash or no README to compare, so a
    reader of the record never takes "not checked" for "the same". Read from the JSON as written: a manifest one
    strict field fails still states this hash plainly.
    """
    if module_dir is None or not (module_dir / "manifest.json").exists():
        return (None, None)
    entry = json.loads((module_dir / "manifest.json").read_text(encoding="utf-8")).get("readme")
    recorded = entry.get("sha256") if isinstance(entry, dict) else None
    if not isinstance(recorded, str) or not recorded:
        return (None, None)
    recorded = recorded.removeprefix("sha256:")
    readme = module_dir / "README.md"
    if not readme.exists():
        return (recorded, None)
    return (recorded, hashlib.sha256(readme.read_bytes()).hexdigest() == recorded)


def check_module_files(info: Optional[ModuleInfo]) -> tuple[Optional[bool], str]:
    """Whether the module's files on this machine are the ones its own manifest describes (RM7).

    ``(True, "")`` when every artifact file hashes to its declared value and the recomputed
    ``artifact.digest`` equals the manifest's; ``(False, reason)`` when they do not, with the format
    library's own words; ``(None, reason)`` when nothing was checked. ``None`` is never "fine".

    Two call sites of ``verify_manifest``, as its docstring prescribes: a Catalog install (the
    manifest carries the registry's ``published_at``) must also say the registry compiled it
    (``require_marketplace=True``); a local compile has no registry behind it, so only the hashes and
    the digest are checked. A module read in place from HuggingFace or another remote source has no
    directory here: checking it would mean downloading every file the engine reads by URL, so it is
    reported as not checked.
    """
    module_dir = local_module_dir(info)
    if module_dir is None:
        return None, "read in place from its source, so its files were not checked on this machine"
    manifest_path = module_dir / "manifest.json"
    if not manifest_path.exists():
        return None, "it has no manifest.json to check its files against"
    manifest, reason = _read_manifest_or_reason(manifest_path)
    if manifest is None:
        return None, f"its manifest.json could not be read: {reason}"
    try:
        verify_manifest(module_dir, manifest, require_marketplace=module_source(info) == "catalog")
    except IntegrityError as exc:
        return False, str(exc)
    return True, ""


class ModuleOutputMapping(BaseModel):
    """Mapping of output files to their source modules."""
    module: str
    # Which table family actually carried this module's rows. The output file is named
    # `{module}_weights.parquet` whatever the family, because every downstream consumer globs for
    # that; this says what is really inside, so `pharmgkb_weights.parquet` is not read as weights.
    lead_table: str = "weights"
    weights_path: Optional[str] = None
    logo_path: Optional[str] = None
    metadata_path: Optional[str] = None
    # Which module *bytes* produced these rows, so a saved report can be tied to them and a stale
    # one can be told from a current one. All three are `None` where the acquisition path does not
    # state them — see `read_module_provenance`: HF discovery reads the parquet URL and nothing
    # else, so only `source_url` is known there. `None` means not established, never "none".
    version: Optional[str] = None
    digest: Optional[str] = None
    source_url: Optional[str] = None
    # What the module says its `weight` column means (format 0.6, RM92), verbatim. `None` means the
    # module has not said, which a reader must not take as "these weights are comparable".
    weighting: Optional[str] = None
    # Whether the module's files matched its own manifest when this run read them
    # (`check_module_files`): True, False, or None for not checked (a remote module, no manifest).
    # `files_check` carries the reason for False or None. A manifest written before RM7 reads None.
    files_match: Optional[bool] = None
    files_check: Optional[str] = None
    # How many of the module's positions this run read, and why each other one has no row
    # (`restoration.site_coverage`: "sites", "read", then one count per `COVERAGE_REASONS` key).
    # None for a module without coordinates, a phenotype module, or a manifest written before it.
    coverage: Optional[dict[str, int]] = None
    # A phenotype module (haplotypes + a combiner) is annotated by the diplotype caller, not the
    # weights engine, and writes `{module}_phenotypes.parquet` instead of a weights parquet. Default
    # "variant" keeps every manifest written before this valid, and its variant counts untouched.
    # A "variant" module that also carries haplotypes and a combiner writes both parquets, and its
    # `phenotypes_path` is set (`has_pair_combiner`, RM8).
    kind: Literal["variant", "phenotype", "model"] = "variant"
    phenotypes_path: Optional[str] = None
    # A module with a prediction model (`has_prediction_model`, RM24) writes `{module}_model.parquet`, one row
    # per outcome. Set on a "model" module and on a "variant" one that carries a model beside its rows.
    model_path: Optional[str] = None


class AnnotationManifest(BaseModel):
    """Manifest describing all annotation outputs for a user's VCF."""
    user_name: str
    sample_name: str
    source_vcf: str
    # Where the outputs were written. Stated rather than reconstructed from `modules[0]`, which is
    # not there to reconstruct from when every selected module was skipped.
    output_dir: str = ""
    # The sample's species as its details gave it, the vocabulary id it resolves to, and the assembly its
    # positions were read on (`builds.analysed_build`). `steps_off` names each step this run and its report
    # leave out for the species, with the reason (`species.steps_off`); empty for a human sample. All absent
    # from a manifest written before other species were read, which was a human run.
    species: Optional[str] = None
    species_id: Optional[str] = None
    reference_genome: Optional[str] = None
    # For a sample of another species, how its assembly is known (`species_assemblies.KnownFrom`).
    assembly_known_from: Optional[str] = None
    steps_off: dict[str, str] = {}
    modules: list[ModuleOutputMapping]
    # Modules asked for that produced no output, by name → reason: an unjoinable lead family
    # (skipped) or an error (failed). Absent from `modules`, so recorded here instead of lost.
    skipped_modules: dict[str, str] = {}
    failed_modules: dict[str, str] = {}
    # Rows that actually matched a module entry — NOT the height of the parquets, which keep the
    # unmatched rows of a position join on purpose.
    total_variants_annotated: int = 0
    # Rows reported from the *absence* of a call: the module authored the reference genotype and the
    # callset, being variant-only, emitted no record at that site. Held apart from the annotated
    # total because these were inferred, never observed, and a reader is owed that distinction.
    restored_variants: dict[str, int] = {}
    total_variants_restored: int = 0
    # Hom-ref rows that would have been restored but sit in a region where a missing call does not
    # mean reference (GIAB low-mappability + segmental duplications; see hard_regions.py), per module.
    # `restoration_mask` says which mask was in force, or why none was: without it the counts are
    # absent rather than zero, because nothing was checked.
    restoration_withheld_hard_region: dict[str, int] = {}
    restoration_mask: Optional[str] = None
    # Compound-phenotype calls, counted apart from the variant totals for the same reason restored
    # rows are: a phenotype call is a different kind of result from a per-variant annotation, and
    # folding it into `total_variants_annotated` would misreport both. Per-module status counts
    # (`{module: {status: n}}`) and the number of `called` genes across the run.
    phenotype_calls: dict[str, dict[str, int]] = {}
    total_phenotypes_called: int = 0
    # Prediction models, counted apart again: per module, its models by status (`called`, `inferred`,
    # `not_assessed`), and the number of models across the run that gave a prediction.
    model_predictions: dict[str, dict[str, int]] = {}
    total_models_predicted: int = 0
    # Execution metrics
    duration_sec: Optional[float] = None
    cpu_percent: Optional[float] = None
    peak_memory_mb: Optional[float] = None
    timestamp: Optional[str] = None  # ISO format
