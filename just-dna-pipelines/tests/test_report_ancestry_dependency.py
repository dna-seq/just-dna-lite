"""A report cannot be written without its ancestry having been asked for (Anton, 2026-12-28)."""

import json
from pathlib import Path

import pytest
from dagster import AssetKey, DagsterInstance, build_asset_context, materialize

from just_dna_pipelines.ancestry.results import ModelRecord
from just_dna_pipelines.annotation import ancestry_assets
from just_dna_pipelines.annotation.ancestry_assets import ANCESTRY_JOB, bring_ancestry_up_to_date, user_ancestry
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.io_managers import user_asset_io_manager
from just_dna_pipelines.annotation.run_progress import SHORTFALL_KEY
from just_dna_pipelines.sample_ancestry import NORMALIZED_PARQUET_NAME

REPORT, ANCESTRY, COMPARISON = AssetKey("user_longevity_report"), AssetKey("user_ancestry"), AssetKey("user_comparison_report")


def _selected(job_name: str) -> set[AssetKey]:
    return set(defs.resolve_job_def(job_name).asset_layer.executable_asset_keys)


def test_the_reports_depend_on_the_ancestry() -> None:
    parents = {spec.key: {dep.asset_key for dep in spec.deps} for spec in defs.resolve_all_asset_specs()}
    assert ANCESTRY in parents[REPORT]
    assert ANCESTRY in parents[COMPARISON]


def test_every_job_that_writes_a_report_computes_the_ancestry() -> None:
    jobs = {job.name: _selected(job.name) for job in defs.resolve_all_job_defs() if not job.name.startswith("__")}
    writes_report = {name for name, keys in jobs.items() if REPORT in keys}
    assert {"annotate_and_report_job", "annotate_modules_and_report_job", "annotate_all_job"} <= writes_report
    assert {name for name in writes_report if ANCESTRY not in jobs[name]} == set()


def _crash(*args: object, **kwargs: object) -> list[ModelRecord]:
    raise ValueError("a model broke")


@pytest.fixture
def instance() -> DagsterInstance:
    made = DagsterInstance.ephemeral()
    made.add_dynamic_partitions(user_vcf_partitions.name, ["alice/dad"])
    return made


def test_a_broken_model_does_not_take_the_report_away(
    instance: DagsterInstance, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ancestry_assets, "run_models", _crash)
    monkeypatch.setenv("JUST_DNA_PIPELINES_OUTPUT_DIR", str(tmp_path))
    result = materialize([user_ancestry], instance=instance, partition_key="alice/dad", selection=[user_ancestry],
                         resources={"user_asset_io_manager": user_asset_io_manager})
    assert result.success
    metadata = result.asset_materializations_for_node("user_ancestry")[0].metadata
    assert "a model broke" in metadata[SHORTFALL_KEY].value


def test_asked_for_ancestry_alone_a_broken_model_fails_the_run(
    instance: DagsterInstance, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ancestry_assets, "run_models", _crash)
    monkeypatch.setenv("JUST_DNA_PIPELINES_OUTPUT_DIR", str(tmp_path))
    result = defs.resolve_job_def(ANCESTRY_JOB).execute_in_process(
        instance=instance, partition_key="alice/dad", raise_on_error=False)
    assert not result.success


def test_a_comparison_asks_for_each_samples_ancestry_with_its_own_species(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[str, object]] = []

    def record(sample_dir: Path, *, species: object, fetch_missing: bool) -> list[ModelRecord]:
        asked.append((sample_dir.name, species))
        if sample_dir.name == "broken":
            raise ValueError("a model broke")
        return []

    monkeypatch.setattr(ancestry_assets, "run_models", record)
    species = {"dad": "Homo sapiens", "broken": "Homo sapiens", "rex": "Canis lupus familiaris"}
    for name, text in species.items():
        (tmp_path / name / "modules").mkdir(parents=True)
        (tmp_path / name / NORMALIZED_PARQUET_NAME).touch()
        (tmp_path / name / "modules" / "manifest.json").write_text(json.dumps({"species": text}), encoding="utf-8")
    (tmp_path / "never_normalized").mkdir()

    bring_ancestry_up_to_date([tmp_path / n for n in (*species, "never_normalized")], build_asset_context().log)

    assert asked == list(species.items())
