"""`uv run start` builds the interface itself and names what is missing (Anton, 2026-12-21: "uv should do it for
me and tell me if something is missing")."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from urllib.error import URLError

import pytest

from just_dna_lite import ui_build
from just_dna_lite.ui_build import UiBuildError, build_is_stale, ensure_ui_build, install_is_stale


def _ui(tmp_path: Path, built: bool, modules: bool = True) -> Path:
    ui = tmp_path / "ui"
    (ui / "src" / "components").mkdir(parents=True)
    (ui / "package.json").write_text("{}", encoding="utf-8")
    (ui / "bun.lock").write_text("", encoding="utf-8")
    (ui / "src" / "components" / "A.tsx").write_text("x", encoding="utf-8")
    if modules:
        (ui / "node_modules").mkdir()
    if built:
        (ui / "dist").mkdir()
        (ui / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    return ui


def _age(path: Path, seconds: int) -> None:
    stamp = path.stat().st_mtime - seconds
    os.utime(path, (stamp, stamp))


def test_a_build_is_stale_when_missing_or_older_than_a_source(tmp_path: Path) -> None:
    assert build_is_stale(_ui(tmp_path / "a", built=False))
    ui = _ui(tmp_path / "b", built=True)
    for source in (ui / "package.json", ui / "bun.lock", ui / "src" / "components" / "A.tsx"):
        _age(source, 100)
    assert not build_is_stale(ui)
    _age(ui / "dist" / "index.html", 200)                           # a source edited after the build
    assert build_is_stale(ui)


def test_a_current_build_needs_no_bun(tmp_path: Path, monkeypatch) -> None:
    ui = _ui(tmp_path, built=True)
    for source in (ui / "package.json", ui / "bun.lock", ui / "src" / "components" / "A.tsx"):
        _age(source, 100)
    monkeypatch.setattr(ui_build, "find_bun", lambda: None)
    assert ensure_ui_build(ui, echo=lambda _line: None) == ui / "dist"


def test_a_stale_build_without_bun_or_network_names_the_install_command(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ui_build, "find_bun", lambda: None)

    def offline(url: str) -> bytes:
        raise URLError("no network")

    monkeypatch.setattr(ui_build, "_download", offline)
    with pytest.raises(UiBuildError) as raised:
        ensure_ui_build(_ui(tmp_path, built=False), echo=lambda _line: None)
    message = str(raised.value)
    assert "bun" in message and "uv run start" in message and "no network" in message
    assert ui_build.BUN_INSTALL_HINT.get(sys.platform, ui_build.BUN_INSTALL_HINT["default"]) in message


def test_dependencies_are_installed_only_when_missing_or_the_lockfile_moved(tmp_path: Path) -> None:
    assert install_is_stale(_ui(tmp_path / "a", built=False, modules=False))
    ui = _ui(tmp_path / "b", built=False)
    _age(ui / "package.json", 100)
    _age(ui / "bun.lock", 100)
    assert not install_is_stale(ui)
    _age(ui / "node_modules", 200)
    assert install_is_stale(ui)


def test_a_folder_without_ui_sources_is_refused(tmp_path: Path) -> None:
    with pytest.raises(UiBuildError, match="package.json"):
        ensure_ui_build(tmp_path, echo=lambda _line: None)


def test_the_build_runs_bun_install_then_build_and_reports_a_failure(tmp_path: Path, monkeypatch) -> None:
    """A fake bun records its calls; a failing one ends in an error naming the step."""
    calls: list[list[str]] = []
    fake = tmp_path / "bun"
    fake.write_text("x", encoding="utf-8")
    monkeypatch.setattr(ui_build, "find_bun", lambda: fake)

    class Done:
        def __init__(self, code: int) -> None:
            self.returncode = code

    def run(argv: list[str], cwd: Path, check: bool, env: dict[str, str]) -> Done:
        assert env["ASTRO_TELEMETRY_DISABLED"] == "1" and env["PATH"].split(os.pathsep)[0] == str(tmp_path)
        calls.append(argv[1:])
        if argv[1:] == ["run", "build"]:
            (cwd / "dist").mkdir(exist_ok=True)
            (cwd / "dist" / "index.html").write_text("ok", encoding="utf-8")
        return Done(0)

    monkeypatch.setattr(ui_build.subprocess, "run", run)
    ui = _ui(tmp_path / "w", built=False, modules=False)
    assert ensure_ui_build(ui, echo=lambda _line: None) == ui / "dist"
    assert calls == [["install"], ["run", "build"]]

    monkeypatch.setattr(ui_build.subprocess, "run", lambda argv, cwd, check, env: Done(1))
    with pytest.raises(UiBuildError, match="bun install"):
        ensure_ui_build(_ui(tmp_path / "x", built=False, modules=False), echo=lambda _line: None)


@pytest.mark.skipif(sys.platform == "win32", reason="a shell script stands in for bun")
def test_an_install_stopped_halfway_is_run_again_at_the_next_start(tmp_path: Path, monkeypatch) -> None:
    """Stopped by Ctrl+C during the first `bun install`, the app found a node_modules folder, skipped the install and
    ended with "astro: command not found" at every start (2026-12-29, on a computer with a slow disk)."""
    ui = _ui(tmp_path, built=False, modules=False)
    monkeypatch.setattr("just_dna_lite.ui_build.find_bun", lambda: Path("/fake/bun"))
    calls: list[str] = []
    stop = True

    def bun(argv: list[str], cwd: Path, **_: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(argv[1])
        if argv[1] == "install":
            (ui / "node_modules").mkdir(exist_ok=True)
            if stop:
                raise KeyboardInterrupt
        else:
            (ui / "dist").mkdir(exist_ok=True)
            (ui / "dist" / "index.html").write_text("built")
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr("just_dna_lite.ui_build.subprocess.run", bun)
    with pytest.raises(KeyboardInterrupt):
        ensure_ui_build(ui)
    stop = False
    ensure_ui_build(ui)
    assert calls == ["install", "install", "run"]
    assert not install_is_stale(ui), "a finished install is not run again"


def test_a_build_script_that_calls_bun_by_name_finds_the_one_in_use(tmp_path: Path, monkeypatch) -> None:
    """The Intel Mac installer build, 2026-12-28: bun was fetched, no other was on the PATH, and `bun run build` runs a
    script that starts with `bun scripts/...`. Really run, on a PATH that holds no bun."""
    fake = tmp_path / "fetched" / "bun"
    fake.parent.mkdir()
    fake.write_text('#!/bin/sh\ncase "$1" in\n  install) mkdir -p node_modules ;;\n  run) exec sh -c "bun by-name" ;;\n'
                    '  by-name) mkdir -p dist && echo ok > dist/index.html ;;\nesac\n', encoding="utf-8")
    fake.chmod(0o755)
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("sh", "mkdir"):
        (tools / name).symlink_to(shutil.which(name))
    monkeypatch.setenv("PATH", str(tools))
    monkeypatch.setattr(ui_build, "find_bun", lambda: fake)
    ui = _ui(tmp_path / "w", built=False, modules=False)
    assert ensure_ui_build(ui, echo=lambda _line: None) == ui / "dist"
    assert (ui / "dist" / "index.html").read_text(encoding="utf-8").strip() == "ok"


def _bun_archive(monkeypatch, content: bytes, published: bytes | None = None) -> list[str]:
    """This computer's bun download answered with a zip holding *content*, its published checksum that of *published*
    (the same zip unless given). Returns the addresses asked for."""
    name = "bun.exe" if sys.platform == "win32" else "bun"
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as bundle:
        bundle.writestr(f"bun-here/{name}", content)
    data = packed.getvalue()
    asked: list[str] = []
    monkeypatch.setattr(ui_build, "_download", lambda url: asked.append(url) or data)
    monkeypatch.setattr(ui_build.platform, "machine", lambda: "x86_64")
    monkeypatch.setitem(ui_build.BUN_DOWNLOADS, (sys.platform, "x64"),
                        ("bun-here", hashlib.sha256(published or data).hexdigest()))
    return asked


def test_bun_is_fetched_once_when_the_computer_has_none(tmp_path: Path, monkeypatch) -> None:
    asked = _bun_archive(monkeypatch, b"the program")
    ui = _ui(tmp_path, built=False)
    said: list[str] = []
    bun = ui_build.fetch_bun(ui, said.append)
    assert bun.read_bytes() == b"the program" and bun.is_relative_to(ui / ".bun")
    assert sys.platform == "win32" or os.access(bun, os.X_OK)
    assert len(said) == 1 and "fetching bun" in said[0]
    assert ui_build.fetch_bun(ui, said.append) == bun
    assert len(asked) == 1 and ui_build.BUN_VERSION in asked[0]
    assert [p.name for p in bun.parent.iterdir()] == [bun.name]                 # no half-written file left


def test_a_download_that_is_not_what_bun_published_is_never_kept(tmp_path: Path, monkeypatch) -> None:
    _bun_archive(monkeypatch, b"something else", published=b"what bun published")
    ui = _ui(tmp_path, built=False)
    with pytest.raises(UiBuildError, match="checksum"):
        ui_build.fetch_bun(ui, lambda _line: None)
    assert not (ui / ".bun").exists()


def test_a_computer_bun_has_no_build_for_is_told_so(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ui_build.platform, "machine", lambda: "riscv64")
    with pytest.raises(UiBuildError, match="riscv64"):
        ui_build.fetch_bun(_ui(tmp_path, built=False), lambda _line: None)


def test_a_bun_the_computer_refuses_to_run_ends_in_a_sentence(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ui_build, "find_bun", lambda: tmp_path / "bun")

    def refused(argv: list[str], cwd: Path, check: bool, env: dict[str, str]) -> None:
        raise PermissionError("blocked by the administrator")

    monkeypatch.setattr(ui_build.subprocess, "run", refused)
    with pytest.raises(UiBuildError, match="blocked by the administrator"):
        ensure_ui_build(_ui(tmp_path, built=False), echo=lambda _line: None)
