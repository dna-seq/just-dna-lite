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
from just_dna_pipelines.annotation.compare_update import installed_module, plan_updates
from just_dna_pipelines.annotation.definitions import defs
from just_dna_pipelines.annotation.hf_modules import AnnotationManifest, ModuleInfo, ModuleOutputMapping
from just_dna_pipelines.annotation.run_progress import StepStats, report_progress
from just_dna_pipelines.lite_mcp import compare_worker, jobs, server, version_settling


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


@pytest.mark.parametrize(("versions", "redone"), [(("1.0.0", "1.0.0"), [0, 1]), (("1.1.0", "1.1.0"), []), (("1.0.0", "1.1.0"), [0])])
def test_people_who_agree_on_an_older_version_are_annotated_again_too(tmp_path: Path, versions: tuple[str, str], redone: list[int]) -> None:
    """The comparison takes its texts from the installed module, so results of an older one may not stand beside them."""
    folders = [_sample(tmp_path / f"s{i}", version) for i, version in enumerate(versions)]
    plan = plan_updates(folders, {"m": _info("m", "1.1.0")})
    assert sorted(plan.updates) == redone and not plan.blocked
    assert all(plan.updates[i].modules == ["m"] and plan.updates[i].changes == ["m 1.0.0 → 1.1.0"] for i in redone)


def test_an_older_result_whose_module_is_gone_is_left_as_it_is(tmp_path: Path) -> None:
    plan = plan_updates([_sample(tmp_path / name, "1.0.0") for name in ("s1", "s2")], {})
    assert not plan                                     # nothing newer is installed that its texts could come from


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


def test_a_comparison_says_whom_it_annotates_how_far_that_has_come_and_what_it_did(
        home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Anton, 2026-12-26: "give some stats on dagster in analysis runs so the user will not have to open it"."""
    monkeypatch.setattr(version_settling, "MODULE_INFOS", {"m": _info("m", "1.1.0")})
    monkeypatch.setattr(version_settling, "annotation_request", lambda sample_id, user, modules, **_: AnnotationRequest(
        vcf_path=home / "x.vcf", user_name=user, sample_name=sample_id.split("/")[1], modules=modules))
    names = ["mom", "dad", "aunt"]
    folders = [_sample(home / "output" / "alice" / name, version) for name, version in zip(names, ("1.0.0", "1.0.0", "1.1.0"))]
    record = jobs.new_comparison_job([f"alice/{n}" for n in names], jobs.ComparisonRequest(
        sample_dirs=[str(f) for f in folders], labels=names, out_dir=str(home / "out"), user="alice"))
    record.status = "running"
    for sample in record.samples:
        sample.status = "running"
    seen: list[tuple[str | None, list[jobs.Progress | None]]] = []

    def run(asked: AnnotationRequest, instance: DagsterInstance, defs: object, run_id: str) -> AnnotationOutcome:
        report_progress(4, 13, "modules", "Longevity Map")
        now = jobs.read_job(record.job_id)
        seen.append((now.step, [s.progress for s in now.samples]))
        return AnnotationOutcome(run_id=run_id, success=True, job_name="j", partition_key=asked.partition_key, normalized_reused=True,
                                 sample_output_dir="", modules_dir="", started_at="", finished_at="", modules_read=12, modules_asked=13,
                                 total_variants_annotated=4398, steps=[StepStats(name="user_hf_module_annotations", seconds=51, peak_memory_mb=2560)])

    monkeypatch.setattr(version_settling, "run_annotation", run)
    assert compare_worker.update_samples(record, DagsterInstance.ephemeral()) is None
    at = jobs.Progress(done=4, total=13, unit="modules", doing="Longevity Map")
    assert seen == [("Annotating mom first (1 of 2 people)", [at, None, None]),
                    ("Annotating dad first (2 of 2 people)", [None, at, None])]          # the first one's is over
    view = server._view(jobs.read_job(record.job_id), instance=DagsterInstance.ephemeral())
    assert [(s.get("modules_read"), s.get("modules_asked"), s.get("variants_annotated")) for s in view.samples] == [
        (12, 13, 4398), (12, 13, 4398), (None, None, None)]
    assert [[step["seconds"] for step in s["steps"]] for s in view.samples] == [[51], [51], []]
