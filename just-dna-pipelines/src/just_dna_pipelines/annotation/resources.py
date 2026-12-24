"""
Path helpers and resource utilities for annotation pipelines.

These are not Dagster resources, but shared utility functions for
determining cache, input, and output directories.
"""

import logging
import os
import re
import shutil
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

import requests
from just_dna_enricher.locations import default_ensembl_cache_dir
from platformdirs import user_cache_dir

from just_dna_pipelines.input_formats import is_candidate_name, is_vcf_name, sample_stem
from just_dna_pipelines.module_config import DefaultSample, get_immutable_config
from just_dna_pipelines.runtime import load_env

LOGGER = logging.getLogger(__name__)
logger = LOGGER

# Every path helper below reads a JUST_DNA_PIPELINES_* variable, so .env has to be loaded
# before the first of them runs — not just by whichever entry point happens to call
# load_env() early. The webui does; pytest and any direct library use do not, and the
# failure is silent and expensive: get_default_ensembl_cache_dir() falls back to the
# platform user-cache dir, creates it, and re-downloads gigabytes of Ensembl parquet to a
# different disk than the configured one. load_env() does not override variables already
# set in the environment, so an explicit export still wins.
load_env()

PERMISSIVE_LICENSES = {
    "cc-zero", "cc0-1.0", "cc-by-4.0", "cc-by-sa-4.0",
    "cc-by-3.0", "cc-by-sa-3.0", "cc-by-nc-4.0", "cc-by-nc-sa-4.0",
    "mit", "apache-2.0", "bsd-3-clause",
}


@lru_cache(maxsize=1)
def get_workspace_root() -> Path:
    """Return the absolute path to the uv workspace root.

    Resolution order:
    1. ``JUST_DNA_PIPELINES_ROOT`` environment variable (explicit override)
    2. Walk up from CWD until we find a ``pyproject.toml`` with ``[tool.uv.workspace]``.
    3. Walk up from this file (works in editable installs / dev mode).
    4. Fallback: CWD itself (prod: the app is always started from the project root).

    The result is cached so the filesystem walk only happens once.
    """
    env_root = os.getenv("JUST_DNA_PIPELINES_ROOT")
    if env_root:
        return Path(env_root).resolve()

    def _find_workspace_root(start: Path) -> Path | None:
        for parent in [start] + list(start.parents):
            candidate = parent / "pyproject.toml"
            if candidate.exists():
                text = candidate.read_text(encoding="utf-8")
                if "[tool.uv.workspace]" in text:
                    return parent
        return None

    # Try CWD first (reliable when app is launched from project root, even with
    # non-editable installs where __file__ points into site-packages)
    cwd_root = _find_workspace_root(Path.cwd().resolve())
    if cwd_root:
        return cwd_root

    # Try walking up from this source file (works in editable/dev installs)
    file_root = _find_workspace_root(Path(__file__).resolve().parent)
    if file_root:
        return file_root

    # Last resort: assume CWD is the project root
    return Path.cwd().resolve()


def get_default_ensembl_cache_dir() -> Path:
    """The Ensembl snapshot directory: just-dna-enricher's ``ensembl`` lane, created if absent.

    Since format 0.8 the enricher owns this directory (``just-dna-seq/ensembl_variations_split``,
    its ``manifest.json`` and pull record), so the path is the enricher's answer rather than our
    own rebuild of it: ``$JUST_DNA_ENSEMBL_CACHE``, else ``$JUST_DNA_PIPELINES_CACHE_DIR/
    ensembl_variations``, else the platformdirs default. ``.env`` was loaded at import above, so the
    enricher's own dotenv walk stays off.
    """
    cache_dir = default_ensembl_cache_dir(load_dotenv_file=False)
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


def get_ensembl_parquet_dir(ensembl_cache: Optional[Path] = None) -> Path:
    """Return the directory containing Ensembl chromosome parquet files.

    The canonical location is ``{ensembl_cache}/data/``.  If *ensembl_cache*
    is ``None``, :func:`get_default_ensembl_cache_dir` is used.

    Raises:
        FileNotFoundError: If no parquet files can be found.
    """
    cache = ensembl_cache or get_default_ensembl_cache_dir()
    data_dir = cache / "data"
    if data_dir.exists() and any(data_dir.glob("*.parquet")):
        return data_dir
    raise FileNotFoundError(
        f"No Ensembl Parquet files found at {data_dir}. "
        "Please materialize the ensembl_annotations asset first via Dagster UI, "
        "or run: uv run dg asset materialize --select ensembl_annotations"
    )


def ensure_ensembl_cache_exists(logger=None) -> Path:
    """Validate that the Ensembl parquet cache is populated.

    Returns the *root* cache directory (the parent of ``data/``).

    Raises:
        FileNotFoundError: If the cache is empty or missing.
    """
    cache_dir = get_default_ensembl_cache_dir()
    data_dir = get_ensembl_parquet_dir(cache_dir)
    parquet_files = list(data_dir.glob("*.parquet"))
    if logger:
        logger.info(f"Using Ensembl cache at {data_dir} with {len(parquet_files)} Parquet files")
    return cache_dir


def get_cache_dir() -> Path:
    """Get the root cache directory for all annotations."""
    env_cache = os.getenv("JUST_DNA_PIPELINES_CACHE_DIR")
    if env_cache:
        return Path(env_cache)
    return Path(user_cache_dir(appname="just-dna-pipelines"))


def get_user_output_dir() -> Path:
    """Get the root output directory for user-specific assets.

    Always returns an absolute path so the result is CWD-independent.
    """
    env_output = os.getenv("JUST_DNA_PIPELINES_OUTPUT_DIR")
    if env_output:
        return Path(env_output).resolve()
    return get_workspace_root() / "data" / "output" / "users"


def get_user_input_dir() -> Path:
    """Get the root input directory for user-uploaded VCF files.

    Always returns an absolute path so the result is CWD-independent.
    
    Expected structure:
    data/input/users/{user_name}/*.vcf
    """
    env_input = os.getenv("JUST_DNA_PIPELINES_INPUT_DIR")
    if env_input:
        return Path(env_input).resolve()
    return get_workspace_root() / "data" / "input" / "users"


def get_registered_modules_dir() -> Path:
    """Get the directory for compiled/registered custom modules.

    Resolution: ``JUST_DNA_PIPELINES_OUTPUT_DIR``/registered_modules
    or ``{workspace}/data/interim/registered_modules``.
    """
    env_output = os.getenv("JUST_DNA_PIPELINES_OUTPUT_DIR")
    if env_output:
        return Path(env_output).resolve() / "registered_modules"
    return get_workspace_root() / "data" / "interim" / "registered_modules"


def get_generated_modules_dir() -> Path:
    """Get the directory for agent-generated module specs (versioned).

    Resolution: ``JUST_DNA_PIPELINES_OUTPUT_DIR``/generated_modules
    or ``{workspace}/data/output/generated_modules``.
    """
    env_output = os.getenv("JUST_DNA_PIPELINES_OUTPUT_DIR")
    if env_output:
        return Path(env_output).resolve() / "generated_modules"
    return get_workspace_root() / "data" / "output" / "generated_modules"


def download_vcf_from_zenodo(
    zenodo_url: str,
    filename: Optional[str] = None,
    logger: Optional[Any] = None,
    per_record: bool = False,
) -> Path:
    """Download a VCF file from Zenodo.

    Supports:
    - Record URLs: ``https://zenodo.org/records/18370498`` (finds first VCF)
    - Direct file URLs: ``https://zenodo.org/api/records/.../files/.../content``

    Downloaded files are cached in ``~/.cache/just-dna-pipelines/zenodo/``
    and are not re-downloaded on subsequent calls. With *per_record* the cache is
    ``zenodo/records/<record id>/``: a record a person names may share a file name
    (``genome.vcf.gz``) with another, and the flat cache would hand back the other's file.
    """
    _log = logger or LOGGER

    cache_dir = get_cache_dir() / "zenodo"
    if per_record:
        cache_dir = cache_dir / "records" / zenodo_record_id(zenodo_url)
    cache_dir.mkdir(parents=True, exist_ok=True)

    if filename:
        cached_vcf_path = cache_dir / filename
        if cached_vcf_path.exists():
            _log.info(f"Using cached VCF from Zenodo: {cached_vcf_path}")
            return cached_vcf_path

    if "/records/" in zenodo_url and "/files/" not in zenodo_url:
        record_id = zenodo_url.split("/records/")[-1].split("?")[0].split("/")[0]

        if filename:
            download_url = (
                f"https://zenodo.org/api/records/{record_id}/files/"
                f"{quote(filename, safe='')}/content"
            )
            resolved_filename = filename
        else:
            api_url = f"https://zenodo.org/api/records/{record_id}"

            _log.info(f"Fetching Zenodo record metadata: {api_url}")

            response = requests.get(api_url, timeout=15)
            response.raise_for_status()
            data = response.json()

            vcf_file = pick_record_file(data["files"])
            if not vcf_file:
                raise ValueError(f"No VCF or chip export found in Zenodo record {record_id}")

            download_url = vcf_file["links"]["self"]
            resolved_filename = vcf_file["key"]
    else:
        download_url = zenodo_url
        if filename:
            resolved_filename = filename
        else:
            resolved_filename = zenodo_url.split("/")[-1].split("?")[0]
            if not is_candidate_name(resolved_filename):
                resolved_filename = "genome.vcf"

    vcf_path = cache_dir / resolved_filename

    if vcf_path.exists():
        _log.info(f"Using cached VCF from Zenodo: {vcf_path}")
        return vcf_path

    _log.info(f"Downloading VCF from Zenodo: {download_url}")

    response = requests.get(download_url, stream=True, timeout=30)
    response.raise_for_status()

    # Download beside the target and rename at the end: the cache check above trusts any file
    # at `vcf_path`, so an interrupted download written in place was a truncated genome forever.
    partial_path = vcf_path.with_name(f"{vcf_path.name}.part")
    with open(partial_path, "wb") as f:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            f.write(chunk)
    partial_path.replace(vcf_path)

    size_mb = vcf_path.stat().st_size / (1024 * 1024)
    _log.info(f"Downloaded VCF: {vcf_path} ({size_mb:.1f} MB)")

    return vcf_path


def pick_record_file(files: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The file of a Zenodo record to take as the sample: the first VCF by name, else the largest file named
    as a chip export is (a record of an export usually holds a small README.txt beside it; the export is the
    large one). None when the record has neither. A chip-named file's content is read once it is here."""
    vcf = next((f for f in files if is_vcf_name(f["key"])), None)
    if vcf is not None:
        return vcf
    chips = [f for f in files if is_candidate_name(Path(f["key"]).name)]
    return max(chips, key=lambda f: f.get("size", 0)) if chips else None


def _cached_default_sample_path(sample: Any, user_input_dir: Path, cache_dir: Path) -> Path | None:
    """Find a cached default sample without calling Zenodo."""
    identifiers = [
        value.lower()
        for value in (getattr(sample, "filename", ""), sample.subject_id, sample.label)
        if value
    ]
    search_dirs = [user_input_dir, cache_dir / "zenodo"]

    for directory in search_dirs:
        if not directory.exists():
            continue

        for path in sorted(p for p in directory.iterdir() if p.is_file() and is_candidate_name(p.name)):
            path_name = path.name.lower()
            if any(identifier in path_name for identifier in identifiers):
                return path

    return None


def ensure_vcf_in_user_input_dir(
    vcf_path: Path,
    user_name: str,
    log: Optional[Any] = None,
) -> Path:
    """Ensure the VCF file is in the expected user input directory.

    If the VCF is already in ``data/input/users/{user_name}/``, return as-is.
    If elsewhere, copy it to the expected location.

    Returns the path to the VCF in the user input directory.
    """
    _log = log or logger
    user_input_dir = get_user_input_dir() / user_name
    expected_vcf_path = user_input_dir / vcf_path.name

    if vcf_path.resolve() == expected_vcf_path.resolve():
        _log.info(f"VCF already in expected location: {vcf_path}")
        return vcf_path

    if expected_vcf_path.exists():
        if vcf_path.stat().st_size == expected_vcf_path.stat().st_size:
            _log.info(f"VCF already exists in user input directory: {expected_vcf_path}")
            return expected_vcf_path
        else:
            _log.warning(
                f"VCF with same name but different size exists. "
                f"Source: {vcf_path.stat().st_size} bytes, "
                f"Existing: {expected_vcf_path.stat().st_size} bytes. "
                f"Overwriting with source file."
            )

    user_input_dir.mkdir(parents=True, exist_ok=True)
    _log.info(f"Copying VCF to user input directory: {vcf_path} -> {expected_vcf_path}")
    # Same reason as the download: default-sample lookup accepts any `*.vcf[.gz]` here unchecked.
    partial_path = expected_vcf_path.with_name(f"{expected_vcf_path.name}.part")
    shutil.copy2(vcf_path, partial_path)
    partial_path.replace(expected_vcf_path)

    return expected_vcf_path


_ZENODO_RECORD_PATTERNS = (
    re.compile(r"^(\d+)$", re.ASCII),
    re.compile(r"^(?:https?://)?(?:www\.)?zenodo\.org/(?:records?|api/records)/(\d+)(?:[/?#].*)?$", re.ASCII),
    re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)?10\.5281/zenodo\.(\d+)$", re.IGNORECASE | re.ASCII),
)


def zenodo_record_id(text: str) -> str:
    """The record number a person's text names: a record address (``zenodo.org/records/N``, the older
    ``/record/N``), a Zenodo DOI (``10.5281/zenodo.N``, with or without ``https://doi.org/``) or the bare number.
    ``ValueError`` for anything else, so no other site is ever fetched."""
    value = text.strip()
    for pattern in _ZENODO_RECORD_PATTERNS:
        found = pattern.match(value)
        if found:
            return found.group(1)
    raise ValueError(
        f"{value!r} does not name a Zenodo record. Give its address (https://zenodo.org/records/18370498), "
        "its DOI (10.5281/zenodo.18370498) or its number."
    )


def zenodo_record_url(text: str) -> str:
    """The record's canonical address, ``https://zenodo.org/records/<id>``, for any form ``zenodo_record_id`` reads."""
    return f"https://zenodo.org/records/{zenodo_record_id(text)}"


def validate_zenodo_record(zenodo_url: str) -> dict[str, Any]:
    """Validate a Zenodo record for open-access VCF import.

    Checks that the record:
    - Has ``access_right == "open"``
    - Has a permissive license
    - Contains at least one file the app may read as a sample (`pick_record_file`): a ``.vcf`` or ``.vcf.gz``,
      else a file named as a chip export is (``.txt``, ``.txt.gz``, ``.zip``); what a chip-named file holds is
      read after the download (`input_formats.recognise`), never taken from its name

    Returns a metadata dict on success::

        {
            "record_id": str,
            "record_url": str,   # https://zenodo.org/records/<id>, whatever form was given
            "title": str,
            "creator": str,
            "license": str,
            "doi": str,
            "vcf_filename": str,
            "vcf_size_bytes": int,
        }

    Raises ``ValueError`` with a user-friendly message on failure.
    """
    record_id = zenodo_record_id(zenodo_url)
    api_url = f"https://zenodo.org/api/records/{record_id}"

    resp = requests.get(api_url, timeout=15)
    if resp.status_code in (404, 410):
        raise ValueError(f"Zenodo has no record {record_id} (or it was removed). Check the address or DOI.")
    resp.raise_for_status()
    data = resp.json()

    metadata = data.get("metadata", {})
    access_right = metadata.get("access_right", "")
    if access_right != "open":
        raise ValueError(
            f"Zenodo record {record_id} is not open-access (access_right={access_right!r}). "
            "Only open-access records with permissive licenses can be imported."
        )

    license_id = (metadata.get("license", {}).get("id") or "").lower()
    if license_id not in PERMISSIVE_LICENSES:
        raise ValueError(
            f"Zenodo record {record_id} has license {license_id!r} which is not "
            f"in the allowed list. Allowed licenses: {', '.join(sorted(PERMISSIVE_LICENSES))}"
        )

    vcf_file = pick_record_file(data.get("files", []))
    if vcf_file is None:
        raise ValueError(
            f"Zenodo record {record_id} does not contain a .vcf or .vcf.gz file, nor a file named as a "
            f"genotyping-chip export is (.txt, .txt.gz, .zip)."
        )

    creators = metadata.get("creators", [])
    creator_name = creators[0].get("name", "Unknown") if creators else "Unknown"

    return {
        "record_id": record_id,
        "record_url": f"https://zenodo.org/records/{record_id}",
        "title": metadata.get("title", ""),
        "creator": creator_name,
        "license": license_id,
        "doi": metadata.get("doi", ""),
        "vcf_filename": vcf_file["key"],
        "vcf_size_bytes": vcf_file.get("size", 0),
    }


def resolve_default_samples(
    user_name: str = "public",
    log: Optional[Any] = None,
) -> list[dict[str, Any]]:
    """Download and place all default samples from the immutable mode config.

    For each ``DefaultSample`` in ``modules.yaml`` ``immutable_mode.default_samples``:
    1. Download from Zenodo (cached in ``~/.cache/just-dna-pipelines/zenodo/``)
    2. Copy into ``data/input/users/{user_name}/``

    Returns a list of dicts with ``path`` (Path) and all sample metadata fields.
    Already-cached files are not re-downloaded.
    """
    _log = log or logger
    config = get_immutable_config()
    results: list[dict[str, Any]] = []

    for sample in config.default_samples:
        user_input_dir = get_user_input_dir() / user_name
        placed: Path | None = None

        cached_sample = _cached_default_sample_path(sample, user_input_dir, get_cache_dir())
        if cached_sample is not None:
            if cached_sample.parent == user_input_dir:
                _log.info(f"Using existing default sample in user input directory: {cached_sample}")
                placed = cached_sample
            else:
                placed = ensure_vcf_in_user_input_dir(cached_sample, user_name, _log)

        if placed is None:
            try:
                vcf_path = download_vcf_from_zenodo(
                    sample.zenodo_url,
                    filename=sample.filename or None,
                    logger=_log,
                )
                placed = ensure_vcf_in_user_input_dir(vcf_path, user_name, _log)
            except (requests.RequestException, ValueError, OSError) as exc:
                _log.warning(f"Could not resolve default sample {sample.label}: {exc}")
                continue

        results.append({
            "path": placed,
            "filename": placed.name,
            "label": sample.label,
            "subject_id": sample.subject_id,
            "sex": sample.sex,
            "species": sample.species,
            "reference_genome": sample.reference_genome,
            "license": sample.license,
            "zenodo_url": sample.zenodo_url,
            "source": "zenodo",
        })

    return results


def default_sample_aliases(sample: DefaultSample) -> frozenset[str]:
    """Aliases that resolve to a configured default sample (e.g. anton, livia)."""
    aliases: set[str] = set()
    label = (sample.label or "").strip().lower()
    if label:
        aliases.add(label)
        aliases.add(label.replace(" ", ""))
        aliases.add(label.replace(" ", "-"))
        aliases.add(label.replace(" ", "_"))
        aliases.add(label.split()[0])

    subject_id = (sample.subject_id or "").strip().lower()
    if subject_id:
        aliases.add(subject_id)

    filename = (sample.filename or "").strip()
    if filename:
        stem = sample_stem(filename)
        aliases.add(stem.lower())
        aliases.add(stem.split(".", 1)[0].lower())

    return frozenset(alias for alias in aliases if alias)


def list_default_sample_alias_map() -> dict[str, DefaultSample]:
    """Map alias → DefaultSample for every configured public genome."""
    mapping: dict[str, DefaultSample] = {}
    for sample in get_immutable_config().default_samples:
        for alias in default_sample_aliases(sample):
            mapping.setdefault(alias, sample)
    return mapping


def resolve_default_sample(
    alias: str,
    user_name: str = "local",
    log: Optional[Any] = None,
) -> dict[str, Any]:
    """Resolve one named default sample (``anton``, ``livia``, …) to a placed VCF.

    Looks up ``immutable_mode.default_samples`` aliases, then reuses the same
    cache / Zenodo / ``data/input/users/{user}`` placement path as
    ``resolve_default_samples``.

    Returns a dict with ``path`` (Path) plus sample metadata fields.
    Raises ``ValueError`` when the alias is unknown or the VCF cannot be fetched.
    """
    _log = log or logger
    key = alias.strip().lower()
    alias_map = list_default_sample_alias_map()
    sample = alias_map.get(key)
    if sample is None:
        known = sorted({s.label for s in alias_map.values()})
        known_aliases = sorted(
            {
                next(iter(sorted(default_sample_aliases(s))))
                for s in get_immutable_config().default_samples
            }
        )
        raise ValueError(
            f"Unknown default sample {alias!r}. "
            f"Known genomes: {', '.join(known) or '(none)'}. "
            f"Try aliases: {', '.join(known_aliases) or '(none)'}."
        )

    user_input_dir = get_user_input_dir() / user_name
    placed: Path | None = None

    cached_sample = _cached_default_sample_path(sample, user_input_dir, get_cache_dir())
    if cached_sample is not None:
        if cached_sample.parent == user_input_dir:
            _log.info(f"Using existing default sample in user input directory: {cached_sample}")
            placed = cached_sample
        else:
            placed = ensure_vcf_in_user_input_dir(cached_sample, user_name, _log)

    if placed is None:
        vcf_path = download_vcf_from_zenodo(
            sample.zenodo_url,
            filename=sample.filename or None,
            logger=_log,
        )
        placed = ensure_vcf_in_user_input_dir(vcf_path, user_name, _log)

    return {
        "path": placed,
        "filename": placed.name,
        "label": sample.label,
        "subject_id": sample.subject_id,
        "sex": sample.sex,
        "species": sample.species,
        "reference_genome": sample.reference_genome,
        "license": sample.license,
        "zenodo_url": sample.zenodo_url,
        "source": "zenodo",
        "alias": key,
    }

