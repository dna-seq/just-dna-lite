"""The Mac app keeps the user's data outside its bundle (#53), by `macos/keep_data.sh` at every launch.

Replacing JustDNALite.app deleted the genomes, reports and settings it held in `Contents/Resources/app`. The script
moves `data` and `.env` to the support folder and links them back; these run it on a fake bundle with bash.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "macos" / "keep_data.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def keep(app: Path, support: Path) -> None:
    subprocess.run(["bash", str(SCRIPT), str(app), str(support)], check=True)


def an_installed_app(root: Path) -> Path:
    app = root / "JustDNALite.app" / "Contents" / "Resources" / "app"
    (app / "data" / "output" / "users" / "me" / "s1").mkdir(parents=True)
    (app / "data" / "output" / "users" / "me" / "s1" / "report.html").write_text("my report")
    (app / ".env").write_text("REGISTRY_TOKEN_SET=1\n")
    return app


def test_data_moves_out_of_the_app_and_is_reached_through_it(tmp_path: Path) -> None:
    app, support = an_installed_app(tmp_path), tmp_path / "support"
    keep(app, support)
    assert (app / "data").is_symlink() and (app / ".env").is_symlink()
    assert (support / "data" / "output" / "users" / "me" / "s1" / "report.html").read_text() == "my report"
    assert (app / "data" / "output" / "users" / "me" / "s1" / "report.html").read_text() == "my report"
    (app / ".env").write_text("A=2\n")
    assert (support / ".env").read_text() == "A=2\n"


def test_a_second_launch_changes_nothing(tmp_path: Path) -> None:
    app, support = an_installed_app(tmp_path), tmp_path / "support"
    keep(app, support)
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    keep(app, support)
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before


def test_a_replaced_app_finds_the_data_kept_outside(tmp_path: Path) -> None:
    app, support = an_installed_app(tmp_path), tmp_path / "support"
    keep(app, support)
    shutil.rmtree(tmp_path / "JustDNALite.app")
    fresh = tmp_path / "JustDNALite.app" / "Contents" / "Resources" / "app"
    fresh.mkdir(parents=True)
    keep(fresh, support)
    assert (fresh / "data" / "output" / "users" / "me" / "s1" / "report.html").read_text() == "my report"
    assert (fresh / ".env").read_text() == "REGISTRY_TOKEN_SET=1\n"


def test_a_fresh_install_with_no_data_anywhere_gets_an_empty_data_folder(tmp_path: Path) -> None:
    app, support = tmp_path / "app", tmp_path / "support"
    app.mkdir()
    keep(app, support)
    assert (app / "data").is_symlink() and (support / "data").is_dir()
    assert not any((support / "data").iterdir())
    assert (app / ".env").is_symlink() and not (app / ".env").exists()


def test_data_in_the_app_while_the_support_folder_holds_some_is_set_aside_never_merged(tmp_path: Path) -> None:
    app, support = an_installed_app(tmp_path), tmp_path / "support"
    (support / "data" / "output").mkdir(parents=True)
    (support / "data" / "output" / "kept.txt").write_text("kept")
    keep(app, support)
    assert (app / "data" / "output" / "kept.txt").read_text() == "kept"
    aside = [p for p in support.iterdir() if p.name.startswith("data.from-app-")]
    assert len(aside) == 1
    assert (aside[0] / "output" / "users" / "me" / "s1" / "report.html").read_text() == "my report"


def test_nothing_writes_env_by_replacing_the_file() -> None:
    """On a Mac `.env` is a link into the support folder; a writer that replaces the file (python-dotenv's
    `set_key`, a temp file renamed over it) turns the link into a plain file inside the app, and the next app
    replacement loses that setting (the pm, 2026-12-25, reading b88e53d). Settings are written through the link."""
    root = Path(__file__).resolve().parents[1]
    sources = [p for d in ("src", "webui/src", "just-dna-pipelines/src") for p in (root / d).rglob("*.py")]
    assert sources
    offenders = [str(p.relative_to(root)) for p in sources if "set_key(" in p.read_text(encoding="utf-8")]
    assert offenders == []
