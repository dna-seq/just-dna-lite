"""An analysis skips normalization when the sample's normalized parquet is current.

A real ``normalize_vcf_job`` runs here on the small test VCF, so "current" is decided by the Dagster
materialization metadata and parquet footer that every analysis reads, not by a stub.
"""

import shutil
from pathlib import Path

import pytest
from dagster import AssetMaterialization, DagsterInstance, MetadataValue

from just_dna_pipelines.annotation.annotation_runner import REUSE_NORMALIZED_JOB, normalized_parquet_is_current
from just_dna_pipelines.annotation.assets import NORMALIZATION_VERSION
from just_dna_pipelines.module_config import _load_config
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.runtime import load_env

SMALL_VCF = Path(__file__).resolve().parents[1] / "data" / "input" / "tests" / "antku_small.vcf"
USER = "reusetest"
SAMPLE = "antku_small"
PARTITION = f"{USER}/{SAMPLE}"


@pytest.fixture
def instance(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> DagsterInstance:
    load_env()
    monkeypatch.setenv("JUST_DNA_PIPELINES_OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.setenv("JUST_DNA_PIPELINES_INPUT_DIR", str(tmp_path / "input"))
    return DagsterInstance.ephemeral()


def _normalize(instance: DagsterInstance, tmp_path: Path) -> Path:
    vcf = tmp_path / "input" / USER / SMALL_VCF.name
    vcf.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(SMALL_VCF, vcf)
    job = defs.resolve_job_def("normalize_vcf_job")
    instance.add_dynamic_partitions(job.partitions_def.name, [PARTITION])
    result = job.execute_in_process(
        run_config={
            "ops": {
                "user_vcf_normalized": {
                    "config": {"vcf_path": str(vcf), "user_name": USER, "sample_name": SAMPLE}
                }
            }
        },
        instance=instance,
        partition_key=PARTITION,
    )
    assert result.success
    return tmp_path / "output" / PARTITION / "user_vcf_normalized.parquet"


def test_a_current_parquet_is_reused(instance: DagsterInstance, tmp_path: Path) -> None:
    normalized = tmp_path / "output" / PARTITION / "user_vcf_normalized.parquet"
    assert not normalized_parquet_is_current(instance, PARTITION, normalized)          # never read yet
    assert _normalize(instance, tmp_path) == normalized
    assert normalized_parquet_is_current(instance, PARTITION, normalized)


@pytest.mark.parametrize("damage", [b"", b"PAR1 truncated, no footer"], ids=["empty", "truncated"])
def test_a_damaged_parquet_is_normalized_again(
    instance: DagsterInstance, tmp_path: Path, damage: bytes
) -> None:
    normalized = _normalize(instance, tmp_path)
    normalized.write_bytes(damage)
    assert not normalized_parquet_is_current(instance, PARTITION, normalized)


@pytest.mark.parametrize("recorded", [None, NORMALIZATION_VERSION - 1], ids=["unrecorded", "older"])
def test_a_parquet_from_older_normalization_code_is_normalized_again(
    instance: DagsterInstance, tmp_path: Path, recorded: int | None
) -> None:
    """Same filters, older code: a split-VCF parquet from before version 2 holds wrong genotypes."""
    normalized = _normalize(instance, tmp_path)
    assert normalized_parquet_is_current(instance, PARTITION, normalized)
    metadata = {"quality_filters_hash": MetadataValue.text(_load_config().quality_filters.config_hash())}
    if recorded is not None:
        metadata["normalization_version"] = MetadataValue.int(recorded)
    instance.report_runless_asset_event(
        AssetMaterialization(asset_key="user_vcf_normalized", partition=PARTITION, metadata=metadata)
    )
    assert not normalized_parquet_is_current(instance, PARTITION, normalized)


def test_a_deleted_parquet_is_normalized_again(instance: DagsterInstance, tmp_path: Path) -> None:
    normalized = _normalize(instance, tmp_path)
    normalized.unlink()
    assert not normalized_parquet_is_current(instance, PARTITION, normalized)


def test_the_reuse_job_selects_no_normalization() -> None:
    job = defs.resolve_job_def(REUSE_NORMALIZED_JOB)
    selected = {key.to_user_string() for key in job.asset_layer.executable_asset_keys}
    assert "user_vcf_normalized" not in selected
    assert {"user_hf_module_annotations", "user_longevity_report"} <= selected
