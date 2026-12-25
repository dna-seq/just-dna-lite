"""Samples annotated with different module versions are brought to one version before they are compared, from the
command line too, and a comparison that is stopped ends its Dagster run (Anton, 2026-12-25)."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from dagster import DagsterInstance, DagsterRunStatus
from typer.testing import CliRunner

from just_dna_pipelines import cli
from just_dna_pipelines.annotation import compare_assets
from just_dna_pipelines.annotation.annotation_runner import AnnotationOutcome, AnnotationRequest
from just_dna_pipelines.annotation.compare_update import installed_module
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.hf_modules import AnnotationManifest, ModuleInfo, ModuleOutputMapping
from just_dna_pipelines.lite_mcp import jobs, server, version_settling


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, folder in (("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"), ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
                         ("JUST_DNA_PIPELINES_INPUT_DIR", "input"), ("DAGSTER_HOME", "dagster")):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "false")
    return tmp_path


def _info(name: str, version: str) -> ModuleInfo:
    return ModuleInfo(name=name, repo_id="r", path="p", manifest_version=version, manifest_digest=f"sha256:{version}")


def _sample(folder: Path, version: str) -> Path:
    (folder / "modules").mkdir(parents=True)
    (folder / "modules" / "manifest.json").write_text(AnnotationManifest(
        user_name="u", sample_name=folder.name, source_vcf="x.vcf",
        modules=[ModuleOutputMapping(module="m", version=version, digest=f"sha256:{version}")]).model_dump_json())
    return folder


def test_a_bare_name_is_the_one_store_module_of_that_name() -> None:
    infos = {k: _info(k, "1.0.0") for k in ("ours__cancer", "ours__skin", "theirs__skin", "ours__breast_cancer", "local")}
    assert {n: installed_module(n, infos) for n in ("cancer", "local", "ours__skin", "skin", "gone")} == {
        "cancer": "ours__cancer", "local": "local", "ours__skin": "ours__skin",
        "skin": None,           # two namespaces have one, and nothing says which
        "gone": None}


@pytest.mark.parametrize(("where", "flags", "updated"), [
    ("app", [], True), ("elsewhere", [], False), ("app", ["--allow-mismatch"], False)])
def test_the_command_line_brings_samples_up_to_date_and_never_refuses(
        home: Path, monkeypatch: pytest.MonkeyPatch, where: str, flags: list[str], updated: bool) -> None:
    infos = {"m": _info("m", "1.1.0")}
    monkeypatch.setattr(cli, "MODULE_INFOS", infos)
    monkeypatch.setattr(version_settling, "MODULE_INFOS", infos)
    ran: list[tuple[str, list[str]]] = []

    def request(sample_id: str, user: str, modules: list[str], **settings: object) -> AnnotationRequest:
        name, sample = sample_id.split("/")
        return AnnotationRequest(vcf_path=home / f"{sample}.vcf", user_name=name, sample_name=sample, modules=modules)

    def run(asked: AnnotationRequest, instance: DagsterInstance, defs: object, run_id: str) -> AnnotationOutcome:
        ran.append((asked.partition_key, asked.modules))
        return AnnotationOutcome(run_id=run_id, success=True, job_name="j", partition_key=asked.partition_key,
                                 normalized_reused=True, sample_output_dir="", modules_dir="", started_at="", finished_at="")

    monkeypatch.setattr(version_settling, "annotation_request", request)
    monkeypatch.setattr(version_settling, "run_annotation", run)
    written: list[list[str]] = []
    monkeypatch.setattr(cli, "write_comparison",
                        lambda samples, labels, target, pgs_ids: written.append(labels) or target / "c.html")
    root = home / ("output" if where == "app" else "copies") / "alice"
    folders = [str(_sample(root / "s1", "1.0.0")), str(_sample(root / "s2", "1.1.0"))]
    result = CliRunner().invoke(cli.app, ["compare-report", *folders, *flags])
    assert result.exit_code == 0, result.output
    assert ran == ([("alice/s1", ["m"])] if updated else [])
    assert written == [["s1", "s2"]]
    said = " ".join(result.output.split())
    assert ("m 1.0.0 → 1.1.0" in said) == updated
    assert ("compared as it is: its folder is not one of this app's samples" in said) == (where == "elsewhere")


def test_stopping_a_comparison_ends_its_dagster_run(home: Path) -> None:
    record = jobs.new_comparison_job(["alice/s1", "alice/s2"], jobs.ComparisonRequest(
        sample_dirs=["a", "b"], labels=["A", "B"], out_dir=str(home / "out"), user="alice"))
    run_id = str(uuid.uuid4())
    with DagsterInstance.get() as instance:
        instance.create_run_for_job(
            defs.resolve_job_def(compare_assets.COMPARISON_JOB), run_id=run_id, status=DagsterRunStatus.STARTED,
            run_config=compare_assets.comparison_run_config(["a", "b"], ["A", "B"], str(home / "out"), "alice"))
    jobs.save_job(record.model_copy(update={"status": "running", "run_id": run_id, "pid": 2**22 + 1}))
    # The worker is gone, so the job reads as failed unless it is one this process can see: keep it alive for the test.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(server.jobs, "reconcile", lambda job: job)
        server.cancel_job(record.job_id)
    assert jobs.read_job(record.job_id).status == "canceled"
    with DagsterInstance.get() as instance:
        assert instance.get_run_by_id(run_id).status == DagsterRunStatus.CANCELED
