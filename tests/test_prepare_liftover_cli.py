"""`pipelines prepare-liftover`: the command a refused GRCh37 file is told to run exists, and `--check` fetches
nothing. The fetching itself is tested in `just-dna-pipelines/tests/test_liftover.py` against a local server."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.main import get_command
from typer.testing import CliRunner

from just_dna_lite.cli import app as pipelines_app
from just_dna_pipelines.annotation.normalization import PREPARE_LIFTOVER_COMMAND


def test_the_command_a_refused_file_names_is_a_pipelines_command() -> None:
    words = PREPARE_LIFTOVER_COMMAND.split()
    assert words[:3] == ["uv", "run", "pipelines"] and len(words) == 4
    assert words[3] in get_command(pipelines_app).commands


def test_check_reports_what_is_missing_and_fetches_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cache, store = tmp_path / "cache", tmp_path / "store"
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(cache))
    monkeypatch.setenv("JUST_VCF_REFERENCE_DIR", str(store))
    monkeypatch.delenv("JUST_VCF_CACHE_DIR", raising=False)
    result = CliRunner().invoke(pipelines_app, ["prepare-liftover", "--check"])
    assert result.exit_code == 1, result.output
    assert result.output.count("missing:") == 2
    # The console wraps at its own width, and the paths before these words are as long as the temp folder makes them.
    assert "GRCh37 or GRCh38" in " ".join(result.output.split())
    assert not store.exists() and not (cache / "liftover").exists()


@pytest.mark.parametrize("value", ["GRCh37", "hg19=/dev/null", "GRCh37=/no/such/file.fa"])
def test_a_malformed_fasta_option_is_refused_before_anything_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("JUST_VCF_REFERENCE_DIR", str(tmp_path / "store"))
    result = CliRunner().invoke(pipelines_app, ["prepare-liftover", "--fasta", value])
    assert result.exit_code == 2, result.output
    assert not (tmp_path / "store").exists()


def test_a_species_lift_is_checked_in_its_own_folder_and_an_unlisted_species_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`--species dog`: the dog's lift to its analysis build, kept apart from the human store."""
    cache, store = tmp_path / "cache", tmp_path / "store"
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(cache))
    monkeypatch.setenv("JUST_VCF_REFERENCE_DIR", str(store))
    checked = CliRunner().invoke(pipelines_app, ["prepare-liftover", "--species", "dog", "--check"])
    assert checked.exit_code == 1, checked.output
    assert checked.output.count("missing:") == 2 and "CanFam3.1 or ROS_Cfam_1.0" in checked.output.replace("\n", " ")
    assert "canis_lupus_familiaris" in checked.output.replace("\n", "")
    assert not store.exists() and not (cache / "liftover").exists()         # asked, fetched nothing
    for unlisted in ("mouse", "Homo sapiens", "unicorn"):
        refused = CliRunner().invoke(pipelines_app, ["prepare-liftover", "--species", unlisted, "--check"])
        assert refused.exit_code == 2 and "dog" in refused.output, refused.output
    bad = CliRunner().invoke(pipelines_app, ["prepare-liftover", "--species", "dog", "--fasta", "GRCh37=/dev/null"])
    assert bad.exit_code == 2 and "CanFam3.1" in bad.output
