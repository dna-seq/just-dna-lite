"""Where an ancestry model's files live on this machine, and how one is put there.

A model's artefacts are files under ``<JUST_DNA_PIPELINES_CACHE_DIR>/ancestry/<model id>/``. Nothing here
downloads one: until the files are published somewhere, a file is installed from a local copy
(``pipelines ancestry install-artefact``), and it is accepted only when its SHA-256 is the registry entry's.
"""

import hashlib
import os
import shutil
from pathlib import Path
from typing import Optional

from eliot import log_message

from just_dna_pipelines.ancestry.models import AncestryModel, Artefact
from just_dna_pipelines.annotation.resources import get_cache_dir


class ArtefactMismatch(ValueError):
    """The file is not the one the registry entry names."""


class NotInstalled(FileNotFoundError):
    """A model's artefact is not on this machine."""


def model_dir(model: AncestryModel, cache_dir: Optional[Path] = None) -> Path:
    """Where this model's artefacts live (may not exist yet). Call `runtime.load_env()` first."""
    return (cache_dir if cache_dir is not None else get_cache_dir()) / "ancestry" / model.id


def artefact_path(model: AncestryModel, artefact: Artefact, cache_dir: Optional[Path] = None) -> Path:
    return model_dir(model, cache_dir) / artefact.filename


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_installed(model: AncestryModel, cache_dir: Optional[Path] = None) -> bool:
    """True when every artefact is on disk with the size the entry states. The hash is checked when a file
    is installed and again when a run reads it (`verified_path`), not here: this is asked on every listing."""
    return all(
        (path := artefact_path(model, a, cache_dir)).is_file() and path.stat().st_size == a.size_bytes
        for a in model.artefacts
    )


def not_installed_reason(model: AncestryModel) -> str:
    """What a reader is told while the model's files are missing."""
    names = ", ".join(f"{a.filename} ({a.size_bytes / 1e6:.1f} MB)" for a in model.artefacts)
    return (
        f"{model.title} is not installed on this machine: it needs {names}. Its files are not published yet; "
        f"with a copy, run `pipelines ancestry install-artefact {model.id} PATH`."
    )


def verified_path(model: AncestryModel, artefact: Artefact, cache_dir: Optional[Path] = None) -> Path:
    """The installed artefact, after checking it is the registry entry's file."""
    path = artefact_path(model, artefact, cache_dir)
    if not path.is_file():
        raise NotInstalled(not_installed_reason(model))
    found = sha256_of(path)
    if found != artefact.sha256:
        raise ArtefactMismatch(
            f"{path.name} in the cache is not the file {model.id} was registered with "
            f"(sha256 {found[:12]}…, expected {artefact.sha256[:12]}…): install it again."
        )
    return path


def install_artefact(model: AncestryModel, source: Path, cache_dir: Optional[Path] = None) -> Path:
    """Copy `source` into the model's folder as the artefact it is, named by its SHA-256.

    The file is matched to an artefact by hash, not by name, so a copy under any name installs; one that
    matches none is refused, naming what was expected. The copy lands under a temporary name and is renamed.
    """
    if not source.is_file():
        raise FileNotFoundError(f"No file {source}")
    found = sha256_of(source)
    artefact = next((a for a in model.artefacts if a.sha256 == found), None)
    if artefact is None:
        expected = "; ".join(f"{a.filename}: sha256 {a.sha256}" for a in model.artefacts) or "it has no artefacts"
        raise ArtefactMismatch(
            f"{source.name} (sha256 {found}) is not an artefact of {model.id}. Expected {expected}."
        )
    target = artefact_path(model, artefact, cache_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".installing")
    shutil.copyfile(source, partial)
    os.replace(partial, target)
    log_message(message_type="ancestry:artefact_installed", model=model.id, artefact=artefact.filename, sha256=found)
    return target
