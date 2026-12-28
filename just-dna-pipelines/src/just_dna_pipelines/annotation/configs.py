"""
Dagster configuration classes for annotation pipelines.
"""

import os
import shutil
import tempfile
from pathlib import Path
from typing import Optional

import psutil

from dagster import Config

from just_dna_pipelines.models import SampleInfo
from just_dna_pipelines.module_config import DEFAULT_REPOS
from just_dna_pipelines.annotation.hf_modules import DISCOVERED_MODULES, MODULE_INFOS, validate_modules


def cgroup_memory_limit_bytes(cgroup_root: Path = Path("/sys/fs/cgroup"), proc_cgroup: Path = Path("/proc/self/cgroup")) -> Optional[int]:
    """The tightest cgroup v2 `memory.max` over this process's cgroup and its parents, or None if unlimited.

    A Slurm job, a container or a systemd unit caps memory there while `psutil.virtual_memory()`
    still reports the whole machine: sized from the machine, DuckDB took 128 GB inside a 64 GB job
    and the kernel killed it (2026-11-29).
    """
    if not proc_cgroup.is_file():
        return None
    relative = next(
        (line.split("::", 1)[1].strip() for line in proc_cgroup.read_text().splitlines() if line.startswith("0::")),
        None,
    )
    if relative is None:
        return None
    limits: list[int] = []
    current = cgroup_root / relative.lstrip("/")
    while True:
        limit_file = current / "memory.max"
        if limit_file.is_file():
            value = limit_file.read_text().strip()
            if value.isdigit():
                limits.append(int(value))
        if current == cgroup_root or cgroup_root not in current.parents:
            break
        current = current.parent
    return min(limits) if limits else None


def usable_memory_bytes() -> int:
    """The machine's memory, or the cgroup's limit where that is lower."""
    total = psutil.virtual_memory().total
    limit = cgroup_memory_limit_bytes()
    return min(total, limit) if limit is not None else total


def usable_cpu_count() -> int:
    """CPUs this process may run on (`sched_getaffinity`: a 4-core job on a 64-core node is 4)."""
    return len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (psutil.cpu_count(logical=True) or 4)


#: The environment variables through which a person or a scheduler names the temp folder.
TEMP_DIR_VARIABLES: tuple[str, ...] = ("TMPDIR", "TEMP", "TMP")


def duckdb_temp_dir(configured: Optional[str] = None, beside: Optional[Path] = None) -> str:
    """The folder DuckDB spills to: the configured one, else a new one per connection.

    One fixed `/tmp/duckdb_temp` was shared by every run: two annotations on one node removed each
    other's spill files mid-join ("Corrupt temporary file", "Cannot open file ...tmp"; Slurm 6677030
    and 6677031, 2026-11-29). A folder per connection keeps them apart.

    The new folder goes under the temp folder the environment names (`TMPDIR`, as a Slurm job's
    node-local scratch does), else under `beside`, the run's output folder, as a hidden
    `.duckdb_spill_*`. Many Linux desktops mount `/tmp` in RAM, so spilling there spent the memory
    the cap was meant to save (an Ensembl join spilled 49 to 87 GB under an 8 GB cap, 2026-12-16).
    With neither, the system temp folder. The caller removes a folder made here once its
    connection is closed (`remove_duckdb_temp_dir`).
    """
    if configured:
        return configured
    environment_names_one = any(os.environ.get(name) for name in TEMP_DIR_VARIABLES)
    if beside is None or environment_names_one:
        return tempfile.mkdtemp(prefix="duckdb_spill_")
    beside.mkdir(parents=True, exist_ok=True)
    return tempfile.mkdtemp(prefix=".duckdb_spill_", dir=beside)


def remove_duckdb_temp_dir(temp_dir: str, configured: Optional[str] = None) -> None:
    """Remove a spill folder `duckdb_temp_dir` made, never a configured one (it may be shared)."""
    if temp_dir != configured:
        shutil.rmtree(temp_dir, ignore_errors=True)


def get_default_duckdb_memory_limit() -> str:
    """
    Calculate a sensible DuckDB memory limit based on the memory this process may use.
    
    Strategy:
    - Half of usable RAM (the machine's, or the cgroup's limit where lower). DuckDB's limit covers
      its buffers only: the process, the web UI and Dagster live beside it. Measured 2026-12-19, the
      Ensembl join of a whole genome in an 8 GB container: at 6 GB (the old 75 %) the process peaked
      at 6.8 GB of its own memory, leaving about 1 GB for everything else; at 4 GB, 4.9 GB in 127 s
      against 112 s; at 3 GB (half of what an 8 GB machine reports), 3.75 GB in 123 s. Same rows each time.
    - Maximum: 128GB (reasonable upper bound)
    - No 8GB floor any more: a floor above a job's cap is what got the job killed
    
    Returns:
        Memory limit string like "32GB"
    """
    usable_gb = usable_memory_bytes() / (1024**3)
    duckdb_gb = max(1, min(int(usable_gb * 0.5), 128))
    
    return f"{duckdb_gb}GB"


def get_default_duckdb_threads() -> int:
    """
    Calculate default thread count based on CPU cores.
    
    Strategy:
    - Use 75% of available cores (leave some for OS)
    - Minimum: 2
    - Maximum: 16 (diminishing returns beyond this)
    """
    cpu_count = usable_cpu_count()
    threads = max(2, min(int(cpu_count * 0.75), 16))
    return threads


#: The split Ensembl release's column groups pulled and joined by default (enricher RM437): the
#: manifest's default groups whose licence is Ensembl's own ("no restrictions"). Left out: `cadd`
#: (non-commercial only, so the enricher skips it under an unstated use), and the opt-in
#: `frequency_populations` and `transcripts`.
ENSEMBL_DEFAULT_GROUPS: tuple[str, ...] = ("consequence", "clinical", "predictors", "frequency")


class EnsemblAnnotationsConfig(Config):
    """Configuration for the Ensembl annotations asset.

    The snapshot is just-dna-enricher's ``ensembl`` lane (``download.ensure_snapshot``), so its
    repository is the enricher's (``locations.SNAPSHOT_REPO_IDS["ensembl"]``), not ours to pick.
    ``cache_dir`` overrides the lane directory for a one-off run. ``groups`` names the column groups
    pulled beside the core; the enricher gates each by its licence under ``declared_use``.
    """
    cache_dir: Optional[str] = None
    groups: list[str] = list(ENSEMBL_DEFAULT_GROUPS)
    declared_use: str = "unstated"


class DuckDBConfig(Config):
    """
    Configuration for DuckDB memory and performance settings.
    
    By default, memory_limit and threads are auto-detected based on system resources.
    You can override them for specific use cases (e.g., constrained environments).
    """
    memory_limit: Optional[str] = None  # Auto-detect if None (`get_default_duckdb_memory_limit`)
    threads: Optional[int] = None  # Auto-detect if None (75% of CPUs, min 2)
    temp_directory: Optional[str] = None  # Where to spill to disk; None: a fresh folder per connection, beside the output (`duckdb_temp_dir`)
    preserve_insertion_order: bool = False  # Allow reordering for efficiency
    enable_object_cache: bool = True  # Cache parsed Parquet metadata
    
    def get_memory_limit(self) -> str:
        """Get memory limit, using auto-detection if not explicitly set."""
        return self.memory_limit or get_default_duckdb_memory_limit()
    
    def get_threads(self) -> int:
        """Get thread count, using auto-detection if not explicitly set."""
        return self.threads or get_default_duckdb_threads()


class AnnotationConfig(Config, SampleInfo):
    """Configuration for VCF annotation.
    
    Inherits sample metadata from SampleInfo:
    - sample_name: Technical identifier for the sample
    - sample_description: Human-readable description
    - sequencing_type: Type of sequencing (full genome, exome, etc.)
    - species: Species name (default: Homo sapiens)
    - reference_genome: Reference genome build (default: GRCh38)
    """
    vcf_path: str
    user_name: Optional[str] = None  # Optional user identifier
    join_columns: Optional[list[str]] = None
    output_path: Optional[str] = None
    compression: str = "zstd"
    duckdb_config: Optional[DuckDBConfig] = None  # Optional DuckDB tuning
    ensembl_groups: list[str] = list(ENSEMBL_DEFAULT_GROUPS)  # column groups joined where pulled


class HfModuleAnnotationConfig(Config, SampleInfo):
    """
    Configuration for annotating VCF with annotation modules.
    
    Modules are discovered dynamically from configured sources (modules.yaml).
    Sources can be HuggingFace repos, GitHub repos, HTTP URLs, or any
    fsspec-compatible URL. By default, uses sources from modules.yaml.
    
    Pass None for modules to use all discovered modules, or a list of
    specific module names to use a subset.
    
    VCF must have FORMAT fields (GT) to compute genotype for joining with
    the weights table. The genotype is computed as List[String] sorted alphabetically.
    
    VCF Source Options (use ONE of these):
    - vcf_path: Local path to VCF file
    - zenodo_url: Zenodo record URL (e.g., https://zenodo.org/records/18370498)
    
    User Metadata:
    - subject_id: Optional subject/patient identifier
    - study_name: Optional study or project name  
    - description: Optional human-readable description
    - custom_metadata: Arbitrary key-value pairs provided by the user
    """
    vcf_path: Optional[str] = None
    zenodo_url: Optional[str] = None  # Zenodo record or file URL
    user_name: Optional[str] = None
    
    # Repositories to scan for modules (from modules.yaml)
    repos: list[str] = DEFAULT_REPOS
    
    # Module selection - list of module names (all discovered modules by default)
    modules: Optional[list[str]] = None  # None means all discovered modules from the repos
    
    # Output settings
    output_dir: Optional[str] = None  # If None, uses data/output/users/{user_name}/modules/
    compression: str = "zstd"

    # Reference-genotype restoration has **no on/off switch**, by design: whether a module's
    # authored hom-ref row can be inferred is a fact about the callset in front of us, and
    # `restoration.RestorationContext.enabled` measures it (variant-only *and* whole-genome). A
    # boolean here could only be a guess at what those two already establish, and a wrong guess
    # either fabricates rows on an exome or withholds real results on a genome.
    #
    # This is the one genuine parameter: how far the nearest called variant may be for the callset
    # to count as having reached a site's neighbourhood. 10 kb sits just above the 99th percentile
    # of consecutive-call spacing measured across every WGS sample in this repo (~6 kb), so it means
    # "as densely called as this genome usually is". Coarse by design and not a callability proof —
    # the rigorous test is the format's requires_callable/callable_from against a gVCF's MIN_DP, and
    # those columns are unpopulated corpus-wide.
    restoration_max_flank_bp: int = 10_000
    
    # VCF parsing options
    
    # User-provided metadata (optional, flexible)
    subject_id: Optional[str] = None  # Subject/patient identifier
    sex: Optional[str] = None  # Biological sex (Male/Female/N/A/Other)
    tissue: Optional[str] = None  # Sample tissue source
    study_name: Optional[str] = None  # Study or project name
    description: Optional[str] = None  # Human-readable description/notes
    custom_metadata: Optional[dict[str, str]] = None  # Arbitrary user-defined key-value pairs
    
    def get_modules(self) -> list[str]:
        """
        Get list of modules to annotate with.

        Uses the globally discovered modules (all sources from modules.yaml,
        including local file sources) and returns the selected subset
        (or all if none specified).
        """
        if self.modules is None:
            return DISCOVERED_MODULES.copy()
        return validate_modules(self.modules)
    
    def resolve_vcf_path(self, logger=None) -> str:
        """
        Resolve the VCF path from the configured source.
        
        Supports:
        - vcf_path: Local file path (returned as-is)
        - zenodo_url: Downloads from Zenodo and returns cached path
        
        Returns:
            String path to the VCF file
            
        Raises:
            ValueError: If no source is configured or both are provided
        """
        from just_dna_pipelines.annotation.resources import download_vcf_from_zenodo
        
        if self.vcf_path and self.zenodo_url:
            raise ValueError("Provide only one of vcf_path or zenodo_url, not both")
        
        if self.zenodo_url:
            vcf_path = download_vcf_from_zenodo(self.zenodo_url, logger=logger)
            return str(vcf_path)
        
        if self.vcf_path:
            return self.vcf_path
        
        raise ValueError("Must provide either vcf_path or zenodo_url")


class NormalizeVcfConfig(Config, SampleInfo):
    """Configuration for VCF normalization asset.

    Reads a VCF with just-vcf, applies quality filters from modules.yaml, and sinks the
    frame `normalization.normalize_vcf` describes to parquet.
    """
    vcf_path: str
    user_name: Optional[str] = None
    compression: str = "zstd"
    sex: Optional[str] = None  # Biological sex for chrY warning (informational only, never filters)
    # Species, assembly and the sample column of a several-sample VCF are NOT read from this config (the
    # inherited `species` / `reference_genome` are ignored here): the asset reads the sample's saved details
    # (`assets.saved_sample_statement`), the one source its staleness test can read too.


class ComparisonConfig(Config):
    """What one comparison report is written from (``compare_report.write_comparison``)."""

    sample_dirs: list[str]  # each sample's output folder, holding modules/
    labels: list[str]  # what each sample is called on the page, in the same order
    out_dir: str  # the folder the page and its manifest go to
    user_name: str = ""


class PrsScoresConfig(Config):
    """What one sample is scored for (``module_prs.score_ids_cached``). The sample is the run's partition."""

    pgs_ids: list[str]  # PGS Catalog ids
    sample_dir: Optional[str] = None  # the sample's output folder (default: the partition's)
    against: Optional[str] = None  # the reference group to compare with (default: the sample's own, inferred)
    as_read: bool = False  # count only the positions the file lists (module_prs.ScoreBasis)


class AncestryConfig(Config):
    """Which ancestry models are run for one sample (``ancestry.run_models``). The sample is the run's partition."""

    model_ids: list[str] = []  # none: every registered model
    intervals: bool = False  # a mixture's bootstrap intervals, minutes a genome
    force: bool = False  # compute again what is stored for this file
    sample_dir: Optional[str] = None  # the sample's output folder (default: the partition's)
    species: Optional[str] = None  # default: what the sample's saved details state
    declared_build: Optional[str] = None  # default: what the sample's saved details state


class KinshipConfig(Config):
    """Whose relatedness one run estimates, every two of them (``kinship.cohort_kinship``)."""

    sample_ids: list[str]  # user/sample, in order
    sample_dirs: list[str]  # each one's output folder, in the same order
    species: list[str] = []  # each one's species text, "" where none is stated; empty: none is
    force: bool = False  # estimate again the pairs already stored for these files
    names: list[str] = []  # what each is called in the log and the answer; empty: its sample id
    regions: Optional[str] = None  # a capture kit's targets (BED); its pairs are kept in the run's log only


class ModuleBuildConfig(Config):
    """Which module spec one run compiles and registers (``module_registry.register_custom_module``)."""

    spec_dir: str  # the folder holding module_spec.yaml and its tables


class ReportConfig(Config):
    """
    Configuration for generating HTML reports from annotated parquet files.    The report asset depends on module annotation outputs and produces
    a self-contained HTML report.
    """
    user_name: Optional[str] = None  # Override partition-derived user name
    sample_name: Optional[str] = None  # Override partition-derived sample name
    modules: Optional[list[str]] = None  # Specific modules to include (None = all available)
    output_path: Optional[str] = None  # Custom output path (default: data/output/users/{partition}/reports/)
    pgs_ids: list[str] = []  # PGS Catalog scores to compute for this report (RM16), beside the web UI's


class VcfExportConfig(Config):
    """Configuration for exporting annotated parquets to VCF format.

    The VCF export asset depends on ``user_hf_module_annotations`` and
    ``user_vcf_normalized``.  It produces per-module VCF files, optionally
    an Ensembl-annotated VCF, and a combined VCF with all annotations
    packed into INFO fields.
    """
    user_name: Optional[str] = None
    sample_name: Optional[str] = None
    modules: Optional[list[str]] = None  # Specific modules to export (None = all available)
    compression: str = "gz"  # gz, bgz, or none
    combined: bool = True  # also write all_annotations, every call of the genome with every module's columns