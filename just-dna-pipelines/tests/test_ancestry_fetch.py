"""Downloading an ancestry model's published files (`ancestry.artefacts.fetch`, `pipelines ancestry fetch`, a run
that is asked to fetch what it lacks).

A stand-in takes `HfFileSystem`'s place: it serves the bytes a test gave it, records every path it was asked for,
and can be offline. Nothing here reaches the network, and every expected hash is computed from the test's own bytes.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import httpx
import polars as pl
import pytest
from rich.console import Console
from typer.testing import CliRunner

from just_dna_pipelines.ancestry import artefacts, cli, compute, models, results
from just_dna_pipelines.ancestry.cli import app
from just_dna_pipelines.ancestry.compute import Outcome, run_models
from just_dna_pipelines.ancestry.models import Artefact, Published
from just_dna_pipelines.annotation import restoration
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME

REPO, REVISION = "test-org/ancestry-test", "0123456789abcdef0123456789abcdef01234567"
CONTENT = b"the registered bytes of a marker table"
TAMPERED = b"THE registered bytes of a marker table"  # the same size
assert len(CONTENT) == len(TAMPERED)


class Hub:
    """Stands in for `HfFileSystem`."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.tokens: list[object] = []
        self.offline = False
        self.breaks_after: int | None = None  # bytes written before the connection drops

    def __call__(self, token: object = None) -> "Hub":
        self.tokens.append(token)
        return self

    def get(self, rpath: str, lpath: str) -> None:
        self.asked.append(rpath)
        if self.offline:
            raise httpx.ConnectError("no route to huggingface.co")
        if rpath not in self.files:
            raise FileNotFoundError(rpath)
        if self.breaks_after is not None:
            Path(lpath).write_bytes(self.files[rpath][: self.breaks_after])
            raise httpx.ReadError("connection reset")
        Path(lpath).write_bytes(self.files[rpath])


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "cache"
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(directory))
    monkeypatch.setenv("PRS_CACHE_DIR", str(tmp_path / "prs-cache"))
    return directory


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> Hub:
    stand_in = Hub()
    monkeypatch.setattr(artefacts, "HfFileSystem", stand_in)
    monkeypatch.setattr(artefacts, "get_token", lambda: "a-token")
    return stand_in


def remote(model_id: str, filename: str) -> str:
    return f"datasets/{REPO}@{REVISION}/{model_id}/{filename}"


def publish(monkeypatch: pytest.MonkeyPatch, hub: Hub, base: models.AncestryModel, *files: tuple[str, bytes, bool]) -> models.AncestryModel:
    """Register a copy of `base` whose artefacts are `files` (name, bytes, whether it is published), the
    published ones served by the hub."""
    listed = []
    for name, content, is_published in files:
        listed.append(Artefact(
            filename=name, size_bytes=len(content), sha256=hashlib.sha256(content).hexdigest(), description="test",
            published=Published(repo_id=REPO, revision=REVISION, path=f"{base.id}/{name}") if is_published else None))
        if is_published:
            hub.files[remote(base.id, name)] = content
    model = base.model_copy(update={"artefacts": tuple(listed)})
    monkeypatch.setitem(models.MODELS, model.id, model)
    return model


def folder_files(cache: Path, model: models.AncestryModel) -> list[str]:
    folder = cache / "ancestry" / model.id
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


# --- fetch -------------------------------------------------------------------------------------


def test_fetch_installs_the_registered_file_from_its_pinned_revision(cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    assert not artefacts.is_installed(model) and artefacts.is_downloadable(model) and artefacts.can_run(model)
    reason = artefacts.not_installed_reason(model)
    assert "is downloaded on its first run" in reason and "markers.parquet" in reason
    assert "pipelines ancestry fetch gnomad_mixture" in reason and "install-artefact" not in reason

    target = cache / "ancestry" / "gnomad_mixture" / "markers.parquet"
    assert artefacts.fetch(model) == [target]
    assert target.read_bytes() == CONTENT and folder_files(cache, model) == ["markers.parquet"]  # no partial file left
    assert hub.asked == [remote("gnomad_mixture", "markers.parquet")]  # that dataset, that revision, that path
    assert hub.tokens == ["a-token"]
    assert artefacts.verified_path(model, model.artefacts[0]) == target
    # Installed: nothing is left to download, and a second fetch asks for nothing.
    assert artefacts.is_installed(model) and not artefacts.is_downloadable(model) and artefacts.can_run(model)
    assert artefacts.fetch(model) == [] and len(hub.asked) == 1


@pytest.mark.parametrize("served", [TAMPERED, CONTENT + b" and more", CONTENT[:-3], b""])
def test_a_downloaded_file_that_is_not_the_registered_one_is_refused_and_removed(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch, served: bytes
) -> None:
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    hub.files[remote("gnomad_mixture", "markers.parquet")] = served
    with pytest.raises(artefacts.ArtefactMismatch, match="is not the file gnomad_mixture was registered with") as refusal:
        artefacts.fetch(model)
    assert hashlib.sha256(served).hexdigest()[:12] in str(refusal.value) and f"{len(served)} bytes" in str(refusal.value)
    assert folder_files(cache, model) == [] and not artefacts.is_installed(model)
    assert artefacts.is_downloadable(model)  # still offered: the next run tries again


def test_a_file_here_with_other_bytes_is_fetched_again(cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    """The listing checks the size only, so a file of the right size and the wrong bytes reads as installed;
    a fetch hashes it and replaces it."""
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    target = cache / "ancestry" / "gnomad_mixture" / "markers.parquet"
    target.parent.mkdir(parents=True)
    target.write_bytes(TAMPERED)
    assert artefacts.is_installed(model)
    assert artefacts.fetch(model) == [target] and target.read_bytes() == CONTENT


@pytest.mark.parametrize("breaks_after", [None, 10])
def test_a_download_that_fails_says_why_and_leaves_no_partial_file(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch, breaks_after: int | None
) -> None:
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    hub.offline, hub.breaks_after = breaks_after is None, breaks_after
    error = "ConnectError: no route to huggingface.co" if breaks_after is None else "ReadError: connection reset"
    with pytest.raises(artefacts.FetchFailed, match="could not be downloaded") as failure:
        artefacts.fetch(model)
    assert error in str(failure.value) and f"https://huggingface.co/datasets/{REPO}" in str(failure.value)
    assert "install-artefact gnomad_mixture" in str(failure.value) and "when this machine is online" in str(failure.value)
    assert folder_files(cache, model) == []
    # A path the dataset does not hold at that revision is the same kind of failure.
    hub.offline, hub.breaks_after, hub.files = False, None, {}
    with pytest.raises(artefacts.FetchFailed, match="FileNotFoundError"):
        artefacts.fetch(model)


class NotFound(httpx.HTTPStatusError):
    """What huggingface_hub raises for a path, revision or dataset that is not there: an HTTP error with a 404."""

    def __init__(self) -> None:
        request = httpx.Request("GET", "https://huggingface.co/x")
        super().__init__("404 Client Error", request=request, response=httpx.Response(404, request=request))


@pytest.mark.parametrize("missing", [FileNotFoundError("no such path"), NotFound()])
def test_a_file_the_dataset_does_not_hold_is_not_blamed_on_the_connection(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch, missing: Exception
) -> None:
    """The dataset answered: waiting for a network would never help, so the reader is not told to."""
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))

    def absent(rpath: str, lpath: str) -> None:
        raise missing

    monkeypatch.setattr(hub, "get", absent)
    with pytest.raises(artefacts.FetchFailed) as failure:
        artefacts.fetch(model)
    said = str(failure.value)
    assert "does not serve gnomad_mixture/markers.parquet at 0123456789ab" in said and "not in your connection" in said
    assert "online" not in said and "install-artefact gnomad_mixture" in said
    hub.offline = True
    monkeypatch.undo()


def test_a_dead_process_s_partial_download_is_swept_by_the_next_fetch_and_a_fresh_one_is_left(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    folder = cache / "ancestry" / "gnomad_mixture"
    folder.mkdir(parents=True)
    old, fresh = folder / ".markers.parquet.dead.downloading", folder / ".markers.parquet.live.downloading"
    for path in (old, fresh):
        path.write_bytes(b"half a file")
    long_ago = old.stat().st_mtime - artefacts.STALE_PARTIAL_SECONDS - 60
    os.utime(old, (long_ago, long_ago))
    artefacts.fetch(model)
    # The fresh one may be another process's download in flight.
    assert folder_files(cache, model) == [".markers.parquet.live.downloading", "markers.parquet"]


def test_a_run_replaces_an_installed_file_of_the_right_size_and_the_wrong_bytes_when_it_may_download(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The listing checks the size only, so such a file reads as installed and the model's own check refuses
    it at run time. A run that may download fetches the registered file and reads again; one that may not
    says to install it again."""
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    target = cache / "ancestry" / "gnomad_mixture" / "markers.parquet"
    target.parent.mkdir(parents=True)
    target.write_bytes(TAMPERED)
    read: list[bytes] = []

    def runner(sample_dir: Path, intervals: bool) -> Outcome:
        path = artefacts.verified_path(model, model.artefacts[0])  # what every real runner does first
        read.append(path.read_bytes())
        return Outcome("computed", result={"shares": []})

    folder = sample_folder(tmp_path)
    quiet = run_models(folder, ["gnomad_mixture"], runners={"gnomad_mixture": runner})[0]
    assert quiet.status == "not_assessed" and "install it again" in quiet.reason and hub.asked == [] and read == []
    record = run_models(folder, ["gnomad_mixture"], runners={"gnomad_mixture": runner}, fetch_missing=True)[0]
    assert record.status == "computed" and read == [CONTENT] and target.read_bytes() == CONTENT
    assert hub.asked == [remote("gnomad_mixture", "markers.parquet")]

    # Offline, the corrupt file cannot be replaced: said, with both facts' worth of reason, and nothing stored.
    target.write_bytes(TAMPERED)
    hub.offline = True
    other = run_models(sample_folder(tmp_path, "other"), ["gnomad_mixture"], runners={"gnomad_mixture": runner}, fetch_missing=True)[0]
    assert other.status == "not_assessed" and "could not be downloaded" in other.reason and len(read) == 1


def test_a_file_published_nowhere_is_not_fetched_and_the_model_is_not_offered(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    unpublished = publish(monkeypatch, hub, models.ANCIENT_MIXTURE, ("panel.parquet", CONTENT, False))
    assert not artefacts.is_downloadable(unpublished) and not artefacts.can_run(unpublished)
    assert "install-artefact ancient_mixture" in artefacts.not_installed_reason(unpublished)
    with pytest.raises(artefacts.NotInstalled, match="install-artefact ancient_mixture"):
        artefacts.fetch(unpublished)

    # One file published and one not: a run could not complete the model, so it is not offered; the published
    # file is fetched and the other still asked for. With the other installed by hand, the rest is downloadable.
    mixed = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("a.parquet", CONTENT, True), ("b.parquet", TAMPERED, False))
    assert not artefacts.is_downloadable(mixed)
    with pytest.raises(artefacts.NotInstalled):
        artefacts.fetch(mixed)
    assert folder_files(cache, mixed) == ["a.parquet"]
    (cache / "ancestry" / "gnomad_mixture" / "a.parquet").unlink()
    local = cache / "copy-of-b"
    local.write_bytes(TAMPERED)
    artefacts.install_artefact(mixed, local)
    assert artefacts.is_downloadable(mixed) and not artefacts.is_installed(mixed)
    assert [p.name for p in artefacts.fetch(mixed)] == ["a.parquet"] and artefacts.is_installed(mixed)
    assert hub.asked == [remote("gnomad_mixture", "a.parquet")] * 2  # the unpublished file was never asked for

    assert not artefacts.is_downloadable(models.SUPERPOPULATION) and artefacts.fetch(models.SUPERPOPULATION) == []


def test_the_registry_names_where_the_published_files_are() -> None:
    """The files published on 2026-12-24 and 2026-12-27, each at `<model id>/<filename>` of one dataset at one commit;
    the ancient panel is not published."""
    for model in (models.FINE_POPULATION, models.GNOMAD_MIXTURE, models.NEANDERTHAL_SHARE):
        for artefact in model.artefacts:
            assert artefact.published == Published(
                repo_id="just-dna-seq/ancestry-models", revision="f67d4c475551267d0eb225587ff0e951b1282b90",
                path=f"{model.id}/{artefact.filename}")
    assert [a.published for a in models.ANCIENT_MIXTURE.artefacts] == [None]
    assert models.SUPERPOPULATION.artefacts == ()


# --- a run -------------------------------------------------------------------------------------


def sample_folder(tmp_path: Path, name: str = "person") -> Path:
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    pl.DataFrame({"chrom": ["1"], "start": [100]}, schema={"chrom": pl.String, "start": pl.UInt32}).write_parquet(
        folder / NORMALIZED_PARQUET_NAME)
    (folder / restoration.VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "GRCh38"}), encoding="utf-8")
    return folder


class Asked:
    """Runners that record which model ran and whether its file was there when it did."""

    def __init__(self, cache: Path) -> None:
        self.cache = cache
        self.ran: list[tuple[str, list[str]]] = []

    def runners(self) -> dict[str, compute.Runner]:
        def runner(model_id: str) -> compute.Runner:
            def run(sample_dir: Path, intervals: bool) -> Outcome:
                self.ran.append((model_id, folder_files(self.cache, models.MODELS[model_id])))
                return Outcome("computed", result={"shares": [], "ranked": []})
            return run
        return {model_id: runner(model_id) for model_id in models.MODELS}


def test_a_run_downloads_a_missing_published_file_first_only_when_it_is_asked_to(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    folder, asked = sample_folder(tmp_path), Asked(cache)

    # A caller that may not download (the HTTP API's process reads through this default) is told what a run does.
    quiet = run_models(folder, ["gnomad_mixture"], runners=asked.runners())[0]
    assert quiet.status == "not_assessed" and "is downloaded on its first run" in quiet.reason
    assert hub.asked == [] and asked.ran == [] and results.read_records(folder) == {}
    state = {m.id: m for m in results.sample_state(folder, None).models}["gnomad_mixture"]
    assert (state.status, state.downloadable, state.reason) == ("not_installed", True, quiet.reason)

    record = run_models(folder, ["gnomad_mixture"], runners=asked.runners(), fetch_missing=True)[0]
    assert record.status == "computed"
    assert hub.asked == [remote("gnomad_mixture", "markers.parquet")]
    assert asked.ran == [("gnomad_mixture", ["markers.parquet"])]  # the file was in place before the model ran
    state = {m.id: m for m in results.sample_state(folder, None).models}["gnomad_mixture"]
    assert (state.status, state.downloadable) == ("computed", False)
    run_models(folder, ["gnomad_mixture"], runners=asked.runners(), fetch_missing=True, force=True)
    assert len(hub.asked) == 1 and len(asked.ran) == 2  # installed now: nothing is downloaded again


@pytest.mark.parametrize(("offline", "served", "said"), [
    (True, CONTENT, "could not be downloaded"),
    (False, TAMPERED, "is not the file gnomad_mixture was registered with"),
])
def test_a_run_whose_download_fails_says_why_stores_nothing_and_runs_the_other_models(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, offline: bool, served: bytes, said: str
) -> None:
    model = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    hub.offline = offline
    hub.files[remote("gnomad_mixture", "markers.parquet")] = served
    folder, asked = sample_folder(tmp_path), Asked(cache)
    records = run_models(folder, ["superpopulation", "gnomad_mixture"], runners=asked.runners(), fetch_missing=True)
    assert [(r.model, r.status) for r in records] == [("superpopulation", "computed"), ("gnomad_mixture", "not_assessed")]
    assert said in records[1].reason
    assert [name for name, _ in asked.ran] == ["superpopulation"] and folder_files(cache, model) == []
    assert set(results.read_records(folder)) == {"superpopulation"}  # this machine's trouble is not the sample's answer
    state = {m.id: m for m in results.sample_state(folder, None).models}["gnomad_mixture"]
    assert (state.status, state.downloadable) == ("not_installed", True)

    # Online again, with the right file: the next run downloads it and answers.
    hub.offline = False
    hub.files[remote("gnomad_mixture", "markers.parquet")] = CONTENT
    again = run_models(folder, ["gnomad_mixture"], runners=asked.runners(), fetch_missing=True)[0]
    assert again.status == "computed" and len(hub.asked) == 2


def test_a_run_does_not_try_to_download_a_file_published_nowhere(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    publish(monkeypatch, hub, models.FINE_POPULATION, ("model.npz", CONTENT, False))
    record = run_models(sample_folder(tmp_path), ["fine_population"], runners=Asked(cache).runners(), fetch_missing=True)[0]
    assert record.status == "not_assessed" and "install-artefact fine_population" in record.reason
    assert hub.asked == []


def test_a_run_downloads_the_file_of_a_model_another_one_requires(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The ancient mixture reads the gnomAD mixture's answer: asked for alone on a fresh machine, a run that
    may download fetches the gnomAD table and runs that model first; its own file, published nowhere, is then
    what is missing."""
    gnomad = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", CONTENT, True))
    publish(monkeypatch, hub, models.ANCIENT_MIXTURE, ("panel.parquet", TAMPERED, False))
    asked = Asked(cache)
    records = run_models(sample_folder(tmp_path), ["ancient_mixture"], runners=asked.runners(), fetch_missing=True)
    assert [(r.model, r.status) for r in records] == [("gnomad_mixture", "computed"), ("ancient_mixture", "not_assessed")]
    assert hub.asked == [remote("gnomad_mixture", "markers.parquet")] and artefacts.is_installed(gnomad)
    assert "install-artefact ancient_mixture" in records[1].reason and [name for name, _ in asked.ran] == ["gnomad_mixture"]
    # A caller that may not download adds the required model only once its file is here.
    quiet = run_models(sample_folder(tmp_path, "other"), ["ancient_mixture"], runners=asked.runners())
    assert [r.model for r in quiet] == ["gnomad_mixture", "ancient_mixture"]
    (cache / "ancestry" / "gnomad_mixture" / "markers.parquet").unlink()
    without = run_models(sample_folder(tmp_path, "third"), ["ancient_mixture"], runners=asked.runners())
    assert [r.model for r in without] == ["ancient_mixture"] and len(hub.asked) == 1


# --- the command -------------------------------------------------------------------------------


def test_the_fetch_command_fetches_every_published_model_or_the_named_ones(
    cache: Path, hub: Hub, monkeypatch: pytest.MonkeyPatch
) -> None:
    fine = publish(monkeypatch, hub, models.FINE_POPULATION, ("fine.npz", CONTENT, True))
    gnomad = publish(monkeypatch, hub, models.GNOMAD_MIXTURE, ("markers.parquet", TAMPERED, True))
    ancient = publish(monkeypatch, hub, models.ANCIENT_MIXTURE, ("panel.parquet", CONTENT, False))
    neanderthal = publish(monkeypatch, hub, models.NEANDERTHAL_SHARE, ("sites.parquet", CONTENT, True))
    monkeypatch.setattr(cli, "console", Console(width=400))  # one line a message, whatever the terminal
    runner = CliRunner()

    one = runner.invoke(app, ["fetch", "fine_population"])
    assert one.exit_code == 0, one.output
    assert hub.asked == [remote("fine_population", "fine.npz")] and hashlib.sha256(CONTENT).hexdigest() in one.output
    assert artefacts.is_installed(fine) and not artefacts.is_installed(gnomad)

    every = runner.invoke(app, ["fetch"])  # every model whose files are published; the unpublished one is passed over
    assert every.exit_code == 0, every.output
    assert hub.asked == [remote("fine_population", "fine.npz"), remote("gnomad_mixture", "markers.parquet"),
                         remote("neanderthal_share", "sites.parquet")]
    assert artefacts.is_installed(neanderthal)
    assert "fine_population: nothing to fetch" in every.output
    assert artefacts.is_installed(gnomad) and not artefacts.is_installed(ancient)

    named = runner.invoke(app, ["fetch", "ancient_mixture"])  # named, and published nowhere: an error that says what to do
    assert named.exit_code == 1 and "install-artefact ancient_mixture" in named.output

    (cache / "ancestry" / "gnomad_mixture" / "markers.parquet").unlink()
    hub.offline = True
    offline = runner.invoke(app, ["fetch"])
    assert offline.exit_code == 1 and "gnomad_mixture: markers.parquet of" in offline.output and "could not be downloaded" in offline.output
    assert "fine_population: nothing to fetch" in offline.output  # the one that is here is not a failure

    listing = runner.invoke(app, ["models"]).output
    assert "no (downloaded on its first run)" in listing  # the missing published one says how it arrives
