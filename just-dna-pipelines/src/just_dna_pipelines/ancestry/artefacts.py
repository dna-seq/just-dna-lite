"""Where an ancestry model's files live on this machine, and how one is put there.

A model's artefacts are files under ``<JUST_DNA_PIPELINES_CACHE_DIR>/ancestry/<model id>/``. One that is
published (`Artefact.published`: a file of a public HuggingFace dataset at a pinned revision) is downloaded by
`fetch`: by ``pipelines ancestry fetch``, and by a run that finds it missing (the command line's and the
worker's; never the HTTP API's process). One that is not published is installed from a local copy
(``pipelines ancestry install-artefact``). Either way a file is accepted only when its size and SHA-256 are the
registry entry's.
"""

import hashlib
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Optional

import httpx
from eliot import log_message, start_action
from huggingface_hub import HfFileSystem, get_token

from just_dna_pipelines.ancestry.models import AncestryModel, Artefact, get_model
from just_dna_pipelines.annotation.resources import get_cache_dir


class ArtefactMismatch(ValueError):
    """The file is not the one the registry entry names."""


class NotInstalled(FileNotFoundError):
    """A model's artefact is not on this machine."""


class FetchFailed(RuntimeError):
    """A published artefact could not be downloaded (no network, or the dataset did not answer)."""


#: A partial download older than this belongs to a process that died; the next fetch removes it. Younger ones
#: may be another process's download in flight (a 9 MB file takes seconds) and are left alone.
STALE_PARTIAL_SECONDS = 3600
PARTIAL_SUFFIX = ".downloading"


def sweep_stale_partials(folder: Path, now: Optional[float] = None) -> list[Path]:
    """Remove the partial downloads in `folder` that a dead process left; the paths removed."""
    if not folder.is_dir():
        return []
    moment = time.time() if now is None else now
    stale = [p for p in folder.glob(f".*{PARTIAL_SUFFIX}") if moment - p.stat().st_mtime > STALE_PARTIAL_SECONDS]
    for path in stale:
        path.unlink(missing_ok=True)
    return stale


def _is_absent_upstream(exc: BaseException) -> bool:
    """True when the dataset answered and does not hold the file (a wrong path, revision or dataset in the
    registry, or one this machine's token may not read): waiting for a network does not help."""
    status = getattr(getattr(exc, "response", None), "status_code", None)
    return isinstance(exc, FileNotFoundError) or status in (401, 403, 404)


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


def _has_file(model: AncestryModel, artefact: Artefact, cache_dir: Optional[Path] = None) -> bool:
    path = artefact_path(model, artefact, cache_dir)
    return path.is_file() and path.stat().st_size == artefact.size_bytes


def is_downloadable(model: AncestryModel, cache_dir: Optional[Path] = None) -> bool:
    """True when the model is not installed and every file it lacks is published: a run downloads them first.
    False for an installed model (nothing is left to download) and for one that lacks a file published nowhere."""
    missing = [a for a in model.artefacts if not _has_file(model, a, cache_dir)]
    return bool(missing) and all(a.published is not None for a in missing)


def can_run(model: AncestryModel, cache_dir: Optional[Path] = None) -> bool:
    """A run may be started for the model: its files are here, or the run's worker can download them."""
    return is_installed(model, cache_dir) or is_downloadable(model, cache_dir)


def with_required_models(models: list[AncestryModel], fetch_missing: bool = False) -> list[AncestryModel]:
    """`models` with every model they read the answer of (`AncestryModel.requires`), each before the model
    that reads it. A required model that was not asked for is added only when this machine can run it (its
    files are here, or this run may download them); otherwise the model that needs it says so itself."""
    ordered: list[AncestryModel] = []

    def add(model: AncestryModel, asked: bool) -> None:
        if any(model.id == other.id for other in ordered):
            return
        for needed in model.requires:
            add(get_model(needed), any(needed == other.id for other in models))
        if asked or is_installed(model) or (fetch_missing and is_downloadable(model)):
            ordered.append(model)

    for model in models:
        add(model, True)
    return ordered


def not_installed_reason(model: AncestryModel, cache_dir: Optional[Path] = None) -> str:
    """What a reader is told while the model's files are missing: that the first run downloads them, or, for
    files published nowhere, how to install a copy."""
    names = ", ".join(f"{a.filename} ({a.size_bytes / 1e6:.1f} MB)" for a in model.artefacts)
    if is_downloadable(model, cache_dir):
        return (
            f"{model.title} is not on this machine yet: {names} is downloaded on its first run, or now with "
            f"`pipelines ancestry fetch {model.id}`."
        )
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


def fetch(model: AncestryModel, cache_dir: Optional[Path] = None) -> list[Path]:
    """Download the model's published files that are missing here; the paths fetched (none when all are here).

    Each file is read from its dataset at the pinned revision with ``HfFileSystem.get`` (file by file, never
    ``snapshot_download``, which copies into the HuggingFace blob store) to a temporary name, checked against
    the registry's size and SHA-256, and only then moved to its place. A file that is not the registered one
    is refused (`ArtefactMismatch`) and the partial file removed; a download that fails raises `FetchFailed`
    naming why; a missing file that is published nowhere raises `NotInstalled`. A file already here whose
    bytes are the registered ones is left alone.
    """
    fetched: list[Path] = []
    filesystem: Optional[HfFileSystem] = None
    for artefact in model.artefacts:
        target = artefact_path(model, artefact, cache_dir)
        if _has_file(model, artefact, cache_dir) and sha256_of(target) == artefact.sha256:
            continue
        place = artefact.published
        if place is None:
            raise NotInstalled(not_installed_reason(model, cache_dir))
        remote = f"datasets/{place.repo_id}@{place.revision}/{place.path}"
        target.parent.mkdir(parents=True, exist_ok=True)
        sweep_stale_partials(target.parent)
        partial = target.with_name(f".{target.name}.{uuid.uuid4().hex}{PARTIAL_SUFFIX}")
        with start_action(action_type="ancestry:artefact_fetch", model=model.id, artefact=artefact.filename, remote=remote):
            try:
                if filesystem is None:
                    filesystem = HfFileSystem(token=get_token())
                filesystem.get(remote, str(partial))
            except (OSError, httpx.HTTPError) as exc:  # no network, no such file; huggingface_hub's own errors are both
                partial.unlink(missing_ok=True)
                where = f"https://huggingface.co/datasets/{place.repo_id}"
                if _is_absent_upstream(exc):
                    # The dataset answered: the file is not where the registry says. Being online does not help.
                    raise FetchFailed(
                        f"{artefact.filename} of {model.title} could not be downloaded: {where} does not serve "
                        f"{place.path} at {place.revision[:12]} ({type(exc).__name__}: {exc}). That is a fault in "
                        f"this app's list of files, not in your connection; with a copy of the file, install it "
                        f"with `pipelines ancestry install-artefact {model.id} PATH`."
                    ) from exc
                raise FetchFailed(
                    f"{artefact.filename} of {model.title} could not be downloaded from {where} "
                    f"({type(exc).__name__}: {exc}). Try again when this machine is online, or install a copy with "
                    f"`pipelines ancestry install-artefact {model.id} PATH`."
                ) from exc
            size, found = partial.stat().st_size, sha256_of(partial)
            if (size, found) != (artefact.size_bytes, artefact.sha256):
                partial.unlink()
                raise ArtefactMismatch(
                    f"{artefact.filename} as downloaded from https://huggingface.co/datasets/{place.repo_id} at "
                    f"{place.revision[:12]} is not the file {model.id} was registered with ({size} bytes, sha256 "
                    f"{found[:12]}…; expected {artefact.size_bytes} bytes, sha256 {artefact.sha256[:12]}…). "
                    "Nothing was installed."
                )
            os.replace(partial, target)
        fetched.append(target)
    return fetched
