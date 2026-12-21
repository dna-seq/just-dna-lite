"""`uv run start-next` builds the new UI itself and names what is missing (Anton, 2026-12-21: "uv should do it for
me and tell me if something is missing")."""

from __future__ import annotations

import os
import sys
from pathlib import Path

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


def test_a_stale_build_without_bun_names_the_install_command(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(ui_build, "find_bun", lambda: None)
    with pytest.raises(UiBuildError) as raised:
        ensure_ui_build(_ui(tmp_path, built=False), echo=lambda _line: None)
    message = str(raised.value)
    assert "bun" in message and "uv run start-next" in message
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

    def run(argv: list[str], cwd: Path, check: bool) -> Done:
        calls.append(argv[1:])
        if argv[1:] == ["run", "build"]:
            (cwd / "dist").mkdir(exist_ok=True)
            (cwd / "dist" / "index.html").write_text("ok", encoding="utf-8")
        return Done(0)

    monkeypatch.setattr(ui_build.subprocess, "run", run)
    ui = _ui(tmp_path / "w", built=False, modules=False)
    assert ensure_ui_build(ui, echo=lambda _line: None) == ui / "dist"
    assert calls == [["install"], ["run", "build"]]

    monkeypatch.setattr(ui_build.subprocess, "run", lambda argv, cwd, check: Done(1))
    with pytest.raises(UiBuildError, match="bun install"):
        ensure_ui_build(_ui(tmp_path / "x", built=False, modules=False), echo=lambda _line: None)
