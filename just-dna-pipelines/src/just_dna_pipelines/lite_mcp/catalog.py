"""What this installation holds: genomes, annotation modules, and trial installs of new modules.

Read-only except for :func:`install_module` / :func:`uninstall_module`, which copy a compiled
module directory into the registered-modules dir the same way a registry download does (route A in
just-module-creator's ``module-install-local``), so the digest the author compiled is the digest
that runs. Installs made here are recorded in a ledger outside the module directory, which is what
lets a later install replace an earlier iteration without ever touching a registry install.
"""

from __future__ import annotations

import json
import uuid
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple, Optional

import polars as pl
from pydantic import BaseModel, Field

from just_dna_pipelines.annotation import hf_modules
from just_dna_pipelines.annotation.annotation_runner import sample_name_from_vcf
from just_dna_pipelines.annotation.builds import UNKNOWN_BUILD, read_parquet_build
from just_dna_pipelines.annotation.module_icons import chosen_icon, manifest_display
from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from just_dna_pipelines.input_formats import (
    INPUT_FORMAT_KEY,
    InputKind,
    input_kind_of_record,
    recognise,
    sample_files,
)
from just_dna_pipelines.lite_mcp.samples import (
    configured_species,
    first_stated_species,
    read_details_many,
    species_by_partition,
    vcf_partitions,
)
from just_dna_pipelines.annotation.hf_modules import (
    ModuleInfo,
    ModuleTable,
    local_module_dir,
    module_kind,
    read_module_provenance,
    scan_module_table,
)
from just_dna_pipelines.annotation.resources import (
    default_sample_aliases,
    list_default_sample_alias_map,
    get_user_input_dir,
    get_user_output_dir,
)
from just_dna_pipelines import module_config
from just_dna_pipelines.species import (
    HUMAN_ID,
    RequirementSource,
    Species,
    SpeciesCapabilities,
    SpeciesStatus,
    resolve_species,
    species_filter,
)
from just_dna_pipelines.module_config import (
    find_lead_table,
    get_config_path,
    get_immutable_config,
)
from just_dna_pipelines.module_registry import (
    CUSTOM_MODULES_DIR,
    refresh_module_registry,
    register_downloaded_module,
    unregister_custom_module,
)

class SampleInfo(BaseModel):
    """One genome this installation can annotate."""

    sample_id: str = Field(description="`user/sample`; pass this to start_annotation")
    user: str
    sample: str
    vcf_path: Optional[str] = Field(None, description="The sample's file: a VCF, or a genotyping-chip export")
    vcf_size_mb: Optional[float] = None
    input_format: Optional[str] = Field(None, description="What the file is, by its content: an id of GET "
                                        "/api/samples/formats (vcf, 23andme, ancestrydna, ...); the normalized "
                                        "file's record when there is one, else read from the file's head; null "
                                        "when its content is none the app knows")
    input_kind: Optional[InputKind] = Field(None, description="sequencing, or chip: a genotyping chip, where a "
                                            "position the file does not list was not tested and nothing is "
                                            "inferred; null with input_format")
    normalized: bool = Field(description="A normalized parquet exists (it may still be stale for new QC filters)")
    label: Optional[str] = None
    aliases: list[str] = Field(default_factory=list)
    license: Optional[str] = None
    reference_genome: str = Field("GRCh38", description="analysed_build, else declared_build, else GRCh38 before "
                                  "normalization and `unknown` for a prepared copy that names no build; for a "
                                  "sample of another species never GRCh38: its declared build when that is one "
                                  "of the species' assemblies, else empty until normalization names it")
    analysed_build: Optional[str] = Field(None, description="The build the normalized parquet is on; null before normalization")
    lifted_from: Optional[str] = Field(None, description="The build normalization lifted the file from, when it did")
    declared_build: Optional[str] = Field(None, description="The build the sample form, else the public genome's config, names")
    species: Optional[str] = Field(None, description="The sample form's species as written, else the public genome's config; null when never given")
    species_id: Optional[str] = Field(None, description="The species' id in the vocabulary (GET /api/species); homo_sapiens when none was given; null when the text names no known species")
    species_status: SpeciesStatus = Field("not_given", description="recognised, not_given (read as human), other (the sample form's own \"Other\": no analysis) or unrecognised")
    capabilities: SpeciesCapabilities = Field(default_factory=SpeciesCapabilities, description="What the app can do for this sample's species; all false for an unrecognised one")
    sex: Optional[str] = None
    family_id: str = Field("", description="The sample's family label (its details hold all five family fields)")
    family_role: str = Field("", description="One of GET /api/kinship/vocabulary's family_roles ids, or empty")
    annotated_modules: list[str] = Field(default_factory=list, description="Modules with output from an earlier run")
    reports: int = 0


class PublicSample(BaseModel):
    """A configured public genome that has not been downloaded into any user directory yet."""

    alias: str = Field(description="Pass this to start_annotation; the worker downloads it on first use")
    label: str
    zenodo_url: str
    filename: str
    license: str
    reference_genome: str
    sex: Optional[str] = None


class SampleListing(BaseModel):
    samples: list[SampleInfo]
    public_not_downloaded: list[PublicSample]
    input_dir: str
    output_dir: str


def samples_without_folders(listing: SampleListing) -> SampleListing:
    """A listing for the public demo's visitors: where this server keeps its files is not theirs to read."""
    return listing.model_copy(update={"input_dir": "", "output_dir": "",
                                      "samples": [s.model_copy(update={"vcf_path": None}) for s in listing.samples]})


def _vcf_files(directory: Path) -> list[Path]:
    """The sample files of a user's input folder: VCFs by name, chip exports by content (`input_formats`)."""
    return sample_files(directory)


def input_of(sample_file: Path, sample_dir: Path) -> tuple[Optional[str], Optional[InputKind]]:
    """What a sample's file is: `(format id, sequencing or chip)`. The record normalization kept beside the
    parquet says it for a normalized sample; before that, and for a record written before the keys existed,
    the file's own content does (`input_formats.recognise`, read once per file version)."""
    facet = sample_dir / VCF_FACET_NAME
    if facet.is_file():
        record = json.loads(facet.read_text(encoding="utf-8"))
        if record.get(INPUT_FORMAT_KEY):
            return record[INPUT_FORMAT_KEY], input_kind_of_record(record) or "sequencing"
    found = recognise(sample_file)
    return (found.format.id, found.format.kind) if found.format is not None else (None, None)


def _clean_sex(value: str | None) -> Optional[str]:
    return None if value in (None, "", "N/A") else value


# What a module's run leaves in a sample's `modules/` folder, as `{module}_{kind}.parquet`: the weights engine's
# rows, the diplotype caller's pairs, the model caller's predictions. A module may write one or several.
RESULT_KINDS = ("weights", "phenotypes", "model")


def annotated_module_names(modules_dir: Path) -> list[str]:
    """Modules with output from an earlier run of this sample, whichever kind of output each wrote: a module
    that carries only a prediction model, or only haplotype pairs, has no ``_weights`` file and is annotated too."""
    if not modules_dir.is_dir():
        return []
    return sorted({
        p.name[: -len(f"_{kind}.parquet")] for kind in RESULT_KINDS for p in modules_dir.glob(f"*_{kind}.parquet")
    })


def _declared_or_default(species: Optional[Species], declared: Optional[str], prepared: bool = False) -> str:
    """The build to show for a sample whose prepared copy names none: its declared one, else GRCh38 before it is
    normalized (the upload's default, which normalization then checks), for a human sample (and one whose species
    the app does not know, as before); for a known other species its declared build only when that is one of the
    species' assemblies, else nothing. A dog's file is never shown as GRCh38, and neither is a person's prepared
    copy whose record names no build (`prepared`: written before the rows were asked, GitHub issue 57)."""
    if species is None or species.id == HUMAN_ID:
        return declared or (UNKNOWN_BUILD if prepared else "GRCh38")
    return declared if declared in species.assemblies else ""


def _sample_infos(found: list[tuple[str, Path]]) -> tuple[list[SampleInfo], set[str]]:
    """A `SampleInfo` for each `(user, VCF)`, their details read through one Dagster instance, and the Zenodo
    URLs of the public genomes among them."""
    output_root = get_user_output_dir()
    defaults = get_immutable_config().default_samples
    samples: list[SampleInfo] = []
    matched_defaults: set[str] = set()
    details = read_details_many([f"{u}/{sample_name_from_vcf(v)}" for u, v in found])
    for user_name, vcf in found:
        sample = sample_name_from_vcf(vcf)
        given = details[f"{user_name}/{sample}"]
        out = output_root / user_name / sample
        parquet_build = read_parquet_build(out)
        modules_dir = out / "modules"
        annotated = annotated_module_names(modules_dir)
        default = next(
            (d for d in defaults if d.filename and d.filename == vcf.name),
            None,
        )
        if default is not None:
            matched_defaults.add(default.zenodo_url)
        declared = given.reference_genome or (default.reference_genome if default else None) or None
        analysed = parquet_build.assembly_label if parquet_build else None
        species_text = given.species or (default.species if default else "")
        species = resolve_species(species_text)
        input_format, input_kind = input_of(vcf, out)
        samples.append(
            SampleInfo(
                sample_id=f"{user_name}/{sample}",
                user=user_name,
                sample=sample,
                vcf_path=str(vcf),
                vcf_size_mb=round(vcf.stat().st_size / 1e6, 1),
                input_format=input_format,
                input_kind=input_kind,
                normalized=(out / "user_vcf_normalized.parquet").exists(),
                label=default.label if default else None,
                aliases=sorted(default_sample_aliases(default)) if default else [],
                license=default.license or None if default else None,
                reference_genome=analysed or _declared_or_default(species.species, declared, parquet_build is not None),
                analysed_build=analysed,
                lifted_from=parquet_build.lifted_from if parquet_build else None,
                declared_build=declared,
                species=species_text or None,
                species_id=species.species_id,
                species_status=species.status,
                capabilities=species.capabilities,
                sex=_clean_sex(given.sex or (default.sex if default else None)),
                family_id=given.family_id,
                family_role=given.family_role,
                annotated_modules=annotated,
                reports=len(list((out / "reports").glob("*.html"))) if (out / "reports").is_dir() else 0,
            )
        )
    return samples, matched_defaults


def get_sample(user: str, sample: str) -> Optional[SampleInfo]:
    """The listed sample ``user/sample``, or None: that one file's details only, where `list_samples` reads every
    sample's (a route about one sample asked Dagster about all of the user's)."""
    found = [(u, vcf) for u, vcf in _sample_files(user) if sample_name_from_vcf(vcf) == sample]
    return _sample_infos(found[:1])[0][0] if found else None


def list_samples(user: Optional[str] = None) -> SampleListing:
    """Every VCF under ``data/input/users/*`` (or one user's), plus configured public genomes."""
    defaults = get_immutable_config().default_samples
    samples, matched_defaults = _sample_infos(_sample_files(user))
    public = [
        PublicSample(
            alias=sorted(default_sample_aliases(d), key=len)[0],
            label=d.label,
            zenodo_url=d.zenodo_url,
            filename=d.filename,
            license=d.license,
            reference_genome=d.reference_genome,
            sex=_clean_sex(d.sex),
        )
        for d in defaults
        if d.zenodo_url not in matched_defaults
    ]
    return SampleListing(
        samples=samples,
        public_not_downloaded=public,
        input_dir=str(get_user_input_dir()),
        output_dir=str(get_user_output_dir()),
    )


def find_sample(sample_id: str) -> Optional[SampleInfo]:
    """The listed sample whose id, bare name, or alias is *sample_id* — ``None`` when not unique."""
    key = sample_id.strip()
    listing = list_samples()
    exact = [s for s in listing.samples if s.sample_id == key]
    if exact:
        return exact[0]
    by_name = [s for s in listing.samples if s.sample == key or key.lower() in s.aliases]
    return by_name[0] if len(by_name) == 1 else None


def _sample_files(user: Optional[str] = None) -> list[tuple[str, Path]]:
    """`(user, VCF)` for every sample file of the installation (or one user's): the file system only, no Dagster."""
    input_root = get_user_input_dir()
    users = [user] if user else sorted(p.name for p in input_root.iterdir() if p.is_dir()) if input_root.is_dir() else []
    return [(user_name, vcf) for user_name in users for vcf in _vcf_files(input_root / user_name)]


class SampleRef(NamedTuple):
    """Which sample a file is, from its place and name alone."""

    sample_id: str
    user: str
    sample: str


def sample_refs() -> list[SampleRef]:
    """The samples `list_samples` lists, in its order, from the file system alone: what a cohort needs to know its
    members by. The full listing also reads every sample's details from Dagster (see `count_samples`)."""
    named = [(user, sample_name_from_vcf(vcf)) for user, vcf in _sample_files()]
    return [SampleRef(f"{user}/{sample}", user, sample) for user, sample in named]


def count_samples() -> int:
    """How many samples `list_samples` lists, from the file system alone. The listing also reads every sample's
    details from Dagster, whose database took 11 to 16 s an answer on a loaded shared disk."""
    return len(_sample_files())


def _species_candidates(requested: str, default_user: str, files: dict[str, Path]) -> tuple[list[str], str]:
    """Where the species of what `start_annotation` was asked for is stated: the partitions to read, first
    first, and the configured species to fall back on. In the worker's own order (`worker.resolve_sample`): a
    listed sample id, a VCF path, a public genome's alias, a unique bare sample name."""
    key = requested.strip()
    if key in files:
        return [key], configured_species(files[key].name)
    candidate = Path(key).expanduser()
    if candidate.is_file():
        return vcf_partitions(candidate, default_user), configured_species(candidate.name)
    default = list_default_sample_alias_map().get(key.lower())
    if default is not None:
        placed = [f"{default_user}/{sample_name_from_vcf(Path(default.filename))}"] if default.filename else []
        return placed, (default.species or "").strip()
    named = [sample_id for sample_id in files if sample_id.split("/", 1)[1] == key]
    if len(named) == 1:
        return named, configured_species(files[named[0]].name)
    return [], ""


def requested_species_many(requested: list[str], default_user: str = "local") -> dict[str, Optional[str]]:
    """The species text of each thing `start_annotation` was asked to annotate, without placing or downloading
    anything: saved for the sample (a listed id, a bare name, or **a VCF path**, which names the sample it is
    or becomes: `samples.vcf_partitions`), else a public genome's configured one, else None (never stated).
    One Dagster read for the whole request, of the samples asked for only."""
    files = {f"{user}/{sample_name_from_vcf(vcf)}": vcf for user, vcf in _sample_files()}
    asked = {r: _species_candidates(r, default_user, files) for r in requested}
    saved = species_by_partition(p for partitions, _ in asked.values() for p in partitions)
    return {r: first_stated_species(partitions, saved, fallback) for r, (partitions, fallback) in asked.items()}


def requested_species(requested: str, default_user: str = "local") -> Optional[str]:
    """`requested_species_many` for one sample."""
    return requested_species_many([requested], default_user)[requested]


class ModuleSummary(BaseModel):
    name: str
    title: Optional[str] = None
    icon: Optional[str] = Field(None, description="Its icon, by Fomantic UI's name (`module_icons.chosen_icon`)")
    color: Optional[str] = None
    lead_table: str
    source: str = Field(description="The configured source this module was discovered from")
    local_dir: Optional[str] = Field(None, description="Set when the module's bytes are on this machine")
    trial_install: bool = Field(False, description="Installed through this MCP server's install_module")
    version: Optional[str] = None
    digest: Optional[str] = None
    weighting: Optional[str] = None
    species: str = Field("homo_sapiens", description="The species the module is for: a vocabulary id (GET /api/species), the stated text when it names no known species, or empty when unknown (the module then runs on no sample)")
    assembly: str = Field("GRCh38", description="The reference assembly the module's positions are on. A module runs only on a sample of its species analysed on this assembly (a human sample is analysed on GRCh38)")
    species_source: RequirementSource = Field("default", description="Where the species was stated. From the module's manifest, in the format's words: stated, pre_0_14_default (human, compiled before format 0.14), genome_build (read off its build) or unknown. Else manifest (raw keys), config (modules.yaml) or default (human on GRCh38)")


class _Ledger(BaseModel):
    """Modules installed through :func:`install_module`, by name → where they were copied from."""

    installs: dict[str, dict[str, str]] = Field(default_factory=dict)


def lite_mcp_dir() -> Path:
    """This server's own state, beside the working ``modules.yaml`` in the interim directory."""
    return get_config_path().parent / "lite_mcp"


def _ledger_path() -> Path:
    return lite_mcp_dir() / "installs.json"


def _read_ledger() -> _Ledger:
    path = _ledger_path()
    if not path.exists():
        return _Ledger()
    return _Ledger.model_validate_json(path.read_text(encoding="utf-8"))


def _write_ledger(ledger: _Ledger) -> None:
    path = _ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(ledger.model_dump_json(indent=2), encoding="utf-8")


def module_infos() -> dict[str, ModuleInfo]:
    """The live discovery map (refreshed in place by installs)."""
    return hf_modules.MODULE_INFOS


def summarize_module(info: ModuleInfo, trial: bool) -> ModuleSummary:
    version, digest, weighting = read_module_provenance(info)
    local = local_module_dir(info)
    meta = module_config.MODULES_CONFIG.module_metadata.get(info.name)
    own = manifest_display(local)
    icon, colour = chosen_icon(info.name, own.get("icon"), own.get("color"))
    return ModuleSummary(
        name=info.name,
        # A store module is found by its install key, so without its own title a list shows `just_dna_seq__cardio`.
        title=own.get("title") or (meta.title if meta is not None else None) or None,
        icon=icon,
        color=colour,
        lead_table=info.lead_table,
        source=info.source_url or info.repo_id,
        local_dir=str(local) if local else None,
        trial_install=trial,
        version=version,
        digest=digest,
        weighting=weighting,
        species=info.species,
        assembly=info.assembly,
        species_source=info.species_source,
    )


def module_without_folders(module: ModuleSummary) -> ModuleSummary:
    """A module for the public demo's visitors: that it is on this server, never in which folder."""
    here = hf_modules.is_local_module_url(module.source)
    return module.model_copy(update={"local_dir": None, "source": "this server" if here else module.source})


def list_modules(species: Optional[str] = None) -> list[ModuleSummary]:
    """The discovered modules; with *species* (an id or a name the vocabulary knows) only those for it.
    `species.UnknownSpecies` when the filter names no known species."""
    wanted = species_filter(species) if species else None
    ledger = _read_ledger()
    return [summarize_module(info, name in ledger.installs) for name, info in sorted(module_infos().items())
            if wanted is None or info.species == wanted]


class InstallResult(BaseModel):
    name: str
    installed_dir: str
    replaced_previous: bool
    lead_table: str
    discovered: bool = Field(description="Discovery found the module after the install; False means it is invisible")
    version: Optional[str] = None
    digest: Optional[str] = None
    lead_rows: Optional[int] = None
    rows_without_coordinates: Optional[int] = Field(
        None, description="Site rows with null chrom (lead rows, or haplotypes rows for a phenotype module) — these can only join on rsid"
    )
    warnings: list[str] = Field(default_factory=list)


class InstallError(ValueError):
    """The install was refused; the message says why and what to do instead."""


def install_module(compiled_dir: Path, name: Optional[str] = None, replace: bool = True) -> InstallResult:
    """Copy a compiled module into the registered-modules dir and make discovery see it.

    Refuses a name that another source already supplies (discovery would keep theirs and silently
    ignore this one), and refuses to overwrite anything it did not install itself — a registry
    install under the same name is someone else's bytes.
    """
    source = Path(compiled_dir).expanduser().resolve()
    if not source.is_dir():
        raise InstallError(f"{source} is not a directory")
    lead = find_lead_table(source)
    if lead is None:
        raise InstallError(
            f"{source} holds no lead parquet (weights.parquet, pharm_variants.parquet, …). "
            "Pass the compile OUTPUT directory, not the spec directory."
        )
    module_name = (name or source.name).strip()
    if not module_name or "/" in module_name or module_name.startswith("."):
        raise InstallError(f"{module_name!r} is not a usable module directory name")

    ledger = _read_ledger()
    target = CUSTOM_MODULES_DIR / module_name
    existing = module_infos().get(module_name)
    if existing is not None and local_module_dir(existing) != target:
        raise InstallError(
            f"{module_name!r} is already supplied by {existing.source_url or existing.repo_id}; discovery "
            "takes the earliest source, so this install would be shadowed. Choose another name."
        )
    replaced = False
    if target.exists():
        if module_name not in ledger.installs:
            raise InstallError(
                f"{target} exists and was not installed through this server (a registry install?). "
                "Refusing to overwrite it; choose another name."
            )
        if not replace:
            raise InstallError(f"{module_name!r} is already installed; pass replace=true to overwrite it")
        shutil.rmtree(target)
        replaced = True

    CUSTOM_MODULES_DIR.mkdir(parents=True, exist_ok=True)
    # Copy, never symlink: unregister does a recursive delete, which through a link deletes the original.
    shutil.copytree(source, target, symlinks=False)
    ledger.installs[module_name] = {
        "source": str(source),
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_ledger(ledger)
    register_downloaded_module(target)

    info = module_infos().get(module_name)
    warnings: list[str] = []
    result = InstallResult(
        name=module_name,
        installed_dir=str(target),
        replaced_previous=replaced,
        lead_table=lead,
        discovered=info is not None,
    )
    if info is None:
        warnings.append(
            "Discovery did not pick the module up. A manifest.json whose artifact.files omits the lead "
            "parquet makes a module invisible; recompile rather than hand-assemble the directory."
        )
        return result.model_copy(update={"warnings": warnings})

    version, digest, _ = read_module_provenance(info)
    lead_rows = scan_module_table(module_name, ModuleTable.LEAD, module_info=info).select(pl.len()).collect().item()
    # A phenotype module's lead (diplotypes) names allele pairs and never carries coordinates; the
    # sites the caller matches against the VCF are the haplotypes rows, so that is the table to check.
    is_phenotype = module_kind(info) == "phenotype"
    site_table = ModuleTable.HAPLOTYPES if is_phenotype else ModuleTable.LEAD
    site_label = "haplotype rows" if is_phenotype else "lead rows"
    site_lf = scan_module_table(module_name, site_table, module_info=info)
    schema = site_lf.collect_schema().names()
    counts = site_lf.select(
        pl.len().alias("rows"),
        (pl.col("chrom").is_null().sum() if "chrom" in schema else pl.len()).alias("no_coords"),
    ).collect().row(0, named=True)
    if counts["no_coords"]:
        warnings.append(
            f"{counts['no_coords']} of {counts['rows']} {site_label} have no coordinates; they can only match a "
            "VCF that carries rsIDs in its ID column. Resolve the module (enrich) before relying on a run."
        )
    return result.model_copy(
        update={
            "lead_table": info.lead_table,
            "version": version,
            "digest": digest,
            "lead_rows": lead_rows,
            "rows_without_coordinates": counts["no_coords"],
            "warnings": warnings,
        }
    )


def record_own_build(name: str, source: Path) -> None:
    """Enter a module built here from an uploaded spec in the ledger, so :func:`uninstall_module` may remove it."""
    ledger = _read_ledger()
    ledger.installs[name] = {"source": str(source), "installed_at": datetime.now(timezone.utc).isoformat()}
    _write_ledger(ledger)


def uninstall_module(name: str) -> bool:
    """Remove a module installed through :func:`install_module` or built from an upload. Refuses anything else."""
    ledger = _read_ledger()
    if name not in ledger.installs:
        raise InstallError(f"{name!r} was not installed through this server; refusing to delete it")
    removed = unregister_custom_module(name)
    ledger.installs.pop(name)
    _write_ledger(ledger)
    return removed


def refresh() -> list[str]:
    return refresh_module_registry()


def module_names() -> list[str]:
    return sorted(module_infos())


def resolve_module_names(requested: list[str]) -> tuple[list[str], list[str]]:
    """``(resolved, unknown)``, case-insensitive, order kept, duplicates dropped."""
    by_lower = {n.lower(): n for n in module_infos()}
    resolved: list[str] = []
    unknown: list[str] = []
    for raw in requested:
        hit = by_lower.get(raw.strip().lower())
        if hit is None:
            unknown.append(raw)
        elif hit not in resolved:
            resolved.append(hit)
    return resolved, unknown


def write_json(path: Path, payload: object) -> None:
    """Write *payload* to *path* atomically. The temporary file is named per call: one shared name let two
    processes (the MCP server and the API) write into the same temp file and leave unparseable JSON (2026-12-22)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
