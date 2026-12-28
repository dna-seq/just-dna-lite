"""Installing from a module store on another format minor than this app (#68).

When the store moves to a new format minor, the registry client refuses every call of an app on the old one before
it asks anything, though the store keeps serving versions that app reads (just-dna-registry promises the reads, its
INTEGRATION_0_45 section 2). And 0.3.28, on format 0.15, meets a store still on 0.14 for its first hours. So an
install, in both directions, takes the newest version, not withdrawn, whose manifest this app's format reads, and
says when a newer one was passed over.

The stand-in store is served to the real `RegistryClient` through `httpx.MockTransport`, so the client's own
version guard, listing, manifest validation and download run. Its format is this app's own plus or minus one minor
(`VersionInfo.local()`), so the tests stay true after each bump. Its readable manifest is a module compiled at test
time; the unreadable one is the same manifest carrying a warning code this format does not know, which is how a
newer compiler's manifest fails here (coronary 2.4.12 on a format 0.13 client, 2026-12-26).
"""

from __future__ import annotations

import copy
import functools
import io
import json
import re
import tarfile
from pathlib import Path

import httpx
import pytest

from just_dna_pipelines import module_store
from just_dna_pipelines.runtime import environ_guard
from phenotype_fixtures import compile_fixture

with environ_guard():
    from just_dna_registry.client import RegistryClient, RegistryError, VersionMismatchError
    from just_dna_registry.version import VersionInfo

NS, NAME = "test-store", "apoe_epsilon"
URL = "https://store.example"


def _format_beside(steps: int) -> str:
    major, minor, _ = (int(part) for part in VersionInfo.local().format.split("."))
    return f"{major}.{minor + steps}.{0 if steps > 0 else 9}"


@pytest.fixture(scope="module")
def manifests(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict]:
    out = compile_fixture(NAME, tmp_path_factory.mktemp("compiled") / NAME)
    readable = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    unreadable = copy.deepcopy(readable)
    summary = unreadable["compilation"].get("warnings_summary") or {}
    unreadable["compilation"]["warnings_summary"] = {**summary, "code_from_a_newer_format": 1}
    return {"readable": readable, "unreadable": unreadable}


class Store:
    """A module store on *server_format*: each version readable or not, withdrawn or not, listed two a page and
    oldest first, as the live listing is. Records each download and every path asked."""

    def __init__(self, server_format: str, versions: dict[str, tuple[str, bool]], manifests: dict[str, dict],
                 api: str = "v1", refuse_manifests: int | None = None) -> None:
        self.server_format, self.versions, self.manifests, self.api = server_format, versions, manifests, api
        self.refuse_manifests = refuse_manifests
        self.downloads: list[str] = []
        self.asked: list[str] = []

    def newest(self) -> str:
        live = [v for v, (_, yanked) in self.versions.items() if not yanked]
        return max(live, key=lambda v: tuple(int(p) for p in v.split(".")))

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v1")
        self.asked.append(path)
        if path == "/version":
            return httpx.Response(200, json={"api": self.api, "registry": "9.9.9", "format": self.server_format,
                                             "compiler": self.server_format, "mode": "test"})
        if path == f"/modules/{NS}/{NAME}":
            return httpx.Response(200, json={"namespace": NS, "name": NAME, "latest_version": self.newest()})
        if path == f"/modules/{NS}/{NAME}/versions":
            page, size = int(request.url.params.get("page", 1)), 2
            ordered = sorted(self.versions, key=lambda v: tuple(int(p) for p in v.split(".")))
            items = [{"version": v, "yanked": self.versions[v][1]} for v in ordered[(page - 1) * size: page * size]]
            return httpx.Response(200, json={"items": items, "total": len(ordered), "page": page, "per_page": size})
        found = re.fullmatch(rf"/modules/{NS}/{NAME}/versions/([^/]+)/(manifest|download)", path)
        if found:
            version, what = found.groups()
            if what == "manifest":
                if self.refuse_manifests is not None:
                    return httpx.Response(self.refuse_manifests, json={"detail": "client_format_too_old"})
                kind, _ = self.versions[version]
                return httpx.Response(200, json=self.manifests[kind])
            self.downloads.append(version)
            return httpx.Response(200, content=_tarball(version))
        return httpx.Response(404, json={"detail": f"not served by the stand-in: {path}"})


def _tarball(version: str) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for fname, data in (("manifest.json", json.dumps({"identity": {"version": version}}).encode()),
                            ("weights.parquet", b"PAR1")):
            info = tarfile.TarInfo(fname)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Put a stand-in store behind the real client, as `module_store` constructs it; downloads registered nowhere."""
    monkeypatch.setattr(module_store, "register_downloaded_module", lambda d: d.name)

    def use(store: Store) -> Path:
        monkeypatch.setattr(module_store, "RegistryClient",
                            functools.partial(RegistryClient, transport=httpx.MockTransport(store.handle)))
        return tmp_path / "modules"
    return use


def ahead_store(manifests: dict[str, dict]) -> Store:
    """One minor ahead: 1.10.0 and 1.9.0 written by a newer compiler, 1.11.0 withdrawn; 1.1.0 is the newest this app
    reads (1.10 sorts above 1.9 and 1.2, as SemVer, never as text)."""
    return Store(_format_beside(+1), {
        "1.0.0": ("readable", False), "1.1.0": ("readable", False), "1.2.0": ("unreadable", False),
        "1.9.0": ("unreadable", False), "1.10.0": ("unreadable", False), "1.11.0": ("readable", True),
    }, manifests)


def test_an_app_behind_the_store_installs_the_newest_version_it_reads_and_says_which_it_passed_over(
        serve, manifests) -> None:
    store = ahead_store(manifests)
    modules_dir = serve(store)
    report = module_store.install_default_modules([f"{NS}/{NAME}"], url=URL, modules_dir=modules_dir)
    assert report["installed"] == [f"{NS}/{NAME}@1.1.0"]
    assert report["failed"] == []
    assert store.downloads == ["1.1.0"]
    assert report["behind"] == [f"{NS}/{NAME}@1.1.0 (1.10.0 needs a newer app)"]
    assert module_store.count_line(report) == "Default modules on this computer: 1 of 1"
    # The store's listing then says its newest needs a newer app, instead of offering an update to the same 1.1.0;
    # a version published after it is offered again.
    assert module_store.newer_needs_newer_app(NS, NAME, "1.10.0", modules_dir) == "1.10.0"
    assert module_store.newer_needs_newer_app(NS, NAME, "1.12.0", modules_dir) is None


@pytest.mark.parametrize("written_on", [None, _format_beside(-1)])
def test_a_note_written_by_an_app_on_another_format_is_not_believed(serve, manifests, written_on: str | None) -> None:
    """#71: 0.3.28, on format 0.14, noted drug_response 0.2.2 as unreadable and kept no format in the note; the next
    app reads 0.2.2, and its Catalog went on saying a newer app is needed and offered no update."""
    modules_dir = serve(ahead_store(manifests))
    module_store.install_registry_module(NS, NAME, None, URL, modules_dir=modules_dir)
    note = modules_dir / ".newer_needs_newer_app.json"
    known = json.loads(note.read_text(encoding="utf-8"))
    entry = known[module_store.local_key(NS, NAME)]
    assert entry.pop("format", None) == VersionInfo.local().format
    if written_on is not None:
        entry["format"] = written_on
    note.write_text(json.dumps(known), encoding="utf-8")
    assert module_store.newer_needs_newer_app(NS, NAME, "1.10.0", modules_dir) is None


def test_an_app_ahead_of_the_store_installs_its_newest_version_and_says_nothing_about_age(serve, manifests) -> None:
    store = Store(_format_beside(-1), {"1.0.0": ("readable", False), "2.0.0": ("readable", False)}, manifests)
    modules_dir = serve(store)
    report = module_store.install_default_modules([f"{NS}/{NAME}"], url=URL, modules_dir=modules_dir)
    assert report["installed"] == [f"{NS}/{NAME}@2.0.0"]
    assert report["behind"] == []
    assert store.downloads == ["2.0.0"]
    installed = module_store.install_registry_module(NS, NAME, None, URL, modules_dir=modules_dir)
    assert (installed.version, installed.passed_over, installed.note(NAME)) == ("2.0.0", None, None)
    assert module_store.newer_needs_newer_app(NS, NAME, "2.0.0", modules_dir) is None


def test_a_version_named_is_installed_only_if_this_app_reads_it_never_swapped_for_another(serve, manifests) -> None:
    store = ahead_store(manifests)
    modules_dir = serve(store)
    installed = module_store.install_registry_module(NS, NAME, "1.0.0", URL, modules_dir=modules_dir)
    assert (installed.version, installed.passed_over) == ("1.0.0", None)
    with pytest.raises(module_store.UnreadableVersion, match=r"1\.9\.0 cannot be read"):
        module_store.install_registry_module(NS, NAME, "1.9.0", URL, modules_dir=modules_dir)
    assert store.downloads == ["1.0.0"]
    report = module_store.install_default_modules([f"{NS}/{NAME}@1.2.0"], url=URL, modules_dir=modules_dir / "pinned")
    assert report["installed"] == [] and report["failed"][0].startswith(f"{NS}/{NAME}: {NS}/{NAME} 1.2.0 cannot be read")


def test_a_store_with_no_version_this_app_reads_is_refused_naming_its_newest(serve, manifests) -> None:
    store = Store(_format_beside(+1), {"3.0.0": ("unreadable", False), "3.1.0": ("unreadable", False)}, manifests)
    modules_dir = serve(store)
    with pytest.raises(module_store.UnreadableVersion, match=r"none of its 2 versions \(newest 3\.1\.0\)"):
        module_store.install_registry_module(NS, NAME, None, URL, modules_dir=modules_dir)
    assert store.downloads == []


def test_the_store_s_own_refusal_is_shown_as_it_is_never_walked_past(serve, manifests) -> None:
    """A module not known to be human stays refused to a client before format 0.14 (`409 client_format_too_old`):
    that answer must surface, never be read as "this version is unreadable, try the next"."""
    store = Store(_format_beside(+1), {"1.0.0": ("readable", False)}, manifests, refuse_manifests=409)
    modules_dir = serve(store)
    with pytest.raises(RegistryError) as refused:
        module_store.install_registry_module(NS, NAME, None, URL, modules_dir=modules_dir)
    assert refused.value.status_code == 409 and store.downloads == []


def test_another_api_version_and_every_other_call_still_refuse(serve, manifests) -> None:
    store = Store(_format_beside(+1), {"1.0.0": ("readable", False)}, manifests, api="v2")
    modules_dir = serve(store)
    with pytest.raises(VersionMismatchError):
        module_store.install_registry_module(NS, NAME, None, URL, modules_dir=modules_dir)
    # Publishing and checking keep the guard: the client as the publish routes build it refuses a store one format
    # minor away in either direction before it sends anything.
    for steps in (+1, -1):
        other = Store(_format_beside(steps), {"1.0.0": ("readable", False)}, manifests)
        with RegistryClient(URL, transport=httpx.MockTransport(other.handle)) as client:
            with pytest.raises(VersionMismatchError):
                client.assert_compatible()
    assert store.downloads == []
