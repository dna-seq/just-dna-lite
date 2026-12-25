"""`pipelines ancestry run` and `pipelines kinship pairs` are Dagster runs, as the same analyses are in the app.

Anton, 2026-12-25: every analysis is a run a person can open. The estimator and the file reading are the real ones, on
simulated people (`test_api_kinship`); the ancestry models need a whole genome and are replaced.
"""

from __future__ import annotations

from pathlib import Path

import polars as pl
import pytest
from dagster import DagsterInstance, DagsterRunStatus
from typer.testing import CliRunner

from just_dna_pipelines import kinship
from just_dna_pipelines.ancestry import compute
from just_dna_pipelines.ancestry.compute import Outcome
from just_dna_pipelines.annotation import kinship_assets, restoration
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.cli import app
from just_dna_pipelines.kinship import pair_cache_path

from test_api_kinship import PEOPLE


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, folder in (("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"), ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
                         ("JUST_DNA_PIPELINES_INPUT_DIR", "input"), ("JUST_DNA_PIPELINES_CACHE_DIR", "cache"),
                         ("DAGSTER_HOME", "dagster")):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("COLUMNS", "250")
    monkeypatch.setattr(restoration, "MIN_WGS_SITES", 2_000)
    chromosomes = [str(c) for c in range(1, 23)]
    no_hard_regions = pl.DataFrame({"chrom": chromosomes, "region_start": [-10] * 22, "region_end": [-5] * 22},
                                   schema={"chrom": pl.String, "region_start": pl.Int64, "region_end": pl.Int64})
    monkeypatch.setattr(kinship, "load_hard_regions", lambda: (no_hard_regions, "none"))
    monkeypatch.setattr(compute, "RUNNERS", {model_id: lambda folder, intervals: Outcome("computed", result={"ranked": [
        {"label": "EUR", "name": "European", "probability": 0.97}], "broad_group": "European", "distance": None})
        for model_id in compute.RUNNERS})
    ensure_dagster_home()
    return tmp_path


def _people(root: Path, **who: str) -> list[str]:
    for name, person in who.items():
        PEOPLE.write(root / name, person)
    return [str(root / name) for name in who]


def _runs() -> list[tuple[str, str, str, str]]:
    with DagsterInstance.get() as instance:
        return [(r.job_name, r.tags["dagster/partition"], r.tags["source"], r.status.value) for r in instance.get_runs()]


def test_ancestry_run_is_the_app_s_dagster_run_and_prints_its_answer(home: Path) -> None:
    [dad] = _people(home / "output" / "alice", dad="father")
    result = CliRunner().invoke(app, ["ancestry", "run", dad, "-m", "superpopulation"])
    assert result.exit_code == 0, result.output
    assert _runs() == [("compute_ancestry_job", "alice/dad", "cli", "SUCCESS")]
    with DagsterInstance.get() as instance:
        assert f"/runs/{instance.get_runs()[0].run_id}" in result.output
    assert "European" in result.output and "0.970" in result.output
    assert (Path(dad) / "ancestry.json").is_file()


def test_kinship_pairs_is_one_run_for_the_group_and_prints_the_names_given(home: Path) -> None:
    folders = _people(home / "output" / "alice", kid="child", dad="father", mum="mother")
    result = CliRunner().invoke(app, ["kinship", "pairs", *folders, "-l", "Kid", "-l", "Dad", "-l", "Mum"])
    assert result.exit_code == 0, result.output
    assert _runs() == [("estimate_kinship_job", "alice/dad+kid+mum", "cli", "SUCCESS")]
    rows = {tuple(cell.strip() for cell in line.split("│")[1:3]): line for line in result.output.splitlines() if "│" in line}
    assert {("Kid", "Dad"), ("Kid", "Mum"), ("Dad", "Mum")} <= set(rows)
    assert "parent and child" in rows["Kid", "Dad"] and "unrelated" in rows["Dad", "Mum"]
    assert pair_cache_path(Path(folders[0]), Path(folders[1])).is_file()


def test_pairs_read_inside_a_kit_s_regions_are_in_the_run_s_log_and_stored_nowhere(home: Path) -> None:
    folders = _people(home / "output" / "alice", kid="child", dad="father")
    kit = home / "kit.bed"
    kit.write_text("".join(f"chr{c}\t0\t9000000\n" for c in range(1, 23)), encoding="utf-8")
    result = CliRunner().invoke(app, ["kinship", "pairs", *folders, "--regions", str(kit)])
    assert result.exit_code == 0, result.output
    assert not pair_cache_path(Path(folders[0]), Path(folders[1])).exists()
    with DagsterInstance.get() as instance:
        [run] = instance.get_runs()
        assert run.run_config["ops"]["user_kinship_estimates"]["config"]["regions"] == str(kit)
        log = [entry.user_message for entry in instance.all_logs(run.run_id)]
    assert any(line.startswith("kid and dad: parent and child, kinship 0.2") for line in log), log


@pytest.mark.parametrize("command", [["ancestry", "run", "-m", "superpopulation"], ["kinship", "pairs"]], ids=["ancestry", "kinship"])
def test_a_folder_elsewhere_is_computed_without_a_run_and_becomes_no_sample(home: Path, command: list[str]) -> None:
    folders = _people(home / "copies", kid="child", dad="father")
    result = CliRunner().invoke(app, [*command, *(folders if command[0] == "kinship" else folders[:1])])
    assert result.exit_code == 0, result.output
    assert "Dagster keeps no run" in result.output
    assert _runs() == []
    with DagsterInstance.get() as instance:
        assert instance.get_dynamic_partitions(user_vcf_partitions.name) == []


def test_a_run_that_fails_ends_the_command_with_what_was_raised(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("the genome could not be read: truncated")

    monkeypatch.setattr(kinship_assets, "cohort_kinship", broken)
    result = CliRunner().invoke(app, ["kinship", "pairs", *_people(home / "output" / "alice", kid="child", dad="father")])
    assert result.exit_code == 1
    assert "the genome could not be read: truncated" in result.output
    with DagsterInstance.get() as instance:
        assert [r.status for r in instance.get_runs()] == [DagsterRunStatus.FAILURE]


@pytest.mark.parametrize(("arguments", "said"), [
    (["-m", "nobody"], "Unknown ancestry model"), ([], "holds no normalized genome")])
def test_ancestry_says_what_is_wrong_before_any_run(home: Path, arguments: list[str], said: str) -> None:
    (home / "output" / "alice" / "empty").mkdir(parents=True)
    result = CliRunner().invoke(app, ["ancestry", "run", str(home / "output" / "alice" / "empty"), *arguments])
    assert result.exit_code == 2 and said in " ".join(result.output.replace("│", " ").split()), result.output
    assert _runs() == []
