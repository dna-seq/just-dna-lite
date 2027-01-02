"""The HTTP API (`just_dna_lite.api`): every route, against real files in a temporary installation.

The API is the MCP server's logic behind HTTP routes, so most tests hold a route's answer equal to
what the MCP's own function gives for the same state on disk, and the rest pin what only HTTP adds:
status codes, the public demo's refusals, the report files, and the event stream of a job.

The module in these tests is a vendored spec compiled at test time and probed the way discovery
probes a local module. One test starts a real worker process (for a sample that does not exist, so
it ends at once) and follows it through the event stream.
"""

from __future__ import annotations

import asyncio
import io
import gzip
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from collections.abc import Iterator
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import uvicorn
from dagster import AssetKey, AssetMaterialization, DagsterInstance, DagsterRunStatus, MetadataValue
import polars as pl
from just_prs.models import PRSBatchOutcome, PRSBatchResult
from fastmcp import Client
from fastmcp.exceptions import ToolError
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from fsspec.implementations.local import LocalFileSystem
from just_dna_compiler.compiler import compile_module
import typer
from typer.testing import CliRunner

from just_prs.prs_catalog import PRSCatalog
from just_dna_pipelines.lite_mcp import cohort_ops, cohort_prs, cohorts, examples, prs_catalog, sample_qc
from just_dna_lite.api import sample_files, table_filters
from just_dna_pipelines import input_formats
from just_dna_pipelines.annotation import utils as annotation_utils
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.module_config import QualityFilters
import just_vcf
from just_vcf.loaders import vcf as just_vcf_vcf_loader

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "just-dna-pipelines" / "tests"))
import chip_files  # noqa: E402 - the synthetic chip exports and their two-assembly reference
from just_dna_lite.api.app import UI_DIST_ENV, create_app, default_ui_dist, resolve_comparison_file, resolve_report_file
from just_dna_lite.api.cli import API_PORT_ENV, DEFAULT_API_PORT, resolve_api_port
from just_dna_lite.cli import app as pipelines_app
from just_dna_pipelines.annotation import builds, hf_modules, module_prs, report_logic, restoration
from just_dna_pipelines.annotation.deferred_rows import restore_rows
from just_dna_pipelines.annotation.report_logic import _build_variant, apply_directionality
from just_dna_pipelines.annotation.resources import list_default_sample_alias_map as resolve_alias_map
from just_dna_pipelines.annotation import resources
from just_dna_pipelines.annotation.resources import zenodo_record_id
from just_dna_pipelines.annotation.annotation_runner import sample_run_lock
from just_dna_pipelines.prs_files import PRS_CHECKPOINT_FILENAME, PRS_SCORES_DIRNAME, ScoreBasis
from just_dna_pipelines.annotation.assets import user_vcf_partitions
from just_dna_pipelines.annotation import compare_assets, prs_assets
from just_dna_pipelines.annotation.annotation_runner import AnnotationOutcome, AnnotationRequest
from just_dna_pipelines.lite_mcp.worker import SampleResolutionError
from just_dna_pipelines.lite_mcp import catalog, compare_worker, download_worker, jobs, prs_worker, server, version_settling
from just_dna_pipelines.lite_mcp import samples as samples_store
from just_dna_pipelines.lite_mcp import vcf_export_worker
from just_dna_pipelines import module_config, module_store
from just_dna_pipelines.module_config import MODULES_CONFIG, ModuleMetadata, get_immutable_config, get_registry_stores
from just_dna_pipelines import species as species_vocab
from just_dna_pipelines.annotation import annotation_runner, cli_annotate
from just_dna_pipelines.annotation.annotation_runner import AnnotationRequest, run_annotation
from just_dna_pipelines.lite_mcp import worker as annotation_worker
from just_dna_lite.api import demo
from just_dna_lite.api import store as store_api
from just_dna_lite.local_llm import MAX_PROMPT_CHARS

REPO_ROOT = Path(__file__).resolve().parent.parent
MODULE = "hfe_compound_het"
MODULE_SPEC = REPO_ROOT / "just-dna-pipelines" / "tests" / "fixtures" / "phenotypes" / MODULE
DOG_SPEC = REPO_ROOT / "just-dna-pipelines" / "tests" / "fixtures" / "species" / "canine_coat"
JOB_ID = "20260926T000000Z-deadbeef"
POLL_SECONDS = 0.05

EXPECTED_ROUTES = {
    ("GET", "/api/status"),
    ("GET", "/api/conversion-data"),
    ("POST", "/api/conversion-data"),
    ("GET", "/api/samples"),
    ("GET", "/api/samples/formats"),
    ("GET", "/api/species"),
    ("GET", "/api/samples/{user}/{sample}/species"),
    ("GET", "/api/samples/{user}/{sample}/reports"),
    ("GET", "/api/reports/{user}/{sample}/{name}"),
    ("GET", "/api/reports/{user}/{sample}/{name}/download"),
    ("GET", "/api/samples/{user}/{sample}/outputs"),
    ("GET", "/api/samples/{user}/{sample}/outputs/{name}"),
    ("GET", "/api/samples/{user}/{sample}/outputs/{name}/table"),
    ("POST", "/api/samples/{user}/{sample}/vcf-exports"),
    ("GET", "/api/samples/{user}/{sample}/input"),
    ("GET", "/api/samples/{user}/{sample}/input/filtered-out"),
    ("GET", "/api/modules"),
    ("POST", "/api/modules/install"),
    ("DELETE", "/api/modules/{name}"),
    ("GET", "/api/modules/{name}/download"),
    ("GET", "/api/prs/traits"),
    ("GET", "/api/users/{user}/cohorts/{cohort_id}/prs/summary"),
    ("GET", "/api/samples/{user}/{sample}/prs/summary"),
    ("GET", "/api/store/stores"),
    ("GET", "/api/store/missing-defaults"),
    ("GET", "/api/store/modules"),
    ("GET", "/api/store/modules/{namespace}/{name}/versions"),
    ("POST", "/api/store/modules/{namespace}/{name}/install"),
    ("DELETE", "/api/store/modules/{namespace}/{name}"),
    ("POST", "/api/annotations"),
    ("GET", "/api/jobs"),
    ("GET", "/api/jobs/{job_id}"),
    ("GET", "/api/jobs/{job_id}/events"),
    ("POST", "/api/jobs/{job_id}/cancel"),
    ("POST", "/api/jobs/{job_id}/again"),
    ("POST", "/api/registry/stores/{key}/account"),
    ("POST", "/api/registry/stores/{key}/namespaces"),
    ("GET", "/api/registry/stores/{key}/published/{namespace}"),
    ("GET", "/api/registry/stores/{key}/published/{namespace}/{name}/versions"),
    ("PATCH", "/api/registry/stores/{key}/published/{namespace}/{name}/versions/{version}"),
    ("PUT", "/api/registry/stores/{key}/published/{namespace}/{name}/versions/{version}/logo"),
    ("GET", "/api/jobs/{job_id}/results"),
    ("GET", "/api/jobs/{job_id}/modules/{module}/validation"),
    ("GET", "/api/jobs/{job_id}/modules/{module}/rows"),
    ("GET", "/api/users/{user}/cohorts"),
    ("PUT", "/api/users/{user}/cohorts/current"),
    ("PUT", "/api/users/{user}/cohorts/current/name"),
    ("POST", "/api/users/{user}/cohorts/new"),
    ("POST", "/api/users/{user}/cohorts/restore"),
    ("POST", "/api/users/{user}/cohorts"),
    ("GET", "/api/users/{user}/cohorts/{cohort_id}"),
    ("PATCH", "/api/users/{user}/cohorts/{cohort_id}"),
    ("DELETE", "/api/users/{user}/cohorts/{cohort_id}"),
    ("DELETE", "/api/users/{user}/cohorts/{cohort_id}/prs"),
    ("DELETE", "/api/samples/{user}/{sample}/prs"),
    ("GET", "/api/users/{user}/example-cohorts"),
    ("POST", "/api/users/{user}/cohorts/from-example/{example_id}"),
    ("POST", "/api/users/{user}/downloads"),
    ("POST", "/api/users/{user}/zenodo-imports"),
    ("POST", "/api/users/{user}/samples"),
    ("POST", "/api/users/{user}/readings"),
    ("POST", "/api/users/{user}/readings/waiting"),
    ("DELETE", "/api/samples/{user}/{sample}"),
    ("GET", "/api/users/{user}/cohorts/{cohort_id}/prs"),
    ("POST", "/api/users/{user}/cohorts/{cohort_id}/prs"),
    ("GET", "/api/users/{user}/cohorts/{cohort_id}/prs/chart"),
    ("GET", "/api/samples/{user}/{sample}/prs"),
    ("GET", "/api/samples/{user}/{sample}/prs/chart"),
    ("GET", "/api/samples/{user}/{sample}/prs/{pgs_id}/question"),
    ("GET", "/api/samples/{user}/{sample}/prs/{pgs_id}/variants"),
    ("POST", "/api/samples/{user}/{sample}/prs"),
    ("GET", "/api/samples/{user}/{sample}/details"),
    ("GET", "/api/samples/{user}/{sample}/qc"),
    ("PATCH", "/api/samples/{user}/{sample}/details"),
    ("GET", "/api/prs/scores"),
    ("POST", "/api/users/{user}/comparisons"),
    ("GET", "/api/users/{user}/comparisons"),
    ("GET", "/api/users/{user}/comparisons/{name}"),
    # Prediction runs, local model settings, the store account and publishing, your own module
    # (tests/test_api_settings_and_runs.py).
    ("GET", "/api/predictions/models"),
    ("POST", "/api/samples/{user}/{sample}/predictions"),
    ("GET", "/api/settings/local-model"),
    ("PUT", "/api/settings/local-model"),
    ("POST", "/api/settings/local-model/test"),
    ("POST", "/api/explain-local"),
    ("GET", "/api/registry/stores"),
    ("PUT", "/api/registry/stores/{key}/token"),
    ("DELETE", "/api/registry/stores/{key}/token"),
    ("GET", "/api/registry/local-modules"),
    ("POST", "/api/registry/stores/{key}/check"),
    ("POST", "/api/registry/stores/{key}/publish"),
    ("POST", "/api/modules/uploads"),
    # Ancestry models (tests/test_api_ancestry.py).
    ("GET", "/api/ancestry/models"),
    ("GET", "/api/samples/{user}/{sample}/ancestry"),
    ("POST", "/api/samples/{user}/{sample}/ancestry"),
    ("GET", "/api/users/{user}/cohorts/{cohort_id}/ancestry"),
    ("POST", "/api/users/{user}/cohorts/{cohort_id}/ancestry"),
    # Relatedness and family labels (tests/test_api_kinship.py).
    ("GET", "/api/kinship/vocabulary"),
    ("GET", "/api/users/{user}/cohorts/{cohort_id}/kinship"),
    ("POST", "/api/users/{user}/cohorts/{cohort_id}/kinship"),
}


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty installation: its own input, output, interim and Dagster directories, not a public demo."""
    for name, folder in (
        ("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"),
        ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
        ("JUST_DNA_PIPELINES_INPUT_DIR", "input"),
        ("DAGSTER_HOME", "dagster"),
    ):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "false")
    monkeypatch.setattr(jobs, "create_normalize_job", jobs.new_normalize_job)   # an upload records its reading; nothing is spawned
    # Which way a score points is read from the published curation, a download that changes: a test states its own.
    monkeypatch.setattr(cohort_prs, "curated_directions", lambda ids: {})
    monkeypatch.setattr(cohort_prs, "score_trait_ids", lambda ids: {})       # so is a trait's heritability
    return tmp_path


@pytest.fixture
def client(home: Path) -> Iterator[TestClient]:
    with TestClient(create_app(poll_seconds=POLL_SECONDS, ui_dist=home / "no-ui-build")) as test_client:
        yield test_client


@pytest.fixture
def immutable(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same installation as a public demo (after `home`, which says it is not one)."""
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")


@pytest.fixture(scope="module")
def compiled_module(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("compiled") / MODULE
    out.mkdir()
    compile_module(MODULE_SPEC, out, resolve_with_ensembl=True, ensembl_cache=None)
    return out


@pytest.fixture
def module(compiled_module: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """The compiled module, known to discovery for one test."""
    info = hf_modules._probe_module_at_path(
        LocalFileSystem(), str(compiled_module), "file", MODULE, str(compiled_module), str(compiled_module)
    )
    assert info is not None
    monkeypatch.setitem(hf_modules.MODULE_INFOS, MODULE, info)
    return MODULE


def add_sample(home: Path, user: str, vcf_name: str, reports: tuple[str, ...] = ()) -> Path:
    """A VCF in a user's input directory and, for each name, a report in the sample's output directory."""
    vcf = home / "input" / user / vcf_name
    vcf.parent.mkdir(parents=True, exist_ok=True)
    vcf.write_text("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n", encoding="utf-8")
    reports_dir = home / "output" / user / vcf_name.removesuffix(".gz").removesuffix(".vcf") / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    for age, name in enumerate(reports):
        path = reports_dir / name
        path.write_text(f"<html><body>{user} {name} ünïcode</body></html>", encoding="utf-8")
        os.utime(path, (1_800_000_000 - age * 60, 1_800_000_000 - age * 60))  # the first name is the newest
    return reports_dir


def write_job(home: Path, status: str = "running", job_id: str = JOB_ID, created_at: str | None = None) -> jobs.JobRecord:
    record = jobs.JobRecord(
        job_id=job_id,
        status=status,
        request=jobs.JobRequest(samples=["test/s"], modules=["coronary"]),
        samples=[jobs.SampleRun(requested="test/s", status="running" if status in jobs.ACTIVE else "succeeded")],
        created_at=created_at or jobs.utc_now(),
        log_path=str(home / "interim" / "lite_mcp" / "jobs" / job_id / "worker.log"),
    )
    jobs.save_job(record)
    return record


def read_events(response: httpx.Response) -> list[tuple[str, dict]]:
    """The named events of a server-sent event stream, in order; comment lines are dropped."""
    events: list[tuple[str, dict]] = []
    for block in response.text.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if line and not line.startswith(":"))
        if fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


# --- The surface ------------------------------------------------------------------------------------------


def test_the_schema_lists_exactly_the_documented_routes(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    routes = {(method.upper(), path) for path, item in schema["paths"].items() for method in item}
    assert routes == EXPECTED_ROUTES
    operation_ids = [operation["operationId"] for item in schema["paths"].values() for operation in item.values()]
    assert len(set(operation_ids)) == len(operation_ids) == len(EXPECTED_ROUTES)
    # The models a generated client needs are the MCP server's own.
    assert {"JobView", "SampleListing", "SampleInfo", "ModuleSummary", "ReportFile", "ApiStatus"} <= set(schema["components"]["schemas"])


def test_the_status_reads_no_sample_details_from_dagster(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every page asks for the status; the details of every sample took 11 to 16 s of it on a loaded shared disk."""
    add_sample(home, "alice", "s1.vcf")
    add_sample(home, "bob", "s2.vcf.gz")
    listed = len(client.get("/api/samples").json()["samples"])
    asked: list[list[str]] = []
    monkeypatch.setattr(catalog, "read_details_many", lambda keys: asked.append(keys) or {})
    assert client.get("/api/status").json()["samples"] == listed == 2
    assert asked == []


def test_sample_details_are_read_through_one_kept_instance_and_stay_current(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Opening Dagster costs seconds on a loaded shared disk, so reads share one instance of a home; what another
    instance writes meanwhile is still seen, and another home is never answered from the first one's."""
    opened: list[str] = []
    real_get = DagsterInstance.get
    samples_store.ensure_dagster_home()
    monkeypatch.setattr(samples_store, "_reading_instances", {})
    with monkeypatch.context() as counting:
        counting.setattr(DagsterInstance, "get", lambda: opened.append(os.environ["DAGSTER_HOME"]) or real_get())
        assert samples_store.read_details("alice/s1").subject_id == ""
        assert samples_store.read_details("alice/s1").subject_id == ""
        assert len(opened) == 1
    samples_store.write_details("alice/s1", samples_store.SampleDetailsChange(subject_id="first"))
    assert samples_store.read_details("alice/s1").subject_id == "first"
    samples_store.write_details("alice/s1", samples_store.SampleDetailsChange(subject_id="second"))
    assert samples_store.read_details("alice/s1").subject_id == "second"
    monkeypatch.setenv("DAGSTER_HOME", str(home / "another"))
    assert samples_store.read_details("alice/s1").subject_id == ""


def test_status_describes_this_installation(client: TestClient, home: Path) -> None:
    add_sample(home, "alice", "s1.vcf")
    write_job(home, status="running")
    status = client.get("/api/status").json()
    assert Path(status["workspace_root"]) == REPO_ROOT
    assert Path(status["dagster_home"]) == home / "dagster"
    assert Path(status["output_dir"]) == home / "output"
    assert status["samples"] == 1
    assert status["active_jobs"] == [JOB_ID]
    assert status["modules_discovered"] == len(catalog.module_names())
    assert status["immutable_mode"] is False


# --- Samples and reports ----------------------------------------------------------------------------------


def test_samples_are_the_vcfs_of_every_user_directory(client: TestClient, home: Path) -> None:
    add_sample(home, "alice", "s1.vcf", reports=("report_b.html", "report_a.html"))
    add_sample(home, "bob", "s2.vcf.gz")
    (home / "input" / "bob" / "notes.txt").write_text("not a genome", encoding="utf-8")
    (home / "output" / "alice" / "s1" / "user_vcf_normalized.parquet").touch()

    listing = client.get("/api/samples").json()
    assert listing == catalog.list_samples().model_dump(mode="json")
    by_id = {s["sample_id"]: s for s in listing["samples"]}
    assert set(by_id) == {"alice/s1", "bob/s2"}
    assert (by_id["alice/s1"]["normalized"], by_id["bob/s2"]["normalized"]) == (True, False)
    assert (by_id["alice/s1"]["reports"], by_id["bob/s2"]["reports"]) == (2, 0)
    # No configured public genome is in these directories, so all of them are offered for download.
    assert {p["zenodo_url"] for p in listing["public_not_downloaded"]} == {d.zenodo_url for d in get_immutable_config().default_samples}

    only_bob = client.get("/api/samples", params={"user": "bob"}).json()
    assert [s["sample_id"] for s in only_bob["samples"]] == ["bob/s2"]
    assert client.get("/api/samples", params={"user": "nobody"}).json()["samples"] == []
    assert client.get("/api/samples", params={"user": "../input"}).status_code == 400


def test_reports_are_listed_newest_first_and_served_byte_for_byte(client: TestClient, home: Path) -> None:
    names = ("report_20261220.html", "longevity.html", "report_20261101.html")
    reports_dir = add_sample(home, "alice", "s1.vcf", reports=names)
    (reports_dir / "report_20261220.manifest.json").write_text("{}", encoding="utf-8")   # beside a report, not one
    (reports_dir / "folder.html").mkdir()

    listed = client.get("/api/samples/alice/s1/reports").json()
    assert [r["name"] for r in listed] == list(names)
    assert [r["modified_at"] for r in listed] == sorted((r["modified_at"] for r in listed), reverse=True)
    for report in listed:
        served = client.get(report["url"])
        assert served.status_code == 200
        assert served.headers["content-type"].startswith("text/html")
        assert served.content == (reports_dir / report["name"]).read_bytes()
        assert report["size_bytes"] == len(served.content)

    assert client.get("/api/samples/alice/never_ran/reports").json() == []
    assert client.get("/api/reports/alice/s1/absent.html").status_code == 404
    assert client.get("/api/reports/alice/s1/report_20261220.manifest.json").status_code == 400


@pytest.mark.parametrize(
    ("user", "sample", "name"),
    [
        ("..", "s1", "secret.html"),
        ("alice", "..", "secret.html"),
        ("alice", "s1", "../secret.html"),
        ("alice", "s1", "..\\secret.html"),
        ("alice", "s1", "../../../secret.html"),
        ("alice/s1", "reports", "secret.html"),
        ("alice", "s1/reports/..", "secret.html"),
        ("alice", "s1", ".hidden.html"),
        ("alice", "s1", ""),
        ("", "s1", "secret.html"),
        ("alice", "s1", "nul\x00.html"),
    ],
)
def test_a_report_path_that_leaves_the_sample_is_refused(home: Path, user: str, sample: str, name: str) -> None:
    add_sample(home, "alice", "s1.vcf", reports=("report.html",))
    for place in (home / "output", home / "output" / "alice", home / "output" / "alice" / "s1", home):
        (place / "secret.html").write_text("SECRET", encoding="utf-8")
    with pytest.raises(HTTPException) as refused:
        resolve_report_file(user, sample, name)
    assert refused.value.status_code == 400


@pytest.mark.parametrize(
    "url",
    [
        "/api/reports/alice/s1/..%2Fsecret.html",
        "/api/reports/alice/s1/..%5Csecret.html",
        "/api/reports/alice/s1/%2e%2e%2f%2e%2e%2fsecret.html",
        "/api/reports/%2e%2e/s1/secret.html",
        "/api/reports/alice/%2e%2e/secret.html",
        "/api/reports/alice/s1/%2e%2e/secret.html",
        "/api/reports/alice/s1/link.html",
        "/api/samples/%2e%2e/alice/reports",
    ],
)
def test_no_url_reads_a_file_outside_the_reports_directory(client: TestClient, home: Path, url: str) -> None:
    reports_dir = add_sample(home, "alice", "s1.vcf", reports=("report.html",))
    for place in (home / "output", home / "output" / "alice", home / "output" / "alice" / "s1", home):
        (place / "secret.html").write_text("SECRET", encoding="utf-8")
    (reports_dir / "link.html").symlink_to(home / "secret.html")
    response = client.get(url)
    assert response.status_code in (400, 404)
    assert "SECRET" not in response.text
    assert client.get("/api/reports/alice/s1/report.html").status_code == 200   # the directory itself still serves


# --- Modules ----------------------------------------------------------------------------------------------


def test_modules_are_the_discovered_ones(client: TestClient, module: str) -> None:
    listed = client.get("/api/modules").json()
    assert listed == [m.model_dump(mode="json") for m in catalog.list_modules()]
    ours = next(m for m in listed if m["name"] == module)
    assert ours["lead_table"] == hf_modules.MODULE_INFOS[module].lead_table
    assert ours["trial_install"] is False

    filtered = client.get("/api/modules", params={"contains": "COMPOUND"}).json()
    assert {m["name"] for m in filtered} == {m["name"] for m in listed if "compound" in m["name"].lower()}
    assert client.get("/api/modules", params={"contains": "no_such_module_anywhere"}).json() == []


def test_an_install_or_removal_the_mcp_refuses_is_a_400_with_its_reason(client: TestClient, home: Path) -> None:
    spec_dir = home / "spec"
    spec_dir.mkdir()
    (spec_dir / "variants.csv").write_text("rsid,genotype\n", encoding="utf-8")
    refused = client.post("/api/modules/install", json={"compiled_dir": str(spec_dir)})
    assert refused.status_code == 400
    assert "no lead parquet" in refused.json()["detail"]

    removal = client.delete("/api/modules/never_installed_here")
    assert removal.status_code == 400
    assert "was not installed through this server" in removal.json()["detail"]
    assert client.post("/api/modules/install", json={}).status_code == 422


# --- Jobs -------------------------------------------------------------------------------------------------


def test_a_job_reads_as_the_mcp_reads_it(client: TestClient, home: Path) -> None:
    record = write_job(home, status="succeeded")
    Path(record.log_path).write_text("".join(f"line {i}\n" for i in range(30)), encoding="utf-8")

    job = client.get(f"/api/jobs/{JOB_ID}", params={"log_lines": 5}).json()
    assert job == server._view(jobs.read_job(JOB_ID), 5).model_dump(mode="json")
    assert job["log_tail"] == [f"line {i}" for i in range(25, 30)]
    assert (job["status"], job["modules"]) == ("succeeded", ["coronary"])
    assert len(client.get(f"/api/jobs/{JOB_ID}").json()["log_tail"]) == 20

    assert client.get("/api/jobs/20260101T000000Z-00000000").status_code == 404
    assert client.get("/api/jobs/.hidden").status_code == 400
    assert client.get(f"/api/jobs/{JOB_ID}", params={"log_lines": 501}).status_code == 422


def test_jobs_are_listed_newest_first(client: TestClient, home: Path) -> None:
    assert client.get("/api/jobs").json() == []
    ids = [f"2026092{day}T000000Z-0000000{day}" for day in (1, 2, 3)]
    for day, job_id in enumerate(ids, start=1):
        write_job(home, status="succeeded", job_id=job_id, created_at=f"2026-09-2{day}T00:00:00+00:00")
    assert [j["job_id"] for j in client.get("/api/jobs").json()] == ids[::-1]
    assert [j["job_id"] for j in client.get("/api/jobs", params={"limit": 1}).json()] == ids[-1:]
    assert client.get("/api/jobs", params={"limit": 0}).status_code == 422


def test_listing_finished_jobs_opens_no_dagster(client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Opening Dagster costs about a second; the UI polls this list while a run goes (9 s for 17 jobs before)."""
    for day in (1, 2, 3):
        write_job(home, status="succeeded", job_id=f"2026092{day}T000000Z-0000000{day}")

    def refuse() -> None:
        raise AssertionError("a listing of finished jobs opened Dagster")

    monkeypatch.setattr(server.DagsterInstance, "get", staticmethod(refuse))
    assert len(client.get("/api/jobs").json()) == 3


def test_a_finished_jobs_event_stream_gives_its_terminal_state_and_ends(client: TestClient, home: Path) -> None:
    write_job(home, status="succeeded")
    response = client.get(f"/api/jobs/{JOB_ID}/events")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = read_events(response)
    assert [name for name, _ in events] == ["job", "end"]
    assert events[0][1] == client.get(f"/api/jobs/{JOB_ID}", params={"log_lines": 0}).json()
    assert events[1][1] == {"job_id": JOB_ID, "status": "succeeded"}


def test_the_event_stream_follows_a_running_job_to_its_end(client: TestClient, home: Path) -> None:
    record = write_job(home, status="running")

    def finish() -> None:
        time.sleep(POLL_SECONDS * 6)
        record.status = "failed"
        record.error = "the worker said why"
        record.samples[0].status = "failed"
        jobs.save_job(record)

    worker = threading.Thread(target=finish)
    worker.start()
    events = read_events(client.get(f"/api/jobs/{JOB_ID}/events"))
    worker.join()

    statuses = [data["status"] for name, data in events if name == "job"]
    assert statuses == ["running", "failed"]             # one event per change, not one per poll
    assert events[-2][1]["error"] == "the worker said why"
    assert events[-1] == ("end", {"job_id": JOB_ID, "status": "failed"})


def test_an_unknown_job_has_no_event_stream(client: TestClient) -> None:
    assert client.get("/api/jobs/20260101T000000Z-00000000/events").status_code == 404


def test_results_and_rows_answer_for_the_job_they_are_asked_about(client: TestClient, home: Path) -> None:
    write_job(home, status="succeeded")
    results = client.get(f"/api/jobs/{JOB_ID}/results").json()
    assert results == [r.model_dump(mode="json") for r in server.get_results(JOB_ID)]
    assert [(r["requested"], [m["module"] for m in r["modules"]]) for r in results] == [("test/s", ["coronary"])]
    assert results[0]["modules"][0]["status"] == "no_output"          # the job wrote nothing for it

    not_run = client.get(f"/api/jobs/{JOB_ID}/modules/vo2max/validation")
    assert not_run.status_code == 400
    assert "did not run 'vo2max'" in not_run.json()["detail"]
    no_rows = client.get(f"/api/jobs/{JOB_ID}/modules/coronary/rows")
    assert no_rows.status_code == 400
    assert "No output for coronary" in no_rows.json()["detail"]
    assert client.get(f"/api/jobs/{JOB_ID}/modules/coronary/rows", params={"limit": 0}).status_code == 422

    for url in ("results", "modules/coronary/validation", "modules/coronary/rows"):
        assert client.get(f"/api/jobs/20260101T000000Z-00000000/{url}").status_code == 404


def test_canceling_a_finished_job_changes_nothing(client: TestClient, home: Path) -> None:
    write_job(home, status="succeeded")
    before = jobs.job_file(jobs.job_dir(JOB_ID)).read_bytes()
    canceled = client.post(f"/api/jobs/{JOB_ID}/cancel")
    assert canceled.status_code == 200
    assert canceled.json()["status"] == "succeeded"
    assert jobs.job_file(jobs.job_dir(JOB_ID)).read_bytes() == before
    assert client.post("/api/jobs/20260101T000000Z-00000000/cancel").status_code == 404


def test_canceling_a_queued_job_marks_it_and_its_genomes_canceled(client: TestClient, home: Path) -> None:
    write_job(home, status="queued")
    canceled = client.post(f"/api/jobs/{JOB_ID}/cancel").json()
    assert canceled["status"] == "canceled"
    assert [s["status"] for s in canceled["samples"]] == ["canceled"]
    assert jobs.read_job(JOB_ID).status == "canceled"
    assert jobs.cancel_marker(jobs.job_dir(JOB_ID)).exists()


# --- Starting an annotation -------------------------------------------------------------------------------


def test_a_request_the_mcp_refuses_starts_no_job(client: TestClient, home: Path, module: str) -> None:
    bad_score = client.post("/api/annotations", json={"samples": ["test/s"], "modules": [module], "pgs_ids": ["PGS18"]})
    assert bad_score.status_code == 400
    assert "not a PGS Catalog score id" in bad_score.json()["detail"]

    assert client.post("/api/annotations", json={"samples": [], "modules": [module]}).status_code == 422
    assert client.post("/api/annotations", json={"samples": ["test/s"]}).status_code == 422

    # Last: an unknown name makes the MCP re-run discovery, which forgets the module this test added.
    unknown = client.post("/api/annotations", json={"samples": ["test/s"], "modules": ["no_such_module_anywhere"]})
    assert unknown.status_code == 400
    assert "Unknown module" in unknown.json()["detail"]
    assert not (home / "interim" / "lite_mcp" / "jobs").exists()


def test_a_sample_column_is_named_per_sample_and_one_for_no_sample_asked_starts_no_job(
    client: TestClient, home: Path, module: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A VCF of several samples: `vcf_samples` says which column each sample reads, and reaches the job."""
    stray = client.post("/api/annotations", json={
        "samples": ["test/herd"], "modules": [module], "vcf_samples": {"test/other": "mare_2"}})
    assert stray.status_code == 400 and "test/other" in stray.json()["detail"]
    assert not (home / "interim" / "lite_mcp" / "jobs").exists()
    made: list[jobs.JobRequest] = []
    monkeypatch.setattr(jobs, "_spawn_worker", lambda record, worker_module: made.append(record.request) or record)
    started = client.post("/api/annotations", json={
        "samples": ["test/herd", "test/solo"], "modules": [module], "vcf_samples": {"test/herd": " mare_2 "}})
    assert started.status_code == 202
    assert [r.vcf_samples for r in made] == [{"test/herd": "mare_2"}]
    assert jobs.read_job(started.json()["job_id"]).request.vcf_samples == {"test/herd": "mare_2"}


def test_a_started_annotation_runs_in_a_worker_and_its_stream_ends_with_the_outcome(
    client: TestClient, home: Path, module: str
) -> None:
    """The real path: the job file, the spawned worker, and the stream. The sample does not exist,
    so the worker skips it and the job fails, which is the outcome the stream must end on."""
    started = client.post("/api/annotations", json={"samples": ["nobody/absent"], "modules": [module.upper()]})
    assert started.status_code == 202
    job = started.json()
    job_id = job["job_id"]
    try:
        assert started.headers["location"] == f"/api/jobs/{job_id}"
        assert job["modules"] == [module]                      # resolved to the discovered spelling
        assert jobs.read_job(job_id).request.samples == ["nobody/absent"]
        assert jobs.pid_file(jobs.job_dir(job_id)).exists()

        deadline = time.monotonic() + 300
        while client.get(f"/api/jobs/{job_id}").json()["status"] in jobs.ACTIVE:
            assert time.monotonic() < deadline, Path(job["log_path"]).read_text(encoding="utf-8")
            time.sleep(1)
    finally:
        jobs.cancel_job(job_id)                                # a no-op once the job has ended

    events = read_events(client.get(f"/api/jobs/{job_id}/events"))
    assert events[-1] == ("end", {"job_id": job_id, "status": "failed"})
    final = events[-2][1]
    assert [(s["requested"], s["status"]) for s in final["samples"]] == [("nobody/absent", "skipped")]
    assert "'nobody/absent' is not a listed sample id" in final["samples"][0]["error"]
    assert [j["job_id"] for j in client.get("/api/jobs").json()] == [job_id]


# --- Cohorts and their comparisons ------------------------------------------------------------------------


def annotated(home: Path, user: str, sample: str) -> Path:
    """A listed sample whose output folder holds ``modules/``, as an annotation run leaves it."""
    add_sample(home, user, f"{sample}.vcf")
    folder = home / "output" / user / sample
    (folder / "modules").mkdir(parents=True, exist_ok=True)
    _annotated_with(folder)
    return folder


def _view_model(rsids_genotypes: list[tuple[str, list[str]]], version: str) -> dict:
    """One sample's report view model with one module ``m``, built the way `report_logic` builds rows."""
    rows = []
    for rsid, genotype in rsids_genotypes:
        row = _build_variant({"rsid": rsid, "gene": "G", "genotype": genotype, "module": "m", "weight": 0.0,
                              "state": "significant", "direction": "risk", "phenotype": f"{rsid} result"}, {})
        row["restored"] = False
        rows.append(row)
    module = {"module_name": "m", "display_name": "M", "variants": rows,
              "summary": {"total_variants": len(rows), "directional": apply_directionality(rows), "weighted": False,
                          "total_positive": 0, "total_negative": 0, "total_weight": 0.0}}
    context = {"report_title": "t", "report_description": "d", "preview_row_limit": 10, "user_name": "u",
               "sample_name": "s", "longevity": None, "other_modules": [module], "pgx_modules": [],
               "phenotype_modules": [], "credits": [], "module_provenance": [], "module_exclusions": [],
               "module_display_names": {}, "coverage_notes": {}, "opening_summary": None}
    return {"context": context, "module_provenance": [{"name": "m", "version": version, "digest": f"sha256:{version}"}],
            "registry_ids": {}, "sections": [module], "ancestry_record": None}


def test_a_cohort_round_trips_and_a_new_one_keeps_the_old_as_previous(client: TestClient, home: Path) -> None:
    for user, sample in (("alice", "s1"), ("alice", "s2"), ("bob", "s3")):
        add_sample(home, user, f"{sample}.vcf")
    assert client.get("/api/users/alice/cohorts").json() == {"cohorts": [], "current": [], "previous": [],
                                                             "current_name": "", "previous_name": "",
                                                             "updated_at": None}
    assert not cohorts.cohorts_path("alice").exists()           # reading writes nothing

    members = ["bob/s3", "alice/s1", "alice/s2"]                # another user's sample may join; order is kept
    put = client.put("/api/users/alice/cohorts/current", json={"members": members})
    assert put.status_code == 200
    assert put.json()["current"] == members and put.json()["previous"] == []
    on_disk = json.loads(cohorts.cohorts_path("alice").read_text(encoding="utf-8"))
    assert put.json() == client.get("/api/users/alice/cohorts").json()
    served = [{k: v for k, v in c.items() if k not in ("not_downloaded", "missing")} for c in put.json()["cohorts"]]
    assert on_disk == {"cohorts": served, "updated_at": put.json()["updated_at"]}   # derived fields are not stored
    assert [c["members"] for c in on_disk["cohorts"]] == [members]
    assert cohorts.cohorts_path("alice") == home / "output" / "alice" / "cohorts.json"
    assert client.get("/api/users/bob/cohorts").json()["current"] == []     # per user

    removed = client.put("/api/users/alice/cohorts/current", json={"members": members[:2]}).json()
    assert (removed["current"], removed["previous"]) == (members[:2], [])   # an edit is not a new cohort

    fresh = client.post("/api/users/alice/cohorts/new", json={"members": ["alice/s2"]}).json()
    assert (fresh["current"], fresh["previous"]) == (["alice/s2"], members[:2])
    restored = client.post("/api/users/alice/cohorts/restore").json()
    assert (restored["current"], restored["previous"]) == (fresh["previous"], fresh["current"])
    again = client.post("/api/users/alice/cohorts/restore").json()
    assert (again["current"], again["previous"]) == (fresh["current"], fresh["previous"])   # a second restore undoes it

    assert client.post("/api/users/bob/cohorts/restore").status_code == 400                 # nothing to restore
    assert not cohorts.cohorts_path("bob").exists()


def test_a_cohort_name_is_kept_with_its_members_through_new_and_restore(client: TestClient, home: Path) -> None:
    """Anton, 2026-12-21: "we can name cohort". A name belongs to its cohort: New moves it to previous, restore
    swaps both, and editing members keeps it."""
    for sample in ("s1", "s2"):
        add_sample(home, "alice", f"{sample}.vcf")
    client.put("/api/users/alice/cohorts/current", json={"members": ["alice/s1", "alice/s2"]})
    named = client.put("/api/users/alice/cohorts/current/name", json={"name": "  Our family  "}).json()
    assert named["current_name"] == "Our family" and named["current"] == ["alice/s1", "alice/s2"]
    edited = client.put("/api/users/alice/cohorts/current", json={"members": ["alice/s1"]}).json()
    assert edited["current_name"] == "Our family"
    fresh = client.post("/api/users/alice/cohorts/new", json={"members": ["alice/s2"], "name": "Second"}).json()
    assert (fresh["current_name"], fresh["previous_name"]) == ("Second", "Our family")
    restored = client.post("/api/users/alice/cohorts/restore").json()
    assert (restored["current"], restored["current_name"]) == (["alice/s1"], "Our family")
    assert (restored["previous"], restored["previous_name"]) == (["alice/s2"], "Second")
    assert client.put("/api/users/alice/cohorts/current/name", json={"name": ""}).json()["current_name"] == ""
    before = cohorts.cohorts_path("alice").read_bytes()
    assert client.put("/api/users/alice/cohorts/current/name", json={"name": "x" * 81}).status_code == 422
    assert cohorts.cohorts_path("alice").read_bytes() == before


def test_many_named_cohorts_are_created_read_changed_and_deleted_by_id(client: TestClient, home: Path) -> None:
    """Anton, 2026-12-21: cohorts on the left, each opening with *About cohort* (name, description, members)."""
    for sample in ("s1", "s2", "s3"):
        add_sample(home, "alice", f"{sample}.vcf")
    first = client.post("/api/users/alice/cohorts", json={"name": " Family ", "members": ["alice/s1", "alice/s2"],
                                                          "description": " Parents and child "})
    assert first.status_code == 201, first.text
    family = first.json()
    assert (family["name"], family["description"], family["members"]) == ("Family", "Parents and child",
                                                                         ["alice/s1", "alice/s2"])
    assert first.headers["Location"] == f"/api/users/alice/cohorts/{family['cohort_id']}"
    second = client.post("/api/users/alice/cohorts", json={"name": "Friends"}).json()

    listing = client.get("/api/users/alice/cohorts").json()
    assert [c["cohort_id"] for c in listing["cohorts"]] == [second["cohort_id"], family["cohort_id"]]  # newest first
    assert (listing["current_name"], listing["previous_name"]) == ("Friends", "Family")
    assert client.get(f"/api/users/alice/cohorts/{family['cohort_id']}").json() == family

    changed = client.patch(f"/api/users/alice/cohorts/{family['cohort_id']}",
                           json={"members": ["alice/s3", "alice/s1"]}).json()
    assert changed["members"] == ["alice/s3", "alice/s1"]
    assert (changed["name"], changed["description"], changed["created_at"]) == ("Family", "Parents and child",
                                                                                 family["created_at"])
    renamed = client.patch(f"/api/users/alice/cohorts/{family['cohort_id']}",
                           json={"name": "", "description": "Edited"}).json()
    assert (renamed["name"], renamed["description"], renamed["members"]) == ("", "Edited", ["alice/s3", "alice/s1"])
    assert [c["cohort_id"] for c in client.get("/api/users/alice/cohorts").json()["cohorts"]] == [
        second["cohort_id"], family["cohort_id"]]                                    # an edit keeps the order

    assert client.delete(f"/api/users/alice/cohorts/{second['cohort_id']}").status_code == 204
    left = client.get("/api/users/alice/cohorts").json()
    assert [c["cohort_id"] for c in left["cohorts"]] == [family["cohort_id"]]
    assert (left["current"], left["previous"]) == (["alice/s3", "alice/s1"], [])
    for method in ("GET", "PATCH", "DELETE"):
        gone = client.request(method, f"/api/users/alice/cohorts/{second['cohort_id']}", json={"name": "x"})
        assert gone.status_code == 404, (method, gone.text)


@pytest.mark.parametrize("cohort_id", ["current", "c-XYZ", "c-0123abc", "..", "c-0123abcd0"])
def test_a_cohort_id_of_another_shape_is_not_found_and_changes_nothing(client: TestClient, home: Path,
                                                                        cohort_id: str) -> None:
    add_sample(home, "alice", "s1.vcf")
    client.post("/api/users/alice/cohorts", json={"name": "Kept", "members": ["alice/s1"]})
    before = cohorts.cohorts_path("alice").read_bytes()
    for method in ("GET", "PATCH", "DELETE"):
        response = client.request(method, f"/api/users/alice/cohorts/{cohort_id}", json={"name": "x"})
        assert response.status_code in (404, 405), (method, response.status_code)
    assert cohorts.cohorts_path("alice").read_bytes() == before


def test_a_change_with_a_bad_member_or_an_overlong_text_writes_nothing(client: TestClient, home: Path) -> None:
    add_sample(home, "alice", "s1.vcf")
    made = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1"]}).json()
    before = cohorts.cohorts_path("alice").read_bytes()
    url = f"/api/users/alice/cohorts/{made['cohort_id']}"
    assert client.patch(url, json={"members": ["alice/nope"]}).status_code == 400
    assert client.patch(url, json={"members": ["alice/s1", "alice/s1"]}).status_code == 400
    assert client.patch(url, json={"name": "x" * 81}).status_code == 422
    assert client.patch(url, json={"description": "x" * 4001}).status_code == 422
    assert client.post("/api/users/alice/cohorts", json={"members": ["bob/s9"]}).status_code == 400
    assert cohorts.cohorts_path("alice").read_bytes() == before


def test_a_file_of_the_first_shape_is_read_as_its_two_cohorts_and_keeps_their_ids(client: TestClient,
                                                                                   home: Path) -> None:
    for sample in ("s1", "s2"):
        add_sample(home, "alice", f"{sample}.vcf")
    path = cohorts.cohorts_path("alice")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"current": ["alice/s1"], "previous": ["alice/s2"], "current_name": "Now",
                                "previous_name": "", "updated_at": "2026-12-21T10:00:00Z"}), encoding="utf-8")
    first = client.get("/api/users/alice/cohorts").json()
    assert [(c["name"], c["members"]) for c in first["cohorts"]] == [("Now", ["alice/s1"]), ("", ["alice/s2"])]
    assert (first["current"], first["previous"], first["current_name"]) == (["alice/s1"], ["alice/s2"], "Now")
    again = client.get("/api/users/alice/cohorts").json()
    assert [c["cohort_id"] for c in again["cohorts"]] == [c["cohort_id"] for c in first["cohorts"]]
    assert "cohorts" in json.loads(path.read_text(encoding="utf-8"))               # written once in the list shape


def _public_defaults() -> list:
    return [d for d in get_immutable_config().default_samples if d.filename]


def test_an_example_cohort_names_each_public_genome_by_the_id_it_has_or_will_get(client: TestClient,
                                                                                  home: Path) -> None:
    """Anton, 2026-12-21: Anton & Livia as a downloadable example cohort; a cohort with a genome not on this machine
    says so. The ids are derived from the configuration, so the test holds whatever genomes it names."""
    defaults = _public_defaults()
    assert len(defaults) >= 2
    first, second = defaults[0], defaults[1]
    stem = lambda d: examples.sample_name_from_vcf_name(d.filename)   # noqa: E731
    add_sample(home, "bob", first.filename)                          # other users have the first one:
    add_sample(home, "public", first.filename)                       # the public demo's copy is preferred

    examples_listed = client.get("/api/users/alice/example-cohorts").json()
    example = next(e for e in examples_listed if e["example_id"] == "anton-livia")
    assert [m["sample_id"] for m in example["members"]] == [f"public/{stem(first)}", f"alice/{stem(second)}"]
    assert [m["on_this_machine"] for m in example["members"]] == [True, False]
    assert example["all_on_this_machine"] is False

    made = client.post("/api/users/alice/cohorts/from-example/anton-livia")
    assert made.status_code == 201, made.text
    cohort = made.json()
    assert (cohort["name"], cohort["members"]) == (example["name"], [m["sample_id"] for m in example["members"]])
    assert cohort["not_downloaded"] == [f"alice/{stem(second)}"]
    listed = client.get("/api/users/alice/cohorts").json()
    assert listed["cohorts"][0]["not_downloaded"] == [f"alice/{stem(second)}"]
    stored = json.loads(cohorts.cohorts_path("alice").read_text(encoding="utf-8"))
    assert all("not_downloaded" not in c for c in stored["cohorts"])  # read from the machine, never stored

    add_sample(home, "alice", second.filename)                      # downloaded meanwhile
    assert client.get(f"/api/users/alice/cohorts/{cohort['cohort_id']}").json()["not_downloaded"] == []
    assert client.post("/api/users/alice/cohorts/from-example/nope").status_code == 404


def test_a_public_genome_not_downloaded_may_join_a_cohort_by_its_future_id_only(client: TestClient,
                                                                               home: Path) -> None:
    default = _public_defaults()[0]
    future = f"alice/{examples.sample_name_from_vcf_name(default.filename)}"
    made = client.post("/api/users/alice/cohorts", json={"members": [future]})
    assert made.status_code == 201, made.text
    assert made.json()["not_downloaded"] == [future]
    elsewhere = f"bob/{examples.sample_name_from_vcf_name(default.filename)}"   # bob's future id is not alice's
    assert client.post("/api/users/alice/cohorts", json={"members": [elsewhere]}).status_code == 400


def test_a_download_starts_one_job_for_the_genomes_a_cohort_lacks(client: TestClient, home: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """Anton, 2026-12-21: clicking a cohort's warning downloads what it lacks. The job is recorded, not spawned."""
    monkeypatch.setattr(jobs, "create_download_job", jobs.new_download_job)
    defaults = _public_defaults()
    cohort = client.post("/api/users/alice/cohorts/from-example/anton-livia").json()
    assert len(cohort["not_downloaded"]) == len(defaults[:2])

    started = client.post("/api/users/alice/downloads", json={"samples": cohort["not_downloaded"]})
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["kind"] == "download" and started.headers["Location"] == f"/api/jobs/{job['job_id']}"
    record = jobs.read_job(job["job_id"])
    by_alias = resolve_alias_map()
    assert [by_alias[a].filename for a in record.download.aliases] == [d.filename for d in defaults[:2]]
    assert [s.sample_id for s in record.samples] == cohort["not_downloaded"]

    add_sample(home, "alice", "mine.vcf")
    for bad in (["alice/mine"], ["alice/nope"], [cohort["not_downloaded"][0]] * 2):
        assert client.post("/api/users/alice/downloads", json={"samples": bad}).status_code == 400, bad
    assert client.post("/api/users/alice/downloads", json={"samples": []}).status_code == 422


def test_the_download_worker_places_each_genome_and_names_the_one_that_failed(home: Path,
                                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    defaults = _public_defaults()[:2]
    aliases = [examples.alias_of(d) for d in defaults]
    ok_alias = aliases[0]

    def fake_resolve(alias: str, user_name: str, log: object = None) -> dict:
        if alias != ok_alias:
            raise ValueError("Zenodo unreachable")
        default = resolve_alias_map()[alias]
        placed = home / "input" / user_name / default.filename
        placed.parent.mkdir(parents=True, exist_ok=True)
        placed.write_text("##fileformat=VCFv4.2\n", encoding="utf-8")
        return {"path": placed}

    monkeypatch.setattr(download_worker, "resolve_default_sample", fake_resolve)
    ids = [examples.future_sample_id("alice", d) for d in defaults]
    record = jobs.new_download_job(ids, jobs.DownloadRequest(user="alice", aliases=aliases))
    done = download_worker.run_download(jobs.job_dir(record.job_id))

    assert done.status == "partial"
    assert [s.status for s in done.samples] == ["succeeded", "failed"]
    assert "Zenodo unreachable" in done.samples[1].error
    listed = {s.sample_id for s in catalog.list_samples().samples}
    assert ids[0] in listed and ids[1] not in listed
    assert examples.pending_public_samples("alice", catalog.list_samples().samples).keys() == {ids[1]}


def test_a_public_demo_fetches_its_genomes_and_compares_each_example_once(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A fresh demo of the interface without Reflex listed two genomes "to download" and nobody could (2026-12-30)."""
    started: list[tuple[str, list[str]]] = []

    def fetched(user: str, sample_ids: list[str]) -> jobs.JobRecord:
        started.append(("download", sample_ids))
        pending = examples.pending_public_samples(user, catalog.sample_refs())
        for sample_id in sample_ids:
            add_sample(home, user, pending[sample_id].filename)
        record = jobs.new_download_job(sample_ids, jobs.DownloadRequest(
            user=user, aliases=[examples.alias_of(pending[i]) for i in sample_ids]))
        record.status = "succeeded"
        jobs.save_job(record)
        return record

    def compared(user: str, sample_ids: list[str], labels: list[str]) -> jobs.JobRecord:
        started.append(("comparison", sample_ids))
        assert len(labels) == len(sample_ids)
        return jobs.new_comparison_job(sample_ids, jobs.ComparisonRequest(
            sample_dirs=[str(home / i) for i in sample_ids], labels=labels, out_dir=str(home / "out"), user=user))

    monkeypatch.setattr(demo.cohort_ops, "start_download", fetched)
    monkeypatch.setattr(demo.cohort_ops, "start_comparison", compared)
    wanted = {examples.future_sample_id("public", d) for d in _public_defaults()}
    demo.prepare_demo(poll_seconds=0)
    assert [kind for kind, _ in started] == ["download"] + ["comparison"] * len(MODULES_CONFIG.example_cohorts)
    assert set(started[0][1]) == wanted and all(set(ids) <= wanted for _, ids in started[1:])
    before = len(started)
    demo.prepare_demo(poll_seconds=0)                       # a restart while the comparison still waits starts no second one
    assert len(started) == before

    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")   # an API nobody launched as a demo prepares nothing by itself
    monkeypatch.delenv(demo.PREPARE_DEMO_ENV, raising=False)
    assert demo.prepare_demo_in_background() is None


def test_cohorts_are_made_changed_and_read_without_opening_dagster(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each request read every sample's details from Dagster twice to learn the sample ids: 8 to 12 s on a shared
    disk for an empty cohort (2026-12-28)."""
    for user, name in (("alice", "child.vcf"), ("bob", "père.vcf.gz")):
        (home / "input" / user).mkdir(parents=True, exist_ok=True)
        (home / "input" / user / name).write_bytes(b"")
    listed = [(s.sample_id, s.user, s.sample) for s in catalog.list_samples().samples]
    assert len(listed) == 2

    def opened(*_: object, **__: object) -> None:
        raise AssertionError("a cohort request read sample details from Dagster")

    monkeypatch.setattr(catalog, "read_details_many", opened)
    url = "/api/users/alice/cohorts"
    assert client.post(url, json={"name": "empty"}).status_code == 201
    made = client.post(url, json={"name": "two", "members": ["alice/child", "bob/père"]})
    assert made.status_code == 201 and made.json()["missing"] == []
    one = f"{url}/{made.json()['cohort_id']}"
    assert client.patch(one, json={"members": ["bob/père"]}).json()["members"] == ["bob/père"]
    assert client.post(url, json={"name": "x", "members": ["alice/nobody"]}).status_code == 400
    assert [tuple(r) for r in catalog.sample_refs()] == listed
    (home / "input" / "bob" / "père.vcf.gz").unlink()
    assert client.get(one).json()["missing"] == ["bob/père"]
    assert len(client.get(url).json()["cohorts"]) == 2
    example = client.get("/api/users/alice/example-cohorts").json()[0]
    assert client.post(f"{url}/from-example/{example['example_id']}").status_code == 201


@pytest.mark.parametrize("text", [
    "https://zenodo.org/records/18370498", "zenodo.org/records/18370498/", "https://zenodo.org/record/18370498",
    "https://zenodo.org/records/18370498?preview=1", "https://zenodo.org/api/records/18370498",
    "10.5281/zenodo.18370498", "https://doi.org/10.5281/zenodo.18370498", "doi:10.5281/ZENODO.18370498",
    "  18370498 ",
])
def test_every_way_a_person_names_a_zenodo_record_gives_its_number(text: str) -> None:
    assert zenodo_record_id(text) == "18370498"


@pytest.mark.parametrize("text", [
    "", "zenodo", "https://zenodo.org/records/abc", "https://evil.example/records/18370498",
    "https://zenodo.org.evil.example/records/1", "10.5281/other.1", "https://doi.org/10.1000/zenodo.1", "1 2",
    "https://zenodo.org/records/１２",
])
def test_text_that_names_no_zenodo_record_is_refused_before_anything_is_fetched(text: str) -> None:
    with pytest.raises(ValueError, match="does not name a Zenodo record"):
        zenodo_record_id(text)


class _ZenodoResponse:
    def __init__(self, status: int, body: bytes) -> None:
        self.status_code, self._body = status, body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise resources.requests.HTTPError(f"{self.status_code}")

    def json(self) -> dict:
        return json.loads(self._body)

    def iter_content(self, chunk_size: int) -> Iterator[bytes]:
        for start in range(0, len(self._body), chunk_size):
            yield self._body[start:start + chunk_size]


class FakeZenodo:
    """zenodo.org's record and file addresses over a dict of records: number -> (metadata, {file name: bytes}).
    ``stated_size`` overrides a file's size in the record (a record that disagrees with its download)."""

    def __init__(self) -> None:
        self.records: dict[str, tuple[dict, dict[str, bytes]]] = {}
        self.stated_size: dict[str, int] = {}
        self.fetched: list[str] = []

    def add(self, number: str, files: dict[str, bytes], access: str = "open", licence: str = "cc-by-4.0") -> None:
        self.records[number] = ({"access_right": access, "license": {"id": licence}, "title": f"Genome {number}",
                                 "creators": [{"name": "Doe, Jane"}], "doi": f"10.5281/zenodo.{number}"}, files)

    def get(self, url: str, timeout: float | None = None, stream: bool = False) -> _ZenodoResponse:
        self.fetched.append(url)
        prefix = "https://zenodo.org/api/records/"
        assert url.startswith(prefix), url                            # nothing but Zenodo's API is asked
        number, _, rest = url.removeprefix(prefix).partition("/")
        if number not in self.records:
            return _ZenodoResponse(404, b"{}")
        metadata, files = self.records[number]
        if not rest:
            listed = [{"key": k, "size": self.stated_size.get(k, len(v)),
                       "links": {"self": f"{prefix}{number}/files/{k}/content"}} for k, v in files.items()]
            return _ZenodoResponse(200, json.dumps({"metadata": metadata, "files": listed}).encode())
        name = rest.removeprefix("files/").removesuffix("/content")
        return _ZenodoResponse(200, files[name]) if name in files else _ZenodoResponse(404, b"")


@pytest.fixture
def zenodo(home: Path, monkeypatch: pytest.MonkeyPatch) -> FakeZenodo:
    fake = FakeZenodo()
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(home / "cache"))
    monkeypatch.setattr(resources.requests, "get", fake.get)
    return fake


def _import(user: str, record: str) -> jobs.JobRecord:
    started = jobs.new_zenodo_import_job(user, resources.zenodo_record_url(record))
    return download_worker.run_download(jobs.job_dir(started.job_id))


def test_a_zenodo_import_starts_a_job_for_the_record_s_canonical_address(client: TestClient, home: Path,
                                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    """The old app's *Import from Zenodo*, in the new one. The job is recorded, not spawned; nothing is fetched yet."""
    monkeypatch.setattr(jobs, "create_zenodo_import_job", jobs.new_zenodo_import_job)
    started = client.post("/api/users/alice/zenodo-imports", json={"record": "https://doi.org/10.5281/zenodo.77"})
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["kind"] == "download" and started.headers["Location"] == f"/api/jobs/{job['job_id']}"
    record = jobs.read_job(job["job_id"])
    assert record.download.zenodo_url == "https://zenodo.org/records/77" and record.download.aliases == []
    assert [s.requested for s in record.samples] == ["https://zenodo.org/records/77"]
    assert record.samples[0].sample_id is None                        # the record says its file name, read later

    refused = client.post("/api/users/alice/zenodo-imports", json={"record": "https://example.org/records/77"})
    assert refused.status_code == 400 and "does not name a Zenodo record" in refused.json()["detail"]
    assert client.post("/api/users/alice/zenodo-imports", json={"record": ""}).status_code == 422
    assert client.post("/api/users/../zenodo-imports", json={"record": "77"}).status_code in (400, 404)
    with pytest.raises(ValueError):
        jobs.DownloadRequest(user="alice", aliases=["anton"], zenodo_url="https://zenodo.org/records/77")
    with pytest.raises(ValueError):
        jobs.DownloadRequest(user="alice")


def test_a_zenodo_import_places_the_record_s_vcf_and_registers_it(
        client: TestClient, home: Path, zenodo: FakeZenodo) -> None:
    zenodo.add("77", {"README.md": b"notes", "child.vcf.gz": VCF_BYTES})
    done = _import("alice", "77")

    assert (done.status, done.samples[0].status, done.samples[0].sample_id) == ("succeeded", "succeeded", "alice/child")
    assert (home / "input" / "alice" / "child.vcf.gz").read_bytes() == VCF_BYTES
    assert "alice/child" in {s.sample_id for s in catalog.list_samples().samples}
    details = client.get("/api/samples/alice/child/details").json()
    assert details["study_name"] == "Genome 77"
    assert "https://zenodo.org/records/77" in details["notes"] and "cc-by-4.0" in details["notes"]
    with DagsterInstance.get() as instance:
        event = instance.get_latest_materialization_event(AssetKey("user_vcf_source"))
    metadata = {k: getattr(v, "value", v) for k, v in event.asset_materialization.metadata.items()}
    assert metadata["source"] == "zenodo" and metadata["uploaded_via"] == "zenodo_import"
    assert (metadata["zenodo_url"], metadata["zenodo_doi"], metadata["zenodo_license"], metadata["zenodo_creator"]) == (
        "https://zenodo.org/records/77", "10.5281/zenodo.77", "cc-by-4.0", "Doe, Jane")


def test_two_records_whose_vcfs_share_a_file_name_each_import_their_own_bytes(home: Path, zenodo: FakeZenodo) -> None:
    """The flat cache keyed on the file name alone would hand the second record the first one's genome."""
    other = VCF_BYTES.replace(b"rs1\tA\tG", b"rs2\tC\tT")
    zenodo.add("1", {"genome.vcf": VCF_BYTES})
    zenodo.add("2", {"genome.vcf": other})
    assert _import("alice", "1").status == "succeeded"
    assert _import("bob", "2").status == "succeeded"
    assert (home / "input" / "alice" / "genome.vcf").read_bytes() == VCF_BYTES
    assert (home / "input" / "bob" / "genome.vcf").read_bytes() == other


def test_a_zenodo_import_fails_with_the_reason_and_changes_nothing(home: Path, zenodo: FakeZenodo) -> None:
    zenodo.add("10", {"a.vcf": VCF_BYTES}, access="restricted")
    zenodo.add("11", {"b.vcf": VCF_BYTES}, licence="other-closed")
    zenodo.add("12", {"notes.txt": b"no genome here"})       # named as a chip export is, and no genotype file
    zenodo.add("15", {"README.md": b"notes", "figure.png": b"\x89PNG"})   # nothing the app would look at
    zenodo.add("13", {"mine.vcf": VCF_BYTES})
    zenodo.add("14", {"cut.vcf": VCF_BYTES})
    zenodo.stated_size["cut.vcf"] = len(VCF_BYTES) + 1
    add_sample(home, "alice", "mine.vcf")
    mine = home / "input" / "alice" / "mine.vcf"
    before = mine.read_bytes()

    reasons = {}
    for number in ("10", "11", "12", "15", "13", "14", "99"):
        done = _import("alice", number)
        assert (done.status, done.samples[0].status) == ("failed", "failed"), number
        reasons[number] = done.samples[0].error
    assert "not open-access" in reasons["10"]
    assert "other-closed" in reasons["11"]
    # Read for what it holds once fetched, never taken by its name; the sentence says what it is not.
    assert "notes.txt is not a genotype file" in reasons["12"] and "23andMe export" in reasons["12"]
    assert "does not contain a .vcf" in reasons["15"]
    assert "already has a file named mine.vcf; it was not replaced" in reasons["13"]
    assert "states" in reasons["14"] and "start the import again" in reasons["14"]
    assert reasons["99"].startswith("Zenodo has no record 99")         # plain words, no exception class or URL
    assert not any("Error" in reason for reason in reasons.values()), reasons
    assert mine.read_bytes() == before                                # a sample of that name is never replaced
    assert sorted(p.name for p in (home / "input" / "alice").iterdir()) == ["mine.vcf"]
    assert not list((home / "cache").rglob("cut.vcf"))                # a copy of the wrong size is not kept


VCF_BYTES = b"##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n1\t100\trs1\tA\tG\t50\tPASS\t.\n"


def test_an_uploaded_vcf_becomes_a_listed_sample_registered(client: TestClient,
                                                                                       home: Path) -> None:
    """Anton, 2026-12-21: the cohort UI needs sample management. The bytes land whole, under the file's own name."""
    sent = client.post("/api/users/alice/samples", files={"file": ("../child.vcf", VCF_BYTES, "text/plain")})
    assert sent.status_code == 201, sent.text
    info = sent.json()
    assert info["sample_id"] == "alice/child"                         # a path in the name is dropped, never followed
    assert (home / "input" / "alice" / "child.vcf").read_bytes() == VCF_BYTES
    assert not list((home / "input" / "alice").glob(".*"))           # no temp file left
    assert "alice/child" in {s["sample_id"] for s in client.get("/api/samples").json()["samples"]}

    with DagsterInstance.get() as instance:                          # the record the details are read from
        assert "alice/child" in instance.get_dynamic_partitions(user_vcf_partitions.name)
        events = instance.fetch_materializations(AssetKey("user_vcf_source"), limit=10).records
        assert [e.asset_materialization.partition for e in events] == ["alice/child"]

    again = client.post("/api/users/alice/samples", files={"file": ("child.vcf", b"other", "text/plain")})
    assert again.status_code == 409
    assert (home / "input" / "alice" / "child.vcf").read_bytes() == VCF_BYTES
    replaced = client.post("/api/users/alice/samples?replace=true", files={"file": ("child.vcf", b"##new\n", "text/plain")})
    assert replaced.status_code == 201
    assert (home / "input" / "alice" / "child.vcf").read_bytes() == b"##new\n"
    for name in ("notes.txt", "child.vcf.zip", ".hidden.vcf"):
        assert client.post("/api/users/alice/samples", files={"file": (name, b"x", "text/plain")}).status_code == 400
    assert sorted(p.name for p in (home / "input" / "alice").iterdir()) == ["child.vcf"]


# --- Genotyping-chip exports as samples (input_formats) --------------------------------------------------


def _chip_bytes(tmp: Path, layout: str) -> bytes:
    return chip_files.write_chip(tmp / f"{layout}.txt", layout).read_bytes()


def test_the_formats_route_lists_just_vcf_s_vcf_layouts_and_the_chip_exports_run_here(client: TestClient) -> None:
    served = client.get("/api/samples/formats").json()
    assert served == [f.model_dump(mode="json") for f in input_formats.accepted_formats()]
    by_kind = {kind: {f["id"] for f in served if f["kind"] == kind} for kind in ("sequencing", "chip")}
    assert by_kind["sequencing"] == set(just_vcf_vcf_loader.FORMATS)             # just-vcf's own registry, not a list here
    assert by_kind["chip"] == set(input_formats.TESTED_CHIP_FORMATS) <= just_vcf.LOADABLE_FORMATS
    labels = {f["id"]: f["label"] for f in served}
    assert (labels["23andme"], labels["ancestrydna"], labels["vcf"]) == ("23andMe export", "AncestryDNA export", "VCF")
    for entry in served:
        assert "content" in entry["recognised_by"] and entry["file_patterns"] and entry["description"]
        assert ("not tested" in entry["absent_position"]) == (entry["kind"] == "chip")


@pytest.mark.parametrize("layout,name", [("23andme", "genome_Person_v5_Full.txt"), ("ancestrydna", "AncestryDNA.txt"),
                                         ("23andme", "export.txt.gz"), ("ancestrydna", "dna-data.zip")])
def test_an_uploaded_chip_export_becomes_a_listed_sample_that_says_it_is_a_chip(
        client: TestClient, home: Path, tmp_path: Path, layout: str, name: str) -> None:
    raw = _chip_bytes(tmp_path, layout)
    if name.endswith(".gz"):
        body = gzip.compress(raw)
    elif name.endswith(".zip"):
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("AncestryDNA.txt", raw)
        body = packed.getvalue()
    else:
        body = raw
    sent = client.post("/api/users/alice/samples", files={"file": (name, body, "application/octet-stream")})
    assert sent.status_code == 201, sent.text
    info = sent.json()
    stem = input_formats.sample_stem(name)
    assert (info["sample_id"], info["input_format"], info["input_kind"]) == (f"alice/{stem}", layout, "chip")
    assert (home / "input" / "alice" / name).read_bytes() == body
    assert not list((home / "input" / "alice").glob(".*"))                       # no temp file left
    listed = {s["sample_id"]: s for s in client.get("/api/samples").json()["samples"]}
    assert (listed[f"alice/{stem}"]["input_format"], listed[f"alice/{stem}"]["input_kind"]) == (layout, "chip")
    assert listed[f"alice/{stem}"]["normalized"] is False                        # known from the file's head, before it


def test_a_vcf_s_listing_says_sequencing_and_a_record_beside_the_parquet_speaks_first(client: TestClient,
                                                                                       home: Path) -> None:
    sent = client.post("/api/users/alice/samples", files={"file": ("child.vcf", VCF_BYTES, "text/plain")})
    assert sent.json()["input_kind"] == "sequencing" and sent.json()["input_format"] in just_vcf_vcf_loader.FORMATS
    out = home / "output" / "alice" / "child"
    out.mkdir(parents=True)
    # What normalization recorded is what the file was read as: it speaks before the file's head.
    (out / restoration.VCF_FACET_NAME).write_text(json.dumps({"input_format": "ancestrydna", "input_kind": "chip"}))
    listed = next(s for s in client.get("/api/samples").json()["samples"] if s["sample_id"] == "alice/child")
    assert (listed["input_format"], listed["input_kind"]) == ("ancestrydna", "chip")
    # A record from before the keys existed says nothing of the format: the head is read, as before normalization.
    (out / restoration.VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "GRCh38", "callset_type": "wgs"}))
    listed = next(s for s in client.get("/api/samples").json()["samples"] if s["sample_id"] == "alice/child")
    assert listed["input_kind"] == "sequencing"


@pytest.mark.parametrize("name,body,said", [
    ("notes.txt", b"Shopping list\n- milk\n", "notes.txt is not a genotype file"),
    ("table.txt", b"gene\tscore\nAPOE\t1.5\n", "table.txt is not a genotype file"),
    ("photos.zip", b"PK\x05\x06" + b"\x00" * 18, "photos.zip"),          # an empty archive
    ("genome.csv", b"rsid,chromosome,position,genotype\n", "not taken by its name"),
    ("genome.bam", b"BAM\x01", "not taken by its name"),
])
def test_a_file_that_is_no_genotype_file_is_refused_with_a_sentence_and_not_kept(
        client: TestClient, home: Path, name: str, body: bytes, said: str) -> None:
    refused = client.post("/api/users/alice/samples", files={"file": (name, body, "text/plain")})
    assert refused.status_code == 400, refused.text
    detail = refused.json()["detail"]
    assert said in detail and "23andMe" in detail and "VCF" in detail and "Error" not in detail
    folder = home / "input" / "alice"
    assert not folder.exists() or not any(folder.iterdir())
    assert client.get("/api/samples", params={"user": "alice"}).json()["samples"] == []


def test_a_chip_layout_not_run_here_is_refused_by_name_on_upload(client: TestClient, home: Path, tmp_path: Path) -> None:
    bare = chip_files.write_chip(tmp_path / "bare.txt", "23andme", preamble=False).read_bytes()
    refused = client.post("/api/users/alice/samples", files={"file": ("bare.txt", bare, "text/plain")})
    assert refused.status_code == 400 and "not been run with" in refused.json()["detail"]


def test_one_sample_has_one_file_whatever_its_name(client: TestClient, home: Path, tmp_path: Path) -> None:
    raw = _chip_bytes(tmp_path, "23andme")
    assert client.post("/api/users/alice/samples", files={"file": ("me.vcf", VCF_BYTES, "text/plain")}).status_code == 201
    for replace in ("false", "true"):
        second = client.post(f"/api/users/alice/samples?replace={replace}", files={"file": ("me.txt", raw, "text/plain")})
        assert second.status_code == 409 and "me.vcf" in second.json()["detail"]
    assert sorted(p.name for p in (home / "input" / "alice").iterdir()) == ["me.vcf"]


def test_a_zenodo_record_s_chip_export_is_taken_and_its_readme_is_not(client: TestClient, home: Path, tmp_path: Path,
                                                                      zenodo: FakeZenodo) -> None:
    raw = _chip_bytes(tmp_path, "ancestrydna")
    zenodo.add("31", {"README.txt": b"What this record holds.", "AncestryDNA.txt": raw})
    done = _import("alice", "31")
    assert (done.status, done.samples[0].sample_id) == ("succeeded", "alice/AncestryDNA"), done.samples[0].error
    assert sorted(p.name for p in (home / "input" / "alice").iterdir()) == ["AncestryDNA.txt"]
    listed = next(s for s in catalog.list_samples("alice").samples if s.sample == "AncestryDNA")
    assert (listed.input_format, listed.input_kind) == ("ancestrydna", "chip")
    # A VCF in the record is taken before any chip-named file, as before.
    zenodo.add("32", {"notes.txt": raw, "genome.vcf": VCF_BYTES})
    assert _import("bob", "32").samples[0].sample_id == "bob/genome"


def test_a_stray_text_file_in_the_input_folder_is_no_sample_and_a_chip_export_is(home: Path, tmp_path: Path) -> None:
    folder = home / "input" / "alice"
    folder.mkdir(parents=True)
    (folder / "notes.txt").write_text("not a genome", encoding="utf-8")
    (folder / "archive.zip").write_bytes(b"not a zip")
    (folder / ".hidden.txt").write_bytes(_chip_bytes(tmp_path, "23andme"))
    (folder / "chip.txt").write_bytes(_chip_bytes(tmp_path, "23andme"))
    (folder / "genome.vcf").write_bytes(VCF_BYTES)
    assert [p.name for p in input_formats.sample_files(folder)] == ["chip.txt", "genome.vcf"]
    assert {s.sample_id for s in catalog.list_samples("alice").samples} == {"alice/chip", "alice/genome"}
    assert set(annotation_utils.discover_vcf_partitions(verbose=False)) == {"alice/chip", "alice/genome"}   # Dagster's


def test_the_quality_view_of_a_chip_counts_reference_genotypes_apart_and_calls_it_a_chip(
        client: TestClient, home: Path, tmp_path: Path) -> None:
    inputs = chip_files.write_store(tmp_path / "ref")
    path = home / "input" / "alice" / "chip.txt"
    chip_files.write_chip(path, "23andme")
    result = normalize_vcf(path, QualityFilters(pass_filters=["PASS", "."], min_depth=10), home / "output" / "alice" / "chip",
                           run_tag="t", liftover=inputs)
    qc = client.get("/api/samples/alice/chip/qc").json()
    assert (qc["status"], qc["input_format"], qc["input_kind"], qc["callset_scope"]) == ("ready", "23andme", "chip", "chip")
    assert "genotyping chip" in qc["callset_scope_reason"] and qc["lifted_from"] == "GRCh37"
    assert qc["chip"] == result.chip
    assert qc["calls"] == result.row_count == qc["reference_calls"] + qc["snvs"]
    # The chip's most common row is the reference genotype: read, and no variant of any kind.
    assert qc["reference_calls"] == result.chip["reference_genotypes"] > 0
    hom_alt = sum(1 for probe in chip_files.PROBES if probe.kind == "hom_alt")       # the fixture's own count
    assert (qc["other_variants"], qc["indels"], qc["homozygous_alt"]) == (0, 0, hom_alt)
    assert qc["depth"]["stated"] == 0 and qc["depth"]["median"] is None             # a chip states no depth
    preview = client.get("/api/samples/alice/chip/input", params={"filter": "alt:eq:", "limit": 1000}).json()
    assert preview["table"]["total"] == qc["reference_calls"]                       # the same rows, as the page shows them


def test_a_deleted_sample_leaves_its_outputs_and_shows_as_missing_in_its_cohorts(client: TestClient,
                                                                                 home: Path) -> None:
    reports = add_sample(home, "alice", "s1.vcf", reports=("r.html",))
    add_sample(home, "alice", "s2.vcf")
    cohort = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1", "alice/s2"]}).json()
    assert cohort["missing"] == []

    assert client.delete("/api/samples/alice/s1").status_code == 204
    assert not (home / "input" / "alice" / "s1.vcf").exists()
    assert (reports / "r.html").exists()                             # outputs stay
    after = client.get(f"/api/users/alice/cohorts/{cohort['cohort_id']}").json()
    assert (after["members"], after["missing"], after["not_downloaded"]) == (["alice/s1", "alice/s2"], ["alice/s1"], [])
    stored = json.loads(cohorts.cohorts_path("alice").read_text(encoding="utf-8"))
    assert all("missing" not in c for c in stored["cohorts"])
    assert client.delete("/api/samples/alice/s1").status_code == 404
    assert client.delete("/api/samples/alice/%2e%2e").status_code in (400, 404)
    assert (home / "input" / "alice" / "s2.vcf").exists()


def _prepared(home: Path, user: str, sample: str) -> Path:
    """A listed sample with a normalized parquet (its bytes do not matter: the cache keys on size and time)."""
    add_sample(home, user, f"{sample}.vcf")
    folder = home / "output" / user / sample
    (folder / "user_vcf_normalized.parquet").write_bytes(b"PAR1" + sample.encode() + b"PAR1")
    return folder


class _FakeScorer:
    """Scores each id at a percentile derived from the id and the ancestry; counts what it was asked."""

    def __init__(self) -> None:
        self.asked: list[list[str]] = []

    def __call__(self, normalized: Path, pgs_ids: list[str], ancestry: str) -> list[dict]:
        self.asked.append(list(pgs_ids))
        return [{"pgs_id": i, "percentile": float(int(i[-2:]) + len(ancestry)), "percentile_reliable": True,
                 "percentile_caveat": "", "match_rate": 0.9, "trait_reported": f"trait {i}",
                 "curation_status": "resolved", "higher_percentile_means": "higher risk"} for i in pgs_ids
                if i not in ("PGS999999", "PGS888888")] + [
            {"pgs_id": i, module_prs.UNSCORED_KEY: "scoring file not found"} for i in pgs_ids if i == "PGS888888"]


def test_scores_are_cached_one_file_per_id_and_scored_again_only_when_stale(home: Path) -> None:
    folder = _prepared(home, "alice", "s1")
    scorer = _FakeScorer()
    first = module_prs.score_ids_cached(folder, ["PGS000018", "PGS000011"], "EUR", scorer)
    assert set(first.rows) == {"PGS000018", "PGS000011"} and scorer.asked == [["PGS000018", "PGS000011"]]
    assert first.unscored == {}
    again = module_prs.score_ids_cached(folder, ["pgs000011", "PGS000013", "PGS999999", "PGS888888"], "EUR", scorer)
    assert scorer.asked[-1] == ["PGS000013", "PGS999999", "PGS888888"]    # only what was not cached
    assert set(again.rows) == {"PGS000011", "PGS000013"}                   # an unscored id is left out, with why
    assert again.unscored == {"PGS999999": "the scorer returned no result for it",
                              "PGS888888": "scoring file not found"}
    assert module_prs.cached_score(folder, "PGS888888") is None            # a failure is never cached
    assert again.rows["PGS000011"] == first.rows["PGS000011"]
    module_prs.score_ids_cached(folder, ["PGS000011"], "AFR", scorer)      # another ancestry: scored again
    assert scorer.asked[-1] == ["PGS000011"]
    normalized = folder / "user_vcf_normalized.parquet"
    normalized.write_bytes(normalized.read_bytes() + b"x")                  # the file changed: every cache is stale
    assert module_prs.cached_score(folder, "PGS000018") is None
    with pytest.raises(FileNotFoundError):
        module_prs.score_ids_cached(home / "output" / "alice" / "absent", ["PGS000018"], "EUR", scorer)


def test_just_prs_s_failure_reaches_the_scorer_s_rows_with_its_words(monkeypatch: pytest.MonkeyPatch,
                                                                    tmp_path: Path) -> None:
    """report-ui-builder, 2026-12-22: PGS000027 ended a cohort job "succeeded" with nothing but the id's absence."""
    class FailingCatalog:
        def __init__(self, cache_dir: object) -> None:
            pass

        def prepare_reference_universe(self, genome_build: str) -> None:
            return None

        def compute_prs_batch(self, normalized: Path, pgs_ids: list[str], **kwargs: object) -> PRSBatchResult:
            return PRSBatchResult(outcomes=[PRSBatchOutcome(pgs_id="PGS000027", status="failed",
                                                            error="HTTP 404 for the scoring file")])

        def best_performance(self) -> pl.LazyFrame:
            return pl.LazyFrame()

    monkeypatch.setattr(module_prs, "PRSCatalog", FailingCatalog)
    monkeypatch.setattr(module_prs, "_genotypes", lambda normalized, off_panel=None: pl.LazyFrame())
    monkeypatch.setattr(module_prs, "callset_scope", lambda normalized: (module_prs.CallsetScope.WGS, ""))
    rows = module_prs.just_prs_scorer(tmp_path / "n.parquet", ["PGS000027", "PGS000028"], "EUR")
    assert rows == [{"pgs_id": "PGS000027", module_prs.UNSCORED_KEY: "HTTP 404 for the scoring file"},
                    {"pgs_id": "PGS000028", module_prs.UNSCORED_KEY: "just-prs returned no result for it"}]


def test_a_cohort_prs_job_scores_each_person_and_the_table_shows_where_each_cell_came_from(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Anton, 2026-12-21: a cohort has the same parts as a sample, polygenic scores among them."""
    monkeypatch.setattr(jobs, "create_prs_job", jobs.new_prs_job)
    scorer = _FakeScorer()
    monkeypatch.setattr(module_prs, "just_prs_scorer", scorer)
    monkeypatch.setattr(prs_assets, "sample_ancestry", lambda folder: {"superpopulation": "EUR", "confidence": 0.95})
    _, s2 = _prepared(home, "alice", "s1"), _prepared(home, "alice", "s2")
    add_sample(home, "alice", "raw.vcf")                                    # listed, never annotated
    (s2 / "prs_results.json").write_text(json.dumps([{"pgs_id": "PGS000777", "percentile": 12.5,
                                                      "trait_reported": "from the tab"}]), encoding="utf-8")
    cohort = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1", "alice/s2"]}).json()
    url = f"/api/users/alice/cohorts/{cohort['cohort_id']}/prs"

    assert client.post(url, json={"pgs_ids": ["PGS18"]}).status_code == 400
    started = client.post(url, json={"pgs_ids": ["pgs000018", "PGS000018", "PGS999999"]})
    assert started.status_code == 202, started.text
    record = jobs.read_job(started.json()["job_id"])
    assert record.kind == "prs" and record.prs.pgs_ids == ["PGS000018", "PGS999999"]
    done = prs_worker.run_prs(jobs.job_dir(record.job_id))
    assert done.status == "partial"                                      # one requested id could not be scored
    assert [s.error for s in done.samples] == ["not scored: PGS999999 (the scorer returned no result for it)"] * 2

    table = client.get(url).json()
    assert table["members"] == ["alice/s1", "alice/s2"] and table["not_ready"] == {}
    by_id = {row["pgs_id"]: row for row in table["scores"]}
    assert set(by_id) == {"PGS000018", "PGS000777"}
    assert [by_id["PGS000018"]["results"][m]["source"] for m in table["members"]] == ["cohort", "cohort"]
    assert by_id["PGS000018"]["results"]["alice/s1"]["ancestry"] == "EUR"
    assert by_id["PGS000018"]["higher_percentile_means"] == "higher risk"
    assert by_id["PGS000777"]["results"]["alice/s1"] is None
    assert by_id["PGS000777"]["results"]["alice/s2"]["source"] == "prs_tab"
    assert by_id["PGS000777"]["results"]["alice/s2"]["percentile"] == 12.5

    add_sample(home, "alice", "s1.vcf")                                    # one genome alone, as a cohort of one
    alone = client.post("/api/samples/alice/s1/prs", json={"pgs_ids": ["PGS000011"]})
    assert alone.status_code == 202, alone.text
    assert prs_worker.run_prs(jobs.job_dir(alone.json()["job_id"])).status == "succeeded"
    assert "PGS000011" in {r["pgs_id"] for r in client.get("/api/samples/alice/s1/prs").json()["scores"]}

    # A member whose file nothing has read yet is scored too, its file read first; one not on this machine is refused.
    with_raw = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1", "alice/raw"]}).json()
    scoring = client.post(f"/api/users/alice/cohorts/{with_raw['cohort_id']}/prs", json={"pgs_ids": ["PGS000018"]})
    assert [(s["sample_id"], s["status"]) for s in scoring.json()["samples"]] == [("alice/s1", "queued"), ("alice/raw", "queued")]
    assert client.get(f"/api/users/alice/cohorts/{with_raw['cohort_id']}/prs").json()["not_ready"].keys() == {"alice/raw"}
    for vcf in (home / "input" / "alice").glob("raw.vcf*"):
        vcf.unlink()
    refused = client.post(f"/api/users/alice/cohorts/{with_raw['cohort_id']}/prs", json={"pgs_ids": ["PGS000018"]})
    assert refused.status_code == 400 and "alice/raw" in refused.json()["detail"]


def _distributions(pgs_ids: list[str]) -> pl.DataFrame:
    """A reference panel as just-prs serves it, for the given ids: each superpopulation at mean 0, sd 1."""
    rows = [{"pgs_id": i, "superpopulation": sp, "mean": 0.0, "std": 1.0, "name": f"model {i}",
             "trait_reported": "Coronary artery disease", "n_variants": 100, "auroc_estimate": 0.6}
            for i in pgs_ids for sp in ("AFR", "AMR", "EAS", "EUR", "SAS")]
    return pl.DataFrame(rows)


def _chart_points(spec: dict) -> list[dict]:
    """Every inline data row of a Vega-Lite spec, at any depth."""
    found: list[dict] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "values" and isinstance(value, list):
                    found.extend(v for v in value if isinstance(v, dict))
                else:
                    walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)
    walk(spec)
    walk(spec.get("datasets", {}))
    return found


def test_a_cohort_s_scores_come_grouped_by_trait_and_chart_as_the_prs_tab_draws_them(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Anton, 2026-12-22: "The prs must render with proper distribution charts like it did with just prs ui and vega,
    with by trait distribution by default"."""
    def scorer(normalized: Path, pgs_ids: list[str], ancestry: str) -> list[dict]:
        person = normalized.parent.name
        return [{"pgs_id": i, "percentile": 50.0, "percentile_reliable": True, "percentile_caveat": "",
                 "match_rate": 0.9, "trait_reported": f"reported {i}", "curation_status": "resolved",
                 "higher_percentile_means": "higher risk", "quality_label": "Moderate",
                 "score": 2.5 if person == "s1" else -1.5, "z_score": 2.5 if person == "s1" else -1.5,
                 "concept_label": "Coronary artery disease" if i != "PGS000004" else "Breast cancer"}
                for i in pgs_ids]
    monkeypatch.setattr(cohort_prs, "distributions", lambda: _distributions(["PGS000010", "PGS000018"]))
    for sample in ("s1", "s2"):
        module_prs.score_ids_cached(_prepared(home, "alice", sample), ["PGS000004", "PGS000010", "PGS000018"],
                                    "EUR", scorer)
    cohort = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1", "alice/s2"]}).json()
    url = f"/api/users/alice/cohorts/{cohort['cohort_id']}/prs"

    table = client.get(url).json()
    assert table["traits"] == [{"label": "Breast cancer", "pgs_ids": ["PGS000004"], "axis": ""},
                               {"label": "Coronary artery disease", "pgs_ids": ["PGS000010", "PGS000018"], "axis": ""}]
    cell = {r["pgs_id"]: r for r in table["scores"]}["PGS000010"]["results"]["alice/s1"]
    assert (cell["score"], cell["z_score"], cell["quality_label"]) == (2.5, 2.5, "Moderate")

    chart = client.get(f"{url}/chart", params={"pgs_ids": "PGS000010,pgs000018"})
    assert chart.status_code == 200, chart.text
    spec = chart.json()
    assert spec["$schema"].startswith("https://vega.github.io/schema/vega-lite/") and spec["width"] == "container"
    points = [p for p in _chart_points(spec) if p.get("pgs_id") in {"PGS000010", "PGS000018"} and "sample" in p]
    assert {(p["sample"], p["pgs_id"]) for p in points} == {
        (s, i) for s in ("s1", "s2") for i in ("PGS000010", "PGS000018")}
    assert {p["sample"]: round(p["z_score"], 6) for p in points} == {"s1": 2.5, "s2": -1.5}

    summary = client.get(f"{url}/summary", params={"pgs_ids": "PGS000010,PGS000018"}).json()
    assert [p["member"] for p in summary["people"]] == ["alice/s1", "alice/s2"]
    assert all((p["n_models"], p["median_percentile"]) == (2, 50.0) for p in summary["people"])
    assert all(p["most_reliable"] in {"PGS000010", "PGS000018"} for p in summary["people"])
    assert client.get(f"{url}/summary", params={"pgs_ids": "PGS18"}).status_code == 422
    nothing = client.get(f"{url}/chart", params={"pgs_ids": "PGS000004"})     # scored, but no reference panel
    assert nothing.status_code == 422 and "PGS000004" in nothing.json()["detail"]
    # A panel for other ancestries only: just-prs raises for the drawn one; a 422, never a 500 (Anton's machine).
    monkeypatch.setattr(cohort_prs, "distributions",
                        lambda: _distributions(["PGS000010"]).filter(pl.col("superpopulation") != "EUR"))
    elsewhere = client.get(f"{url}/chart", params={"pgs_ids": "PGS000010"})
    assert elsewhere.status_code == 422 and "EUR" in elsewhere.json()["detail"]
    monkeypatch.setattr(cohort_prs, "distributions", lambda: _distributions(["PGS000010", "PGS000018"]))
    # A row naming its panel "European" (just-prs writes either) is drawn on EUR; an id with no curve is left out
    # of the chart, never the whole chart failing for it (just-dna-curation, 2026-12-23: PGS002847).
    named_panel = {"PGS000010": "European", "PGS000018": "European"}
    real_rows = cohort_prs._member_rows
    monkeypatch.setattr(cohort_prs, "_member_rows", lambda members, *basis: {
        m: {i: ({**row, "reference_panel_ancestry": named_panel.get(i, "European"), "ancestry": None}, src)
            for i, (row, src) in rows.items()} for m, rows in real_rows(members, *basis).items()})
    monkeypatch.setattr(cohort_prs, "distributions", lambda: _distributions(["PGS000010"]))
    partial_chart = client.get(f"{url}/chart", params={"pgs_ids": "PGS000010,PGS000018"})
    assert partial_chart.status_code == 200, partial_chart.text
    drawn = {p["pgs_id"] for p in _chart_points(partial_chart.json()) if "sample" in p and p.get("pgs_id")}
    assert drawn == {"PGS000010"}
    monkeypatch.setattr(cohort_prs, "_member_rows", real_rows)
    monkeypatch.setattr(cohort_prs, "distributions", lambda: _distributions(["PGS000010", "PGS000018"]))
    assert client.get(f"{url}/chart", params={"pgs_ids": "PGS18"}).status_code == 422
    assert client.get(f"{url}/chart", params={"pgs_ids": ","}).status_code == 422
    assert client.get("/api/users/alice/cohorts/c-00000000/prs/chart", params={"pgs_ids": "PGS000010"}).status_code == 404

    add_sample(home, "alice", "s1.vcf")                                  # a sample's own view: a cohort of one
    alone = client.get("/api/samples/alice/s1/prs").json()
    assert alone["members"] == ["alice/s1"] and alone["traits"] == table["traits"]
    one = client.get("/api/samples/alice/s1/prs/chart", params={"pgs_ids": "PGS000010"})
    assert one.status_code == 200, one.text
    assert {p["z_score"] for p in _chart_points(one.json()) if p.get("pgs_id") == "PGS000010" and "z_score" in p} == {2.5}
    assert client.get("/api/samples/alice/nope/prs").status_code == 404

    named = client.get(f"{url}/chart", params={"pgs_ids": "PGS000010", "names": ["Alice", "Bob"]})
    assert named.status_code == 200, named.text                 # the names the UI shows, in member order
    assert {p["sample"] for p in _chart_points(named.json()) if p.get("pgs_id") == "PGS000010" and "sample" in p} == {
        "Alice", "Bob"}
    for names in (["Alice"], ["Alice", "Alice"], ["Alice", " "]):
        assert client.get(f"{url}/chart", params={"pgs_ids": "PGS000010", "names": names}).status_code == 422


def test_models_that_point_opposite_ways_are_brought_onto_one_axis_before_the_median(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Chronotype on a real genome, 2026-12-30: saved rows held no polarity, so the median mixed "more evening" with
    "more morning" models and unreviewed ones, and one model's wording was put over it."""
    own = {"PGS000010": 90.0, "PGS000018": 30.0, "PGS000019": 77.0}

    def scorer(normalized: Path, pgs_ids: list[str], ancestry: str) -> list[dict]:
        return [{"pgs_id": i, "percentile": own[i], "match_rate": 0.9, "trait_reported": "Chronotype", "score": 1.0,
                 "z_score": (own[i] - 50) / 25, "quality_label": "High", "curation_status": "", "concept_label": "Chronotype",
                 "higher_percentile_means": "", "reference_panel_ancestry": "EUR"} for i in pgs_ids]

    def direction(status: str, polarity: int, means: str) -> dict:
        return {"curation_status": status, "polarity": polarity, "higher_percentile_means": means, "valence": "neutral",
                "cluster": "sleep.chronotype", "concept_label": "Chronotype", "axis": "more of a morning person"}
    monkeypatch.setattr(cohort_prs, "distributions", lambda: _distributions(list(own)))
    monkeypatch.setattr(cohort_prs, "curated_directions", lambda ids: {
        "PGS000010": direction("resolved", -1, "more evening"), "PGS000018": direction("resolved", 1, "more morning"),
        "PGS000019": direction("in_review", 1, "more morning")})
    module_prs.score_ids_cached(_prepared(home, "alice", "s1"), list(own), "EUR", scorer)
    add_sample(home, "alice", "s1.vcf")

    table = client.get("/api/samples/alice/s1/prs").json()
    assert table["traits"] == [{"label": "Chronotype", "pgs_ids": sorted(own), "axis": "more of a morning person"}]
    cells = {s["pgs_id"]: s["results"]["alice/s1"] for s in table["scores"]}
    assert {i: c["percentile"] for i, c in cells.items()} == own                       # each model's own number stays
    assert {i: c["axis_percentile"] for i, c in cells.items()} == {"PGS000010": 100 - own["PGS000010"],
                                                                 "PGS000018": own["PGS000018"], "PGS000019": None}
    assert {i for i, c in cells.items() if c["not_counted"]} == {"PGS000019"}

    person = client.get("/api/samples/alice/s1/prs/summary", params={"pgs_ids": ",".join(own)}).json()["people"][0]
    counted = sorted(c["axis_percentile"] for c in cells.values() if c["axis_percentile"] is not None)
    assert person["median_percentile"] == sum(counted) / len(counted)                 # the row and the card agree
    assert (person["n_counted"], person["n_models"], person["turned"]) == (2, 3, ["PGS000010"])
    assert person["axis"] == "more of a morning person"
    assert [m["pgs_id"] for m in person["not_counted"]] == ["PGS000019"]
    chart = client.get("/api/samples/alice/s1/prs/chart", params={"pgs_ids": ",".join(own)})
    drawn = {p["pgs_id"]: p["z_score"] for p in _chart_points(chart.json()) if p.get("pgs_id") in own and "z_score" in p}
    assert drawn["PGS000010"] == -(own["PGS000010"] - 50) / 25 and drawn["PGS000018"] == (own["PGS000018"] - 50) / 25


def test_two_details_saved_at_the_same_time_are_both_kept(client: TestClient, home: Path) -> None:
    """Each save writes the whole record back, so of two started together the slower lost the other's field."""
    client.post("/api/users/alice/samples", files={"file": ("s1.vcf", VCF_BYTES, "text/plain")})
    changes = {"sex": "Female", "tissue": "Saliva", "study_name": "S", "subject_id": "P1", "birth_date": "1990-03-04"}
    with ThreadPoolExecutor(len(changes)) as pool:
        list(pool.map(lambda c: samples_store.write_details("alice/s1", samples_store.SampleDetailsChange(**{c[0]: c[1]})),
                      changes.items()))
    saved = client.get("/api/samples/alice/s1/details").json()
    assert {k: saved[k] for k in changes} == changes


def test_sample_details_changed_over_http_keep_what_was_saved_before(
        client: TestClient, home: Path) -> None:
    """Both UIs share one record (`user_vcf_source`): a change to some fields must keep the rest, either side's."""
    client.post("/api/users/alice/samples", files={"file": ("s1.vcf", VCF_BYTES, "text/plain")})
    with DagsterInstance.get() as instance:                          # a save the previous interface made
        uploaded = instance.fetch_materializations(AssetKey("user_vcf_source"), limit=1).records[0]
        kept_path = uploaded.asset_materialization.metadata["path"].value
        instance.report_runless_asset_event(AssetMaterialization(asset_key="user_vcf_source", partition="alice/s1",
            metadata={"path": MetadataValue.path(kept_path), "sex": MetadataValue.text("Female"),
                      "tissue": MetadataValue.text("Blood"), "custom_metadata": MetadataValue.json({"cohort": "A"}),
                      "custom/cohort": MetadataValue.text("A"), "saved_from": MetadataValue.text("previous interface")}))
    assert client.get("/api/samples/alice/s1/details").json() == {
        "species": "", "reference_genome": "", "subject_id": "", "sex": "Female", "birth_date": "", "tissue": "Blood",
        "study_name": "", "vcf_sample": "",
        "notes": "", "custom_fields": {"cohort": "A"},
        # Family labels: a record written before them reads as empty (tests/test_api_kinship.py).
        "family_id": "", "family_role": "", "family_note": "", "father": "", "mother": ""}

    changed = client.patch("/api/samples/alice/s1/details", json={"notes": " Twin of s2 ", "tissue": "Saliva",
                                                                      "birth_date": "1990-03-04"}).json()
    assert client.patch("/api/samples/alice/s1/details", json={"birth_date": "04.03.1990"}).status_code == 422
    assert (changed["sex"], changed["tissue"], changed["notes"], changed["custom_fields"]) == (
        "Female", "Saliva", "Twin of s2", {"cohort": "A"})
    with DagsterInstance.get() as instance:                          # what is on record
        latest = instance.fetch_materializations(AssetKey("user_vcf_source"), limit=1).records[0].asset_materialization
    seen = {key: value.value for key, value in latest.metadata.items()}
    assert (seen["sex"], seen["tissue"], seen["description"], seen["path"]) == ("Female", "Saliva", "Twin of s2", kept_path)
    assert changed["birth_date"] == seen["birth_date"] == "1990-03-04"

    # The form sends its own fields whole: one added is there, one left out is gone.
    own = {"Sequenced by": "Lab ü", "empty": ""}
    assert client.patch("/api/samples/alice/s1/details", json={"custom_fields": own}).json()["custom_fields"] == own
    assert client.get("/api/samples/alice/s1/details").json()["custom_fields"] == own
    with DagsterInstance.get() as instance:
        latest = instance.fetch_materializations(AssetKey("user_vcf_source"), limit=1).records[0].asset_materialization
    assert "custom/cohort" not in latest.metadata

    assert client.patch("/api/samples/alice/s1/details", json={"sex": "x" * 201}).status_code == 422
    assert client.get("/api/samples/alice/nope/details").status_code == 404
    assert client.patch("/api/samples/alice/nope/details", json={"notes": "x"}).status_code == 404


def test_the_sample_listing_names_each_file_s_analysed_and_declared_build_its_lift_and_its_species(
        client: TestClient, home: Path) -> None:
    """Anton, 2026-12-22: the editor must show a lifted file as lifted; the listing said GRCh38 for every upload."""
    for name in ("old.vcf", "plain.vcf"):
        client.post("/api/users/alice/samples", files={"file": (name, VCF_BYTES, "text/plain")})

    def listed() -> dict[str, dict]:
        return {s["sample"]: s for s in client.get("/api/samples", params={"user": "alice"}).json()["samples"]}

    before = listed()                                                # nothing declared, nothing normalized
    assert {k: before["old"][k] for k in ("analysed_build", "lifted_from", "declared_build", "species")} == dict.fromkeys(
        ("analysed_build", "lifted_from", "declared_build", "species"))
    assert before["old"]["reference_genome"] == "GRCh38"

    client.patch("/api/samples/alice/old/details", json={"reference_genome": "GRCh37", "species": "Homo sapiens"})
    declared = listed()["old"]                                       # declared, not yet normalized: the declared build
    assert (declared["declared_build"], declared["analysed_build"], declared["reference_genome"], declared["species"]) == (
        "GRCh37", None, "GRCh37", "Homo sapiens")

    folder = home / "output" / "alice" / "old"                      # normalization lifted it, as its facet record says
    folder.mkdir(parents=True, exist_ok=True)
    (folder / restoration.VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "GRCh38", "lifted_from": "GRCh37"}))
    lifted = listed()
    assert (lifted["old"]["analysed_build"], lifted["old"]["lifted_from"], lifted["old"]["declared_build"],
            lifted["old"]["reference_genome"]) == ("GRCh38", "GRCh37", "GRCh37", "GRCh38")
    assert (lifted["plain"]["lifted_from"], lifted["plain"]["species"]) == (None, None)   # one sample's record is its own

    # A prepared copy whose record names no build (written before the rows were asked, GitHub issue 57) is
    # never shown as GRCh38: nothing says it is.
    plain = home / "output" / "alice" / "plain"
    plain.mkdir(parents=True, exist_ok=True)
    (plain / restoration.VCF_FACET_NAME).write_text(json.dumps({"assembly_label": None}))
    unnamed = listed()["plain"]
    assert (unnamed["analysed_build"], unnamed["declared_build"], unnamed["reference_genome"]) == (None, None, "unknown")


def _prs_catalog_or_skip() -> tuple:
    """just-prs's catalog as the routes read it, downloaded where this machine has none; skipped without a network."""
    try:
        return prs_catalog.catalog()
    except prs_catalog.CatalogUnavailable as missing:
        pytest.skip(str(missing))


def test_the_score_picker_works_on_a_computer_that_never_scored_anything(
        client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The picker read the reference distributions without ever downloading them, so on a new computer it answered
    500 until something had been scored (2026-12-29). Now it fetches them; without a network it says so in words,
    and the next request tries again. just-prs is the real one, with its two downloads replaced."""
    online, pulls = False, []

    def pull(catalog: PRSCatalog, panel: str) -> Optional[Path]:
        pulls.append(online)
        if not online:
            return None
        catalog.percentiles_dir.mkdir(parents=True, exist_ok=True)
        target = catalog.percentiles_dir / f"{panel}_distributions.parquet"
        pl.DataFrame({"pgs_id": ["PGS000001"], "superpopulation": ["EUR"], "mean": [0.0], "std": [1.0], "n": [500],
                      "median": [0.0], "p5": [-1.6], "p25": [-0.7], "p75": [0.7], "p95": [1.6]}).write_parquet(target)
        return target

    listed = pl.DataFrame({
        "pgs_id": ["PGS000001", "PGS000002"], "name": ["one", "two"], "trait_reported": ["Height", "Height"],
        "trait_efo": ["body height", "body height"], "concept_label": ["", ""], "n_variants": [10, 20],
        "quality_label": ["High", "High"], "curation_status": ["", ""], "higher_percentile_means": ["", ""]})
    monkeypatch.setenv("PRS_CACHE_DIR", str(tmp_path / "never-used"))
    monkeypatch.setattr(PRSCatalog, "_pull_reference", pull)
    monkeypatch.setattr(PRSCatalog, "search", lambda self, query, genome_build: listed.lazy())
    for name in ("_CATALOG", "_WITH_REFERENCE", "_DISTRIBUTIONS"):
        monkeypatch.setattr(prs_catalog, name, None)

    for route in ("/api/prs/scores", "/api/prs/traits"):
        refused = client.get(route)
        assert refused.status_code == 503
        assert "could not be downloaded" in refused.json()["detail"] and str(tmp_path) not in refused.text
    online = True
    found = client.get("/api/prs/scores")
    assert found.status_code == 200
    assert {s["pgs_id"]: s["percentile_available"] for s in found.json()["scores"]} == {"PGS000001": True, "PGS000002": False}
    assert client.get("/api/prs/scores").status_code == 200
    assert pulls.count(True) == 1 and pulls.count(False) == 2


def test_an_unreachable_score_list_is_said_and_never_kept(
        client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The list of scores comes from another server than the distributions: its failure reads the same."""
    monkeypatch.setattr(prs_catalog, "_with_reference", lambda built: frozenset({"PGS000001"}))

    def unreachable(self: PRSCatalog, query: str, genome_build: str) -> pl.LazyFrame:
        raise FileNotFoundError("https://ftp.ebi.ac.uk/pub/databases/spot/pgs/metadata/pgs_all_metadata_scores.csv")

    monkeypatch.setattr(PRSCatalog, "search", unreachable)
    for name in ("_CATALOG", "_WITH_REFERENCE"):
        monkeypatch.setattr(prs_catalog, name, None)
    refused = client.get("/api/prs/scores")
    assert refused.status_code == 503 and "Check the internet connection" in refused.json()["detail"]
    assert prs_catalog._CATALOG is None


def test_the_score_picker_searches_the_catalog_as_the_prs_tab_does(client: TestClient) -> None:
    """Expected sets come from just-prs's own search on the same catalog, never from counts read off the data."""
    prs, with_reference = _prs_catalog_or_skip()
    expected = set(prs.search("coronary", genome_build=prs_catalog.GENOME_BUILD).select("pgs_id").collect()["pgs_id"])
    if not expected:
        pytest.skip("no PGS Catalog metadata in this cache")
    first = client.get("/api/prs/scores", params={"query": "coronary", "limit": 5}).json()
    assert first["total"] == len(expected) and len(first["scores"]) == min(5, len(expected))
    rest = client.get("/api/prs/scores", params={"query": "coronary", "limit": 500, "offset": 5}).json()
    paged = [r["pgs_id"] for r in first["scores"] + rest["scores"]]
    assert sorted(paged) == sorted(expected) and len(paged) == len(set(paged))          # pages tile the result
    rows = first["scores"] + rest["scores"]
    rank = [("coronary" in (r["trait"] + " " + r["concept"]).lower(), r["curation_status"] == "resolved") for r in rows]
    assert rank == sorted(rank, reverse=True)           # named by trait or concept first, then curated ones
    assert all(r["percentile_available"] == (r["pgs_id"] in with_reference) for r in rows)
    assert all(r["higher_percentile_means"] == "" for r in rows if r["curation_status"] != "resolved")
    listed = set(prs.scores(genome_build=prs_catalog.GENOME_BUILD).select("pgs_id").collect()["pgs_id"])
    synonym = prs.search_pgs_ids("night owl") & listed                                  # quarantined ones are not listed
    if synonym:                                                                         # a concept alias finds it
        found = {r["pgs_id"] for r in client.get("/api/prs/scores", params={"query": "night owl", "limit": 500}).json()["scores"]}
        assert synonym <= found
    height = client.get("/api/prs/scores", params={"query": "height", "limit": 500}).json()["scores"]
    named = [("height" in (r["trait"] + " " + r["concept"]).lower()) for r in height]
    assert named == sorted(named, reverse=True)         # a "height" search opened on BMI scores, matched by other terms
    assert client.get("/api/prs/scores", params={"limit": 0}).status_code == 422


def test_the_trait_picker_groups_the_catalog_as_the_prs_tab_does(client: TestClient) -> None:
    """Anton, 2026-12-22: the old tab let him pick scores by trait. Expected groups are rebuilt from just-prs's rows."""
    prs, with_reference = _prs_catalog_or_skip()
    scores = prs.search("", genome_build=prs_catalog.GENOME_BUILD).collect()
    if scores.is_empty():
        pytest.skip("no PGS Catalog metadata in this cache")
    page = client.get("/api/prs/traits", params={"limit": 500}).json()
    everything = page["traits"] + [t for off in range(500, page["total"], 500) for t in
                                   client.get("/api/prs/traits", params={"limit": 500, "offset": off}).json()["traits"]]
    assert len(everything) == page["total"] == len({t["trait"] for t in everything})
    grouped = [i for t in everything for i in t["pgs_ids"]]
    assert sorted(grouped) == sorted(scores["pgs_id"].to_list())          # every score in exactly one group
    for row in scores.head(50).iter_rows(named=True):                    # the concept, else EFO, else reported
        label = row["concept_label"] or row["trait_efo"] or row["trait_reported"]
        assert row["pgs_id"] in next(t["pgs_ids"] for t in everything if t["trait"] == label)
    assert [t["n_scores"] for t in everything] == sorted((t["n_scores"] for t in everything), reverse=True)
    assert all(t["n_scores"] == len(t["pgs_ids"]) for t in everything)
    assert all(t["n_with_percentile"] == len(set(t["pgs_ids"]) & with_reference) for t in everything)
    matched = set(prs.search("night owl", genome_build=prs_catalog.GENOME_BUILD).select("pgs_id").collect()["pgs_id"])
    found = client.get("/api/prs/traits", params={"query": "night owl", "limit": 500}).json()["traits"]
    assert {t["trait"] for t in found} == {t["trait"] for t in everything if matched & set(t["pgs_ids"])
                                           or "night owl" in t["trait"].lower()}
    reported = client.get("/api/prs/traits", params={"group_by": "reported", "limit": 1}).json()
    assert reported["total"] == scores.with_columns(
        pl.when(pl.col("trait_reported").fill_null("") != "").then(pl.col("trait_reported"))
        .otherwise(pl.col("trait_efo")).alias("t")).filter(pl.col("t").fill_null("") != "")["t"].n_unique()
    assert client.get("/api/prs/traits", params={"group_by": "nonsense"}).status_code == 422


def test_concurrent_changes_to_one_user_s_cohorts_all_land(home: Path) -> None:
    """The API serves sync routes from a thread pool, so two edits can overlap; none may be lost."""
    workers = 16
    barrier = threading.Barrier(workers)

    def make(index: int) -> str:
        barrier.wait()
        return cohorts.create_cohort("alice", f"c{index}", []).cohort_id

    with ThreadPoolExecutor(max_workers=workers) as pool:
        made = set(pool.map(make, range(workers)))
    assert {c.cohort_id for c in cohorts.read_cohorts("alice").cohorts} == made
    assert len(made) == workers


PROCESS_WRITER = """
import sys
from just_dna_pipelines.lite_mcp import cohorts
for i in range(int(sys.argv[2])):
    cohorts.create_cohort("alice", f"{sys.argv[1]}-{i}", [])
"""


def test_two_processes_changing_one_user_s_cohorts_lose_nothing(home: Path) -> None:
    """`uv run start` runs the MCP server and the API as separate processes; both write cohorts.json (the review,
    2026-12-22: one shared temp name and a per-process lock left unparseable JSON)."""
    per_process = 25
    procs = [subprocess.Popen([sys.executable, "-c", PROCESS_WRITER, name, str(per_process)], env=os.environ.copy())
             for name in ("mcp", "api", "cli")]
    assert [p.wait(timeout=300) for p in procs] == [0, 0, 0]
    names = sorted(c.name for c in cohorts.read_cohorts("alice").cohorts)
    assert names == sorted(f"{n}-{i}" for n in ("mcp", "api", "cli") for i in range(per_process))
    assert not list(cohorts.cohorts_path("alice").parent.glob(".cohorts.json.*.tmp"))


def test_a_broken_cohorts_file_is_named_and_never_written_over(client: TestClient, home: Path) -> None:
    path = cohorts.cohorts_path("alice")
    path.parent.mkdir(parents=True)
    path.write_text('{"cohorts": [', encoding="utf-8")
    for method, url, body in (("GET", "/api/users/alice/cohorts", None),
                              ("POST", "/api/users/alice/cohorts", {"members": []})):
        response = client.request(method, url, json=body)
        assert response.status_code == 409 and "cohorts.json" in response.json()["detail"], response.text
    assert path.read_text(encoding="utf-8") == '{"cohorts": ['


@pytest.mark.parametrize(
    "members",
    [["alice"], ["alice/s1/x"], ["../s1"], ["alice/.."], ["alice/nope"], ["alice/s1", "alice/s1"], ["carol/s1"]],
)
def test_a_cohort_member_that_is_not_one_listed_sample_is_refused(client: TestClient, home: Path, members: list[str]) -> None:
    add_sample(home, "alice", "s1.vcf")
    client.put("/api/users/alice/cohorts/current", json={"members": ["alice/s1"]})
    before = cohorts.cohorts_path("alice").read_bytes()
    for method, url in (("PUT", "/api/users/alice/cohorts/current"), ("POST", "/api/users/alice/cohorts/new")):
        response = client.request(method, url, json={"members": members})
        assert response.status_code == 400, response.text
    assert cohorts.cohorts_path("alice").read_bytes() == before


@pytest.mark.parametrize("user", ["%2e%2e", ".hidden", "a%5Cb"])
def test_a_user_that_is_not_one_path_component_is_refused(client: TestClient, home: Path, user: str) -> None:
    for method, url in (("GET", "cohorts"), ("PUT", "cohorts/current"), ("POST", "cohorts/new"), ("GET", "comparisons")):
        response = client.request(method, f"/api/users/{user}/{url}", json={"members": []})
        assert response.status_code in (400, 404), (method, url, response.status_code)
    assert not any(home.rglob("cohorts.json"))


def test_a_comparison_that_cannot_be_made_starts_no_job(client: TestClient, home: Path) -> None:
    annotated(home, "alice", "s1")
    add_sample(home, "alice", "s2.vcf")                       # listed, never annotated
    cases = [
        ({"samples": ["alice/s1", "alice/s2"], "allow_mismatch": True}, "alice/s2 has no annotations"),   # as they are
        ({"samples": ["alice/s1", "nobody/ghost"]}, "nobody/ghost has no annotations to compare, and its file is not on"),
        ({"samples": ["alice/s1", "alice/s1"]}, "more than once"),
        ({"samples": ["alice/s1", "alice"]}, "is not a sample id"),
        ({"samples": ["alice/s1", "alice/.."]}, "not a valid sample"),
    ]
    for body, reason in cases:
        response = client.post("/api/users/alice/comparisons", json=body)
        assert response.status_code == 400, response.text
        assert reason in response.json()["detail"]
    assert client.post("/api/users/alice/comparisons", json={"samples": ["alice/s1"]}).status_code == 422
    annotated(home, "alice", "s2")
    for labels, reason in ((["A"], "one label per sample"), (["A", "A"], "a label of its own"), (["A", "x/y"], "not a valid label")):
        response = client.post("/api/users/alice/comparisons", json={"samples": ["alice/s1", "alice/s2"], "labels": labels})
        assert response.status_code == 400 and reason in response.json()["detail"]
    assert not (home / "interim" / "lite_mcp" / "jobs").exists()


def _comparison_job(home: Path, versions: tuple[str, str], allow_mismatch: bool = False) -> jobs.JobRecord:
    dirs = [annotated(home, "alice", "s1"), annotated(home, "bob", "s2")]
    return jobs.new_comparison_job(
        ["alice/s1", "bob/s2"],
        jobs.ComparisonRequest(sample_dirs=[str(d) for d in dirs], labels=["Anton", "Livia"],
                               out_dir=str(cohorts.comparisons_dir("alice")), user="alice", allow_mismatch=allow_mismatch),
    )


def test_a_comparison_job_writes_the_report_the_api_lists_and_serves(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker's own function, in this process, so the view models can be fixed; the spawn is tested below."""
    builts = iter([_view_model([("rs1", ["A", "G"]), ("rs2", ["C", "T"])], "1.0.0"),
                   _view_model([("rs1", ["G", "G"])], "1.0.0")])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    record = _comparison_job(home, ("1.0.0", "1.0.0"))
    assert jobs.read_job(record.job_id).status == "queued"

    instance = DagsterInstance.ephemeral()
    done = compare_worker.run_comparison(jobs.job_dir(record.job_id), instance)
    assert done == jobs.read_job(record.job_id)
    assert (done.status, done.error) == ("succeeded", None)
    assert [(s.sample_id, s.status) for s in done.samples] == [("alice/s1", "succeeded"), ("bob/s2", "succeeded")]
    written = Path(done.output_path)
    assert written.parent == home / "output" / "alice" / "comparisons"

    # It is a Dagster run, under the id the job names, which materialized the asset for this group.
    assert record.run_id is None                                    # nothing to link before it starts
    run = instance.get_run_by_id(done.run_id)
    assert (run.job_name, run.status) == (compare_assets.COMPARISON_JOB, DagsterRunStatus.SUCCESS)
    event = instance.get_latest_materialization_event(AssetKey(compare_assets.COMPARISON_ASSET))
    assert event.asset_materialization.partition == "alice/bob/s2+s1" == run.tags["dagster/partition"]
    assert event.asset_materialization.metadata["report_path"].value == str(written)
    assert event.run_id == done.run_id

    view = client.get(f"/api/jobs/{record.job_id}").json()
    assert (view["kind"], view["status"], view["output_path"]) == ("comparison", "succeeded", str(written))
    assert view["run_id"] == done.run_id and [s["run_id"] for s in view["samples"]] == [None, None]
    assert [s["sample_id"] for s in view["samples"]] == ["alice/s1", "bob/s2"]
    assert read_events(client.get(f"/api/jobs/{record.job_id}/events"))[-1] == (
        "end", {"job_id": record.job_id, "status": "succeeded"})

    listed = client.get("/api/users/alice/comparisons").json()
    assert [c["name"] for c in listed] == [written.name]
    manifest = json.loads(written.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    assert listed[0]["labels"] == manifest["labels"] == ["Anton", "Livia"]
    assert listed[0]["samples"] == ["alice/s1", "bob/s2"]           # folders read back as the sample ids compared
    assert listed[0]["modules"] == manifest["modules"] == ["m"]
    assert listed[0]["versions_differ"] == {}
    assert listed[0]["per_person"] == manifest["per_person"] == []    # recorded, and empty: no module shown apart
    served = client.get(listed[0]["url"])
    assert served.status_code == 200 and served.headers["content-type"].startswith("text/html")
    assert served.content == written.read_bytes() and listed[0]["size_bytes"] == len(served.content)
    # The rows are in the page's compressed block, which its grid draws from.
    rows = restore_rows(served.text)
    assert "Different, all read" in rows and "Read for Anton only" in rows and "Different, all read" not in served.text
    assert client.get("/api/users/bob/comparisons").json() == []
    assert client.get(f"/api/users/alice/comparisons/{written.with_suffix('.manifest.json').name}").status_code == 400
    assert client.get("/api/users/alice/comparisons/absent.html").status_code == 404

    # A comparison written before its manifest recorded the sections shown per person says it does not know.
    manifest_path = written.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps({k: v for k, v in manifest.items() if k != "per_person"}), encoding="utf-8")
    assert client.get("/api/users/alice/comparisons").json()[0]["per_person"] is None
    manifest_path.write_text(json.dumps({**manifest, "per_person": ["Drug response"]}), encoding="utf-8")
    assert client.get("/api/users/alice/comparisons").json()[0]["per_person"] == ["Drug response"]


def _installed(monkeypatch: pytest.MonkeyPatch, **versions: str) -> None:
    """The modules installed now, and no others: key to version, the digest following from it."""
    infos = {key: hf_modules.ModuleInfo(name=key, repo_id="r", path="p", manifest_version=version,
                                        manifest_digest=f"sha256:{key}-{version}") for key, version in versions.items()}
    monkeypatch.setattr(version_settling, "MODULE_INFOS", infos)


def _annotated_with(folder: Path, **versions: str) -> None:
    """The manifest an annotation run with these modules leaves in the sample's folder."""
    (folder / "modules" / "manifest.json").write_text(hf_modules.AnnotationManifest(
        user_name=folder.parent.name, sample_name=folder.name, source_vcf="x.vcf",
        modules=[hf_modules.ModuleOutputMapping(module=key, version=version, digest=f"sha256:{key}-{version}")
                 for key, version in versions.items()]).model_dump_json(), encoding="utf-8")


@pytest.fixture
def annotator(home: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, list[str]]]:
    """`run_annotation` replaced by one that records who was annotated with what, and leaves the new manifest."""
    ran: list[tuple[str, list[str]]] = []

    def run(request: AnnotationRequest, instance: DagsterInstance, defs: object, run_id: str) -> AnnotationOutcome:
        ran.append((request.partition_key, request.modules))
        folder = home / "output" / request.partition_key
        (folder / "modules").mkdir(parents=True, exist_ok=True)
        _annotated_with(folder, **{m: version_settling.MODULE_INFOS[m].manifest_version for m in request.modules})
        return AnnotationOutcome(run_id=run_id, success=True, job_name="j", partition_key=request.partition_key,
                                 normalized_reused=True, sample_output_dir=str(folder),
                                 modules_dir=str(folder / "modules"), started_at="t", finished_at="t")

    monkeypatch.setattr(version_settling, "run_annotation", run)
    monkeypatch.setattr(report_logic, "build_report_context",
                        lambda modules_dir, **kw: _view_model([("rs1", ["A", "G"])], json.loads(
                            (Path(modules_dir) / "manifest.json").read_text(encoding="utf-8"))["modules"][0]["version"]))
    return ran


def _compared(home: Path, first: dict[str, str], second: dict[str, str], allow_mismatch: bool = False) -> jobs.JobRecord:
    record = _comparison_job(home, ("", ""), allow_mismatch)
    for folder, versions in zip(record.comparison.sample_dirs, (first, second), strict=True):
        _annotated_with(Path(folder), **versions)
    return compare_worker.run_comparison(jobs.job_dir(record.job_id), DagsterInstance.ephemeral())


def test_samples_on_different_module_versions_are_annotated_again_and_then_compared(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch, annotator: list[tuple[str, list[str]]]
) -> None:
    """Anton, 2026-12-25: his `cancer` 2.0.0 of the retired collection against Livia's 2.1.0 ended the comparison with
    an error telling him to annotate everyone himself. Both are behind the installed store modules here."""
    _installed(monkeypatch, just_dna_seq__cancer="2.1.0", just_dna_seq__coronary="2.4.3", just_dna_seq__sleep="1.0.7")
    done = _compared(home, {"cancer": "2.0.0", "coronary": "2.0.0"},
                     {"cancer": "2.1.0", "coronary": "2.0.0", "just_dna_seq__cancer": "2.1.0", "just_dna_seq__sleep": "1.0.7"})
    assert (done.status, done.error) == ("succeeded", None)
    # Each with its own modules, one entry where two names are one module.
    assert annotator == [("alice/s1", ["just_dna_seq__cancer", "just_dna_seq__coronary"]),
                         ("bob/s2", ["just_dna_seq__cancer", "just_dna_seq__coronary", "just_dna_seq__sleep"])]
    listed = client.get("/api/users/alice/comparisons").json()
    assert [c["versions_differ"] for c in listed] == [{}]
    view = client.get(f"/api/jobs/{done.job_id}").json()
    assert "cancer 2.0.0 → 2.1.0, coronary 2.0.0 → 2.4.3" in view["samples"][0]["note"]
    run_ids = [view["run_id"], *(s["run_id"] for s in view["samples"])]
    assert None not in run_ids and len(set(run_ids)) == 3          # each new annotation is a run of its own


def test_only_the_sample_that_is_behind_is_annotated_again(
    home: Path, monkeypatch: pytest.MonkeyPatch, annotator: list[tuple[str, list[str]]]
) -> None:
    _installed(monkeypatch, m="1.1.0")
    done = _compared(home, {"m": "1.0.0"}, {"m": "1.1.0"})
    assert done.status == "succeeded" and annotator == [("alice/s1", ["m"])]
    assert done.samples[1].note is None and done.samples[1].run_id is None


@pytest.mark.parametrize(("first", "second"), [
    ({"m": "1.1.0"}, {"m": "1.1.0"}),                              # both on what is installed now
    ({"m": "1.1.0"}, {"other": "3.1.0"}),                          # nothing in common
    ({"m": "1.1.0", "gone": "1.0.0"}, {"m": "1.1.0"}),             # a module only one has does not matter
])
def test_samples_on_the_installed_versions_are_compared_as_they_are(
    home: Path, monkeypatch: pytest.MonkeyPatch, annotator: list[tuple[str, list[str]]],
    first: dict[str, str], second: dict[str, str]
) -> None:
    _installed(monkeypatch, m="1.1.0", other="3.1.0")
    done = _compared(home, first, second)
    assert done.status == "succeeded" and annotator == []
    assert [s.note for s in done.samples] == [None, None]


@pytest.mark.parametrize("missing", ["module", "file", "asked"])
def test_versions_that_cannot_be_settled_are_marked_in_the_report_and_never_an_error(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch, annotator: list[tuple[str, list[str]]], missing: str
) -> None:
    """A module no longer installed (annotating again would lose its results), a genome file that is gone, or a
    caller who asked for the annotations as they are: nobody is annotated again, and the page says what differs."""
    _installed(monkeypatch, m="1.1.0")
    if missing == "file":
        monkeypatch.setattr(version_settling, "annotation_request", _no_file)
    first = {"m": "1.0.0", "gone": "1.0.0"} if missing == "module" else {"m": "1.0.0"}
    done = _compared(home, first, {"m": "1.1.0"}, allow_mismatch=missing == "asked")
    assert (done.status, done.error, annotator) == ("succeeded", None, [])
    listed = client.get("/api/users/alice/comparisons").json()
    assert set(listed[0]["versions_differ"]["m"]) == {"Anton", "Livia"}
    said = {"module": "gone is no longer installed", "file": "genome file is no longer on this machine"}.get(missing)
    assert (said in done.samples[0].note) if said else done.samples[0].note is None


@pytest.mark.parametrize(("others", "wanted"), [
    ({"m": "1.0.0", "other": "3.1.0"}, ["m", "other"]),            # the modules the other person has, as installed now
    (None, ["m", "other", "third"]),                                # nobody has any: every installed module
])
def test_a_person_nothing_was_run_on_is_annotated_first_and_then_compared(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch, annotator: list[tuple[str, list[str]]],
    others: dict[str, str] | None, wanted: list[str]
) -> None:
    """Anton, 2026-12-26: five genomes were added to a cohort, and *Compare everyone* was switched off until each had
    been annotated by hand."""
    monkeypatch.setattr(jobs, "create_comparison_job", jobs.new_comparison_job)
    _installed(monkeypatch, m="1.1.0", other="3.1.0", third="1.0.0")
    if others is None:
        add_sample(home, "alice", "s1.vcf")
    else:
        _annotated_with(annotated(home, "alice", "s1"), **others)
    add_sample(home, "alice", "new.vcf")
    started = client.post("/api/users/alice/comparisons", json={"samples": ["alice/s1", "alice/new"], "labels": ["Anton", "Mum"]})
    assert started.status_code == 202, started.text
    done = compare_worker.run_comparison(jobs.job_dir(started.json()["job_id"]), DagsterInstance.ephemeral())
    assert (done.status, done.error) == ("succeeded", None)
    # The other one is behind on `m`, so both end on the version installed now.
    assert sorted(annotator) == [("alice/new", wanted), ("alice/s1", wanted)]
    assert done.samples[1].note.startswith("Nothing had been run on this sample yet") and done.samples[1].run_id
    assert client.get("/api/users/alice/comparisons").json()[0]["versions_differ"] == {}


def test_a_first_annotation_is_made_although_another_sample_cannot_be_brought_up_to_date(
    home: Path, monkeypatch: pytest.MonkeyPatch, annotator: list[tuple[str, list[str]]]
) -> None:
    """The one behind would lose the results of a module no longer installed, so it stays; the new person still needs
    results, or there is nothing to compare. One whose file is gone ends the comparison, saying so."""
    _installed(monkeypatch, m="1.1.0")
    dirs = [annotated(home, "alice", "s1"), home / "output" / "alice" / "new"]
    _annotated_with(dirs[0], m="1.0.0", gone="1.0.0")
    add_sample(home, "alice", "new.vcf")

    def compare() -> jobs.JobRecord:
        record = jobs.new_comparison_job(["alice/s1", "alice/new"], jobs.ComparisonRequest(
            sample_dirs=[str(d) for d in dirs], labels=["Anton", "Mum"], out_dir=str(cohorts.comparisons_dir("alice")), user="alice"))
        return compare_worker.run_comparison(jobs.job_dir(record.job_id), DagsterInstance.ephemeral())

    done = compare()
    assert done.status == "succeeded" and annotator == [("alice/new", ["m"])]
    assert "gone is no longer installed" in done.samples[0].note

    (dirs[1] / "modules" / "manifest.json").unlink()
    (home / "input" / "alice" / "new.vcf").unlink()
    refused = compare()
    assert refused.status == "failed" and annotator == [("alice/new", ["m"])]
    assert refused.error == "Mum could not be annotated with the installed modules: its genome file is no longer on this machine"


def _no_file(*args: object, **kw: object) -> None:
    raise SampleResolutionError("not a listed sample id")


def test_an_annotation_that_fails_ends_the_comparison_with_its_reason(
    home: Path, monkeypatch: pytest.MonkeyPatch, annotator: list[tuple[str, list[str]]]
) -> None:
    _installed(monkeypatch, m="1.1.0")
    works = version_settling.run_annotation
    monkeypatch.setattr(version_settling, "run_annotation", lambda *args, **kw: works(*args, **kw).model_copy(
        update={"success": False, "error": "the file is cut short"}))
    done = _compared(home, {"m": "1.0.0"}, {"m": "1.1.0"})
    assert done.status == "failed" and done.output_path is None and done.run_id is None
    assert done.error == "Anton could not be annotated with the installed modules: the file is cut short"


def test_the_comparison_asset_run_from_dagster_itself_marks_the_versions_that_differ(
    home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Launched in the Dagster UI there is no worker to settle versions first: it still compares, and says so."""
    builts = iter([_view_model([("rs1", ["A", "G"])], "1.0.0"), _view_model([("rs1", ["G", "G"])], "1.1.0")])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    dirs = [str(annotated(home, "alice", "s1")), str(annotated(home, "bob", "s2"))]
    instance = DagsterInstance.ephemeral()
    instance.add_dynamic_partitions(compare_assets.user_comparison_partitions.name, ["alice/pair"])
    result = compare_worker.defs.resolve_job_def(compare_assets.COMPARISON_JOB).execute_in_process(
        run_config=compare_assets.comparison_run_config(dirs, ["Anton", "Livia"], str(home / "out"), "alice"),
        instance=instance, partition_key="alice/pair")
    metadata = result.asset_materializations_for_node(compare_assets.COMPARISON_ASSET)[-1].metadata
    assert metadata["versions_differ"].data == {"m": {"Anton": ["1.0.0", "sha256:1.0.0"], "Livia": ["1.1.0", "sha256:1.1.0"]}}


def test_a_comparison_that_breaks_says_what_broke_and_not_dagster_s_wrapper(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kw: object) -> dict:
        raise RuntimeError("the lead table is unreadable")

    monkeypatch.setattr(report_logic, "build_report_context", broken)
    instance = DagsterInstance.ephemeral()
    done = compare_worker.run_comparison(jobs.job_dir(_comparison_job(home, ("1.0.0", "1.0.0")).job_id), instance)
    assert (done.status, done.error) == ("failed", "RuntimeError: the lead table is unreadable")
    assert instance.get_run_by_id(done.run_id).status == DagsterRunStatus.FAILURE


def test_a_comparison_says_whose_results_it_is_reading(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Seven people take minutes: the job's step names how many are read and who is next (the model reviewer, 2026-12-28)."""
    builts = iter([_view_model([("rs1", ["A", "G"])], "1.0.0"), _view_model([("rs1", ["G", "G"])], "1.0.0")])
    monkeypatch.setattr(report_logic, "build_report_context", lambda *args, **kw: next(builts))
    steps: list[str | None] = []
    save = compare_worker.save_job
    monkeypatch.setattr(compare_worker, "save_job", lambda record: (steps.append(record.step), save(record))[1])
    done = compare_worker.run_comparison(jobs.job_dir(_comparison_job(home, ("1.0.0", "1.0.0")).job_id),
                                         DagsterInstance.ephemeral())
    assert done.status == "succeeded"
    assert [s.split(": ")[1] for s in dict.fromkeys(steps) if s and ": " in s] == [
        "0 of 2 read, now Anton", "1 of 2 read, now Livia", "2 of 2 read, now putting them side by side"]


def test_a_comparison_no_run_was_made_for_names_none(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A link to a run that does not exist opens an error page."""
    monkeypatch.setattr(compare_worker, "comparison_run_config", lambda *args, **kw: {"ops": {"no_such_op": {}}})
    done = compare_worker.run_comparison(jobs.job_dir(_comparison_job(home, ("1.0.0", "1.0.0")).job_id),
                                         DagsterInstance.ephemeral())
    assert (done.status, done.run_id) == ("failed", None) and "no_such_op" in done.error


def test_the_same_people_compared_again_are_the_same_partition() -> None:
    key = compare_assets.comparison_partition_key
    assert key("alice", ["alice/s1", "bob/s2"]) == key("alice", ["bob/s2", "alice/s1"]) == "alice/bob/s2+s1"
    assert key("alice", ["alice/s1", "bob/s1"]) != key("alice", ["alice/s1", "alice/s2"])
    many = [f"alice/genome_number_{i:03d}" for i in range(40)]
    assert len(key("alice", many)) <= compare_assets.MAX_PARTITION_KEY
    assert key("alice", many) == key("alice", many[::-1]) != key("alice", many[:-1] + ["alice/other"])


def test_a_started_comparison_runs_in_a_spawned_worker(client: TestClient, home: Path) -> None:
    """The real path: POST, job file, the spawned worker, the stream. The two samples' ``modules/`` are empty, so
    the comparison has no module in common and is written with none, which is what the job must end on."""
    annotated(home, "alice", "s1")
    annotated(home, "bob", "s1")                              # same name: the default labels name the users
    started = client.post("/api/users/alice/comparisons", json={"samples": ["alice/s1", "bob/s1"]})
    assert started.status_code == 202, started.text
    job = started.json()
    job_id = job["job_id"]
    try:
        assert started.headers["location"] == f"/api/jobs/{job_id}"
        assert job["kind"] == "comparison"
        record = jobs.read_job(job_id)
        assert record.comparison.labels == ["alice-s1", "bob-s1"]
        assert record.comparison.sample_dirs == [str(home / "output" / u / "s1") for u in ("alice", "bob")]
        assert jobs.pid_file(jobs.job_dir(job_id)).exists()
        deadline = time.monotonic() + 300
        while client.get(f"/api/jobs/{job_id}").json()["status"] in jobs.ACTIVE:
            assert time.monotonic() < deadline, Path(job["log_path"]).read_text(encoding="utf-8")
            time.sleep(1)
    finally:
        jobs.cancel_job(job_id)

    events = read_events(client.get(f"/api/jobs/{job_id}/events"))
    assert events[-1] == ("end", {"job_id": job_id, "status": "succeeded"}), Path(job["log_path"]).read_text(encoding="utf-8")
    final = events[-2][1]
    listed = client.get("/api/users/alice/comparisons").json()
    assert [c["name"] for c in listed] == [Path(final["output_path"]).name]
    assert (listed[0]["labels"], listed[0]["samples"], listed[0]["modules"]) == (
        ["alice-s1", "bob-s1"], ["alice/s1", "bob/s1"], [])
    # The run the page links to is in this machine's Dagster.
    run = DagsterInstance.get().get_run_by_id(final["run_id"])
    assert (run.job_name, run.status) == (compare_assets.COMPARISON_JOB, DagsterRunStatus.SUCCESS)


@pytest.mark.parametrize("name", ["../cohorts.json", "..%2Fsecret.html", ".hidden.html", "nul\x00.html", "x.json"])
def test_a_comparison_path_that_leaves_the_folder_is_refused(home: Path, name: str) -> None:
    folder = cohorts.comparisons_dir("alice")
    folder.mkdir(parents=True)
    (folder / "ok.html").write_text("ok", encoding="utf-8")
    with pytest.raises(HTTPException) as refused:
        resolve_comparison_file("alice", name)
    assert refused.value.status_code in (400, 404)
    assert resolve_comparison_file("alice", "ok.html") == folder / "ok.html"


# --- The public demo --------------------------------------------------------------------------------------


@pytest.mark.usefixtures("immutable")
@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("POST", "/api/annotations", {"samples": ["public/s"], "modules": [MODULE]}),
        ("POST", "/api/modules/install", {"compiled_dir": "/somewhere"}),
        ("DELETE", f"/api/modules/{MODULE}", None),
        ("POST", f"/api/jobs/{JOB_ID}/cancel", None),
        ("GET", "/api/modules?refresh=true", None),
        ("GET", "/api/samples?user=alice", None),
        ("GET", "/api/samples/alice/s1/reports", None),
        ("GET", "/api/reports/alice/s1/report.html", None),
        ("PUT", "/api/users/public/cohorts/current", {"members": []}),
        ("POST", "/api/users/public/cohorts/new", {"members": []}),
        ("POST", "/api/users/public/cohorts/restore", None),
        ("PUT", "/api/users/public/cohorts/current/name", {"name": "x"}),
        ("POST", "/api/users/public/cohorts", {"name": "x"}),
        ("PATCH", "/api/users/public/cohorts/c-0123abcd", {"name": "x"}),
        ("DELETE", "/api/users/public/cohorts/c-0123abcd", None),
        ("GET", "/api/users/alice/cohorts/c-0123abcd", None),
        ("POST", "/api/users/public/cohorts/from-example/anton-livia", None),
        ("GET", "/api/users/alice/example-cohorts", None),
        ("POST", "/api/users/public/downloads", {"samples": ["public/x"]}),
        ("POST", "/api/conversion-data", None),
        ("DELETE", "/api/samples/public/s", None),
        ("DELETE", "/api/samples/public/s/prs?pgs_ids=PGS000018", None),
        ("DELETE", "/api/users/public/cohorts/c-0123abcd/prs?pgs_ids=PGS000018", None),
        ("POST", "/api/users/public/cohorts/c-0123abcd/prs", {"pgs_ids": ["PGS000018"]}),
        ("PATCH", "/api/samples/public/s/details", {"notes": "x"}),
        ("POST", "/api/users/public/comparisons", {"samples": ["public/a", "public/b"]}),
        ("GET", "/api/users/alice/cohorts", None),
        ("GET", "/api/users/alice/comparisons", None),
        ("GET", "/api/users/alice/comparisons/c.html", None),
        ("GET", "/api/reports/alice/s1/report.html/download", None),
        ("GET", "/api/samples/alice/s1/outputs", None),
        ("GET", "/api/samples/alice/s1/outputs/m_weights.parquet", None),
        ("GET", "/api/samples/alice/s1/outputs/m_weights.parquet/table", None),
        ("GET", "/api/samples/alice/s1/input", None),
        ("GET", "/api/samples/alice/s1/input/filtered-out", None),
        ("POST", "/api/samples/public/s/vcf-exports", {}),
        # Refused before the body is read: an empty one answered 422 (the live demo check, 2026-12-30).
        ("POST", "/api/explain-local", {}),
    ],
)
def test_the_public_demo_refuses_with_the_reason(
    client: TestClient, home: Path, module: str, method: str, url: str, body: dict | None
) -> None:
    add_sample(home, "alice", "s1.vcf", reports=("report.html",))
    write_job(home, status="queued")
    before = jobs.job_file(jobs.job_dir(JOB_ID)).read_bytes()

    response = client.request(method, url, json=body)
    assert response.status_code == 403
    assert "turned off on this public demo" in response.json()["detail"]
    # Nothing happened: no job was created or changed, and the module is still discovered.
    assert [p.name for p in (home / "interim" / "lite_mcp" / "jobs").iterdir()] == [JOB_ID]
    assert jobs.job_file(jobs.job_dir(JOB_ID)).read_bytes() == before
    assert module in catalog.module_names()
    assert not (home / "output" / "public").exists()          # no cohort file and no comparison was written


@pytest.mark.usefixtures("immutable")
def test_the_public_demo_still_reads_the_public_genomes(client: TestClient, home: Path, module: str) -> None:
    add_sample(home, "alice", "private.vcf", reports=("report.html",))
    add_sample(home, "public", "open.vcf", reports=("report.html",))
    write_job(home, status="succeeded")

    assert client.get("/api/status").json()["immutable_mode"] is True
    for url in ("/api/samples", "/api/samples?user=public"):
        assert [s["sample_id"] for s in client.get(url).json()["samples"]] == ["public/open"]
    assert [r["name"] for r in client.get("/api/samples/public/open/reports").json()] == ["report.html"]
    assert client.get("/api/reports/public/open/report.html").status_code == 200
    assert module in [m["name"] for m in client.get("/api/modules").json()]
    assert client.get(f"/api/jobs/{JOB_ID}").status_code == 404           # the demo starts none and shows none
    assert client.get(f"/api/jobs/{JOB_ID}/events").status_code == 404
    # A comparison written beforehand (`pipelines compare-report`) is listed and served; the cohort reads empty.
    folder = cohorts.comparisons_dir("public")
    folder.mkdir(parents=True)
    (folder / "comparison_a_b.html").write_text("<html>both</html>", encoding="utf-8")
    assert [c["name"] for c in client.get("/api/users/public/comparisons").json()] == ["comparison_a_b.html"]
    assert client.get("/api/users/public/comparisons/comparison_a_b.html").text == "<html>both</html>"
    assert client.get("/api/users/public/cohorts").json()["current"] == []


def test_the_same_requests_are_not_refused_outside_the_demo(client: TestClient, home: Path) -> None:
    """The refusals above come from the mode, not from the requests: here each one gets past the gate."""
    add_sample(home, "alice", "s1.vcf", reports=("report.html",))
    assert client.get("/api/samples?user=alice").status_code == 200
    assert client.get("/api/samples/alice/s1/reports").status_code == 200
    assert client.get("/api/reports/alice/s1/report.html").status_code == 200
    assert client.post("/api/modules/install", json={"compiled_dir": "/somewhere"}).status_code == 400


# --- The built UI -----------------------------------------------------------------------------------------


def test_a_built_ui_is_served_beside_the_api(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    dist = home / "dist"
    (dist / "_astro").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Just DNA Lite</title>", encoding="utf-8")
    (dist / "_astro" / "app.js").write_text("console.log('ui')", encoding="utf-8")
    (home / "secret.html").write_text("SECRET", encoding="utf-8")
    monkeypatch.setenv(UI_DIST_ENV, str(dist))
    assert default_ui_dist() == dist

    with TestClient(create_app()) as with_ui:
        assert with_ui.get("/").content == (dist / "index.html").read_bytes()
        assert with_ui.get("/_astro/app.js").content == (dist / "_astro" / "app.js").read_bytes()
        assert with_ui.get("/api/status").json()["immutable_mode"] is False      # the routes still win
        assert with_ui.get("/openapi.json").status_code == 200
        assert with_ui.get("/api/no-such-route").status_code == 404
        escaped = with_ui.get("/%2e%2e/secret.html")
        assert escaped.status_code == 404 and "SECRET" not in escaped.text


def test_without_a_build_the_api_serves_no_pages(client: TestClient) -> None:
    assert client.get("/").status_code == 404
    assert client.get("/api/status").status_code == 200


# --- The launcher -----------------------------------------------------------------------------------------


def test_the_port_is_the_option_then_the_environment_then_3007(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(API_PORT_ENV, raising=False)
    assert resolve_api_port(None) == DEFAULT_API_PORT == 3007
    monkeypatch.setenv(API_PORT_ENV, "3999")
    assert resolve_api_port(None) == 3999
    assert resolve_api_port(4001) == 4001


def test_pipelines_api_is_a_command() -> None:
    result = CliRunner().invoke(pipelines_app, ["api", "--help"])
    assert result.exit_code == 0, result.output
    assert "--port" in result.output and str(DEFAULT_API_PORT) in result.output


def test_the_served_api_answers_over_a_real_socket(home: Path) -> None:
    """`python -m just_dna_lite.api`, the wrapperless form of `pipelines api`, on the port the environment names."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    add_sample(home, "alice", "s1.vcf")
    log = home / "api.log"
    with log.open("wb") as out:
        proc = subprocess.Popen(
            [sys.executable, "-m", "just_dna_lite.api"],
            env={**os.environ, API_PORT_ENV: str(port), "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
            stdout=out,
            stderr=subprocess.STDOUT,
        )
    try:
        # The start is imports read from disk: over 3 minutes on a cluster node's shared disk under load. A server that
        # dies is seen at once, so a long limit costs a working one nothing.
        deadline = time.monotonic() + 900
        status: dict | None = None
        while status is None:
            assert proc.poll() is None and time.monotonic() < deadline, log.read_text(encoding="utf-8")
            try:
                # One answer opens Dagster and took 11 to 16 s on a loaded machine: at 5 s a try none could ever arrive.
                status = httpx.get(f"http://127.0.0.1:{port}/api/status", timeout=120, trust_env=False).json()
            except httpx.TransportError:
                time.sleep(0.5)
        assert status["samples"] == 1
        assert Path(status["dagster_home"]) == home / "dagster"
    finally:
        proc.terminate()
        proc.wait(timeout=30)


def test_a_man_s_x_written_as_one_letter_counts_as_read(home: Path) -> None:
    """DeepVariant writes a man's single X as "1" and the stretches X shares with Y as "0/1": left out of the count, the
    one-letter calls made seven British men read 55 to 68 % "one copy changed" (2027-01-02)."""
    add_sample(home, "alice", "s1.vcf")
    folder = home / "output" / "alice" / "s1"
    folder.mkdir(parents=True, exist_ok=True)
    rows = [("X", 1_000 + i, "C", "T", "0/1", 30, 40) for i in range(5)]
    rows += [("X", 50_000_000 + i, "C", "T", "1", 30, 40) for i in range(95)] + [("X", 90_000_000, "C", "T", ".", 30, 40)]
    pl.DataFrame(rows, schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String,
                               "GT": pl.String, "DP": pl.Int32, "GQ": pl.Int32}, orient="row"
                 ).write_parquet(folder / "user_vcf_normalized.parquet")
    assert sample_qc.compute_qc("alice/s1", folder).chrx_het_share == 0.05


#: (chrom, start, ref, alt, GT, DP, GQ) and what each row is, the expected counts below summed from these words.
QC_ROWS = [
    ("1", 100, "A", "G", "0/1", 10, 30),        # SNV, transition, het
    ("1", 200, "A", "C", "1/1", 20, 40),        # SNV, transversion, hom-alt
    ("1", 300, "AT", "A", "0|1", None, 50),     # indel, het, phased; no depth stated
    ("2", 400, "G", "A|T", "1/2", 40, 60),      # multi-allelic SNV, het, not in Ti/Tv
    ("X", 500, "C", "T", "1/1", 30, None),      # SNV, transition, hom-alt on X
    ("X", 600, "C", "T", "0/1", 30, None),      # SNV, transition, het on X
    ("MT", 700, "A", "G", "1", 50, None),       # haploid: a call, neither het nor hom-alt
    ("Y", 800, "A", "<*>", "./.", None, None),  # symbolic, no call
]


def test_a_sample_s_sequencing_quality_is_read_from_its_normalized_file_once(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Anton, 2026-12-22: "if it did normalization it should also provide technical info on sample: depth, number of
    variants and so on. Imagine what geneticists might need"."""
    add_sample(home, "alice", "s1.vcf")
    assert client.get("/api/samples/alice/s1/qc").json()["status"] == "not_normalized"
    folder = home / "output" / "alice" / "s1"
    pl.DataFrame(QC_ROWS, schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String,
                                  "GT": pl.String, "DP": pl.Int32, "GQ": pl.Int32}, orient="row"
                 ).write_parquet(folder / "user_vcf_normalized.parquet")
    computed: list[str] = []
    real = sample_qc.compute_qc
    monkeypatch.setattr(sample_qc, "compute_qc", lambda sid, f: computed.append(sid) or real(sid, f))

    qc = client.get("/api/samples/alice/s1/qc").json()
    assert qc["status"] == "ready" and computed == ["alice/s1"]
    assert (qc["calls"], qc["snvs"], qc["indels"], qc["other_variants"], qc["multiallelic_sites"]) == (8, 6, 1, 1, 1)
    assert (qc["heterozygous"], qc["homozygous_alt"], qc["het_hom_ratio"]) == (4, 2, 2.0)
    assert qc["ti_tv"] == 4.0                                     # rows 1, 5, 6, 7 against row 2
    assert qc["phased_share"] == pytest.approx(1 / 6)             # one phased among six two-allele calls
    assert (qc["depth"]["median"], qc["depth"]["stated"]) == (30.0, 6)          # row 3 and row 8 state none
    assert qc["depth"]["p10"] <= qc["depth"]["median"] <= qc["depth"]["p90"]
    assert qc["genotype_quality"]["stated"] == 4 and qc["genotype_quality"]["median"] == 45.0
    assert qc["calls_per_chromosome"] == {"1": 3, "2": 1, "X": 2, "Y": 1, "MT": 1}
    assert list(qc["calls_per_chromosome"]) == ["1", "2", "X", "Y", "MT"]
    assert (qc["chrx_het_share"], qc["chry_calls"], qc["mt_calls"]) == (0.5, 1, 1)
    assert qc["callset_scope"] == "targeted" and "below" in qc["callset_scope_reason"]
    assert qc["records_in_vcf"] is None and qc["build"] is None and qc["ancestry"] is None  # not stated: null
    assert qc["callset_type"] is None                             # no facet record beside the file

    assert client.get("/api/samples/alice/s1/qc").json() == qc and computed == ["alice/s1"]   # from the cache
    normalized = folder / "user_vcf_normalized.parquet"
    os.utime(normalized, ns=(normalized.stat().st_atime_ns, normalized.stat().st_mtime_ns + 10**9))
    # just-vcf's reading of the file's kind comes with it (docs/EXOMES.md: an exome was only ever "targeted").
    (folder / restoration.VCF_FACET_NAME).write_text(json.dumps({"assembly_label": "GRCh38", "callset_type": "wes"}))
    again = client.get("/api/samples/alice/s1/qc").json()
    assert computed == ["alice/s1", "alice/s1"]                     # a new normalized file is read again
    assert (again["callset_type"], again["callset_scope"], again["build"]) == ("wes", "targeted", "GRCh38")
    assert client.get("/api/samples/alice/nope/qc").status_code == 404


def _mcp(name: str, args: dict) -> object:
    """One tool call to the MCP server in process; a refusal comes back as its message."""
    async def go() -> object:
        async with Client(server.mcp) as mcp_client:
            try:
                return (await mcp_client.call_tool(name, args)).structured_content
            except ToolError as exc:
                return f"refused: {exc}"
    return asyncio.run(go())


def test_the_mcp_and_the_http_api_run_one_set_of_cohort_functions(client: TestClient, home: Path) -> None:
    """Anton, 2026-12-22: "having same functions reused both by steamed http version of mcp and restapi makes sense".
    A cohort made through either is the other's, and a refusal says the same words through both."""
    add_sample(home, "alice", "s1.vcf")
    add_sample(home, "alice", "s2.vcf")
    made = _mcp("create_cohort", {"user": "alice", "members": ["alice/s1"], "name": " Twins "})
    assert made["name"] == "Twins"
    over_http = client.get(f"/api/users/alice/cohorts/{made['cohort_id']}").json()
    assert {k: over_http[k] for k in ("cohort_id", "name", "members")} == {
        "cohort_id": made["cohort_id"], "name": "Twins", "members": ["alice/s1"]}

    client.patch(f"/api/users/alice/cohorts/{made['cohort_id']}", json={"members": ["alice/s1", "alice/s2"]})
    assert _mcp("get_cohort", {"user": "alice", "cohort_id": made["cohort_id"]})["members"] == ["alice/s1", "alice/s2"]
    assert [c["cohort_id"] for c in _mcp("list_cohorts", {"user": "alice"})["cohorts"]] == [made["cohort_id"]]

    bad = {"members": ["alice/s1", "alice/nope"]}
    http_refusal = client.patch(f"/api/users/alice/cohorts/{made['cohort_id']}", json=bad)
    assert http_refusal.status_code == 400
    mcp_refusal = _mcp("change_cohort", {"user": "alice", "cohort_id": made["cohort_id"], **bad})
    assert mcp_refusal == f"refused: {http_refusal.json()['detail']}"
    missing = _mcp("get_cohort", {"user": "alice", "cohort_id": "c-00000000"})
    assert missing == f"refused: {client.get('/api/users/alice/cohorts/c-00000000').json()['detail']}"
    assert _mcp("get_sample_quality", {"user": "alice", "sample": "s1"})["status"] == "not_normalized"

    _mcp("delete_cohort", {"user": "alice", "cohort_id": made["cohort_id"]})
    assert client.get(f"/api/users/alice/cohorts/{made['cohort_id']}").status_code == 404


def test_the_http_mcp_serves_clients_that_hold_no_session(home: Path) -> None:
    """Anton, 2026-12-22: "current mcp standard are stateless by default and you have to check thst things didn't
    break". The server `pipelines mcp --transport http` runs, on a real port: two clients one after the other, and
    a bare JSON-RPC request carrying no session id, each answered in full."""
    assert server.STATELESS_HTTP
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = uvicorn.Config(server.mcp.http_app(stateless_http=server.STATELESS_HTTP), host="127.0.0.1", port=port,
                            log_level="warning")
    http_server = uvicorn.Server(config)
    thread = threading.Thread(target=http_server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 30
        while not http_server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        url = f"http://127.0.0.1:{port}/mcp"

        async def one_client() -> tuple[set[str], object]:
            async with Client(url) as mcp_client:
                tools = {t.name for t in await mcp_client.list_tools()}
                made = (await mcp_client.call_tool("create_cohort", {"user": "bob", "name": "B"})).structured_content
                return tools, made
        tools, first = asyncio.run(one_client())
        _, second = asyncio.run(one_client())
        assert {"list_cohorts", "score_cohort", "get_score_chart"} <= tools
        listed = asyncio.run(_list_cohorts_over(url, "bob"))
        assert [c["cohort_id"] for c in listed["cohorts"]] == [second["cohort_id"], first["cohort_id"]]

        bare = httpx.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                          headers={"Accept": "application/json, text/event-stream"}, timeout=30, trust_env=False)
        assert bare.status_code == 200, bare.text
        assert "mcp-session-id" not in {k.lower() for k in bare.headers}
        assert '"list_cohorts"' in bare.text
    finally:
        http_server.should_exit = True
        thread.join(timeout=30)


async def _list_cohorts_over(url: str, user: str) -> object:
    async with Client(url) as mcp_client:
        return (await mcp_client.call_tool("list_cohorts", {"user": user})).structured_content


# --- The module store (`/api/store/...`, just_dna_lite.api.store) --------------------------------------------------

STORE_CARDS = [
    {"namespace": "just-dna-seq", "name": "lactose_tolerance", "title": "Lactose", "description": "long",
     "short_description": "short", "icon": "glass", "color": "#fff", "latest_version": "2.0.2",
     "created_at": "2026-12-15T23:44:44Z", "updated_at": "2026-12-21T15:33:01Z", "license": "CC0-1.0",
     "owner": "just-dna-seq",
     "logo_url": "/api/v1/modules/just-dna-seq/lactose_tolerance/versions/2.0.2/files/logo.png"},
    {"namespace": "someone", "name": "élan_ünïcode", "title": None, "description": None, "icon": None,
     "color": None, "latest_version": "0.1.0", "logo_url": None},
]


class FakeRegistry:
    """The registry client's two read calls, over a fixed catalogue; records what was asked."""

    asked: list[tuple] = []

    def __init__(self, url: str, token: str | None) -> None:
        self.url, self.token = url, token

    def __enter__(self) -> "FakeRegistry":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    filters: list[tuple] = []
    species_asked: list[int | None] = []

    def list_modules(self, *, q: str | None = None, group: str | None = None, namespace: str | None = None,
                     sort: str = "name", page: int = 1, per_page: int = 20, species: int | None = None) -> dict:
        """*species* as the store answers it: only cards whose `species` object holds that taxon."""
        FakeRegistry.species_asked.append(species)
        FakeRegistry.asked.append(("list", self.url, q, page, per_page))
        FakeRegistry.filters.append((group, namespace, sort))
        items = [c for c in STORE_CARDS if (q is None or q in c["name"]) and namespace in (None, c["namespace"])
                 and (species is None or not isinstance(c.get("species"), dict) or c["species"]["species"] == species)]
        return {"items": items, "total": len(items), "page": page, "per_page": per_page}

    def get_module(self, namespace: str, name: str) -> dict:
        from_card = [c for c in STORE_CARDS if (c["namespace"], c["name"]) == (namespace, name)]
        if not from_card:
            raise store_api.RegistryError(404, "no such module")
        return {"latest_version": from_card[0]["latest_version"], "versions": from_card[0].get("versions", [])}


@pytest.fixture
def store_home(home: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The store's install folder in the test's own directory; discovery refresh skipped; a fake registry."""
    modules = home / "custom_modules"
    modules.mkdir()
    monkeypatch.setattr(store_api, "CUSTOM_MODULES_DIR", modules)
    monkeypatch.setattr(module_store, "CUSTOM_MODULES_DIR", modules)
    monkeypatch.setattr(store_api.catalog, "refresh", lambda: [])
    monkeypatch.setattr(store_api, "RegistryClient", FakeRegistry)
    FakeRegistry.asked = []

    def fake_install(namespace: str, name: str, version: str | None, url: str, token: str | None) -> module_store.Installed:
        """The store's newest (the card's `latest_version`) when none is named, as the real install takes it."""
        version = version or next(c["latest_version"] for c in STORE_CARDS if (c["namespace"], c["name"]) == (namespace, name))
        dest = modules / module_store.local_key(namespace, name)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "manifest.json").write_text(json.dumps({"identity": {"version": version}}), encoding="utf-8")
        return module_store.Installed(path=dest, version=version)

    def fake_unregister(key: str) -> bool:
        dest = modules / key
        if not dest.exists():
            return False
        shutil.rmtree(dest)
        return True

    monkeypatch.setattr(store_api, "install_registry_module", fake_install)
    monkeypatch.setattr(store_api, "unregister_custom_module", fake_unregister)
    return modules


def test_the_app_names_its_default_modules_that_are_not_installed(client: TestClient, store_home: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """Issue 66: a start during a store outage installed 12 of 19, and nothing in the interface said so."""
    defaults = [module_store.parse_default(e) for e in MODULES_CONFIG.default_modules]

    def missing() -> list[tuple[str, str]]:
        return [(m["namespace"], m["name"]) for m in client.get("/api/store/missing-defaults").json()]
    assert missing() == [(ns, name) for ns, name, _ in defaults]
    (ns, name, _), (other_ns, other, _) = defaults[:2]
    monkeypatch.setitem(sys.modules[__name__].__dict__, "STORE_CARDS",
                        [{"namespace": ns, "name": name, "latest_version": "9.9.9"}])
    assert client.post(f"/api/store/modules/{ns}/{name}/install", json={}).status_code == 201
    module_store.decline_default(other_ns, other, store_home)     # removed by the user: not missed
    assert missing() == [(n, m) for n, m, _ in defaults[2:]]
    assert all(m["title"] for m in client.get("/api/store/missing-defaults").json())
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")
    assert client.get("/api/store/missing-defaults").json() == []


@pytest.mark.parametrize(("on_this_computer", "answer"), [(False, 502), (True, 507)])
def test_an_install_cut_short_is_answered_with_its_sentence_never_a_500(
        client: TestClient, store_home: Path, monkeypatch: pytest.MonkeyPatch, on_this_computer: bool, answer: int) -> None:
    def cut_short(*_: object) -> module_store.Installed:
        raise module_store.InstallCutShort("It was not installed. The version you had is still installed.",
                                           on_this_computer=on_this_computer)
    monkeypatch.setattr(store_api, "install_registry_module", cut_short)
    card = STORE_CARDS[0]
    got = client.post(f"/api/store/modules/{card['namespace']}/{card['name']}/install", json={"version": "1.0.0"})
    assert (got.status_code, got.json()["detail"]) == (answer, "It was not installed. The version you had is still installed.")


def test_the_store_lists_its_modules_with_what_is_installed_here_and_which_are_defaults(
        client: TestClient, store_home: Path) -> None:
    stores = client.get("/api/store/stores").json()
    assert [s["key"] for s in stores] == [s.key for s in get_registry_stores()]
    assert sum(s["default"] for s in stores) == 1
    default = next(s for s in stores if s["default"])

    before = client.get("/api/store/modules").json()
    assert (before["store"], before["total"]) == (default["key"], len(STORE_CARDS))
    assert [i["installed_version"] for i in before["items"]] == [None, None]
    lactose, other = before["items"]
    assert lactose["description"] == "short"  # the short description first, as the card shows
    assert lactose["logo_url"] == default["url"] + STORE_CARDS[0]["logo_url"]
    assert other["logo_url"] is None and other["description"] is None
    assert (lactose["first_released"], lactose["last_updated"], lactose["license"], lactose["owner"]) == (
        STORE_CARDS[0]["created_at"], STORE_CARDS[0]["updated_at"], "CC0-1.0", "just-dna-seq")   # the store's own dates
    assert (other["first_released"], other["last_updated"], other["license"]) == (None, None, None)
    defaults = {"/".join(module_store.parse_default(e)[:2]) for e in MODULES_CONFIG.default_modules}
    assert [i["is_default"] for i in before["items"]] == [
        f"{c['namespace']}/{c['name']}" in defaults for c in STORE_CARDS]

    installed = client.post("/api/store/modules/just-dna-seq/lactose_tolerance/install", json={})
    assert installed.status_code == 201
    assert installed.json() == {"namespace": "just-dna-seq", "name": "lactose_tolerance", "version": "2.0.2",
                                "local_key": "just_dna_seq__lactose_tolerance", "store": default["key"],
                                "passed_over": None, "note": None}
    pinned = client.post("/api/store/modules/someone/élan_ünïcode/install", json={"version": "0.0.9"})
    assert pinned.json()["version"] == "0.0.9"
    after = client.get("/api/store/modules", params={"page": 2, "per_page": 7}).json()
    assert [i["installed_version"] for i in after["items"]] == ["2.0.2", "0.0.9"]
    assert FakeRegistry.asked[-1] == ("list", default["url"], None, 2, 7)


def test_an_install_across_a_format_step_says_what_it_passed_over_and_the_card_offers_no_update_to_it(
        client: TestClient, store_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """#68: on a store one format minor ahead, the install takes the newest version this app reads and the answer
    names the one passed over; the card then says that version needs a newer app instead of offering an update to
    the same version. A version named that this app cannot read is a 409 saying so."""
    def behind_install(namespace: str, name: str, version: str | None, url: str, token: str | None) -> module_store.Installed:
        if version == "2.0.2":
            raise module_store.UnreadableVersion(f"{namespace}/{name} 2.0.2 cannot be read by this version of just-dna-lite")
        dest = store_home / module_store.local_key(namespace, name)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "manifest.json").write_text(json.dumps({"identity": {"version": "2.0.1"}}), encoding="utf-8")
        module_store._record_passed_over(store_home, dest.name, "2.0.1", "2.0.2")
        return module_store.Installed(path=dest, version="2.0.1", passed_over="2.0.2")
    monkeypatch.setattr(store_api, "install_registry_module", behind_install)
    answer = client.post("/api/store/modules/just-dna-seq/lactose_tolerance/install", json={})
    assert answer.status_code == 201
    assert (answer.json()["version"], answer.json()["passed_over"]) == ("2.0.1", "2.0.2")
    assert "2.0.1 installed, 2.0.2 needs a newer version" in answer.json()["note"]
    card = client.get("/api/store/modules").json()["items"][0]
    assert (card["installed_version"], card["latest_version"], card["newer_needs_newer_app"]) == ("2.0.1", "2.0.2", "2.0.2")
    refused = client.post("/api/store/modules/just-dna-seq/lactose_tolerance/install", json={"version": "2.0.2"})
    assert refused.status_code == 409 and "cannot be read" in refused.json()["detail"]


def test_the_store_lists_a_module_s_versions_newest_first_and_an_older_one_is_installed(
        client: TestClient, store_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The old Catalog's version choice. 1.10.0 is newer than 1.9.0; a withdrawn version and one the store wants
    rebuilt are not offered; the installed one is marked, and follows an install of an older one."""
    versions = [{"version": "1.9.0", "created_at": "2026-10-01T00:00:00Z", "changelog": "Première"},
                {"version": "1.10.0", "created_at": "2026-11-01T00:00:00Z", "changelog": ""},
                {"version": "1.11.0", "yanked": True}, {"version": "1.0.0", "needs_upgrade": True}]
    card = {**STORE_CARDS[0], "versions": versions, "latest_version": "1.10.0", "downloads": 7,
            "stats": {"variant_count": 0, "gene_count": 3}}
    monkeypatch.setitem(sys.modules[__name__].__dict__, "STORE_CARDS", [card])
    url = "/api/store/modules/just-dna-seq/lactose_tolerance"

    def listed() -> list[tuple[str, bool]]:
        return [(v["version"], v["installed"]) for v in client.get(f"{url}/versions").json()]
    assert listed() == [("1.10.0", False), ("1.9.0", False)]
    assert [v["notes"] for v in client.get(f"{url}/versions").json()] == [None, "Première"]
    assert client.post(f"{url}/install", json={"version": "1.9.0"}).json()["version"] == "1.9.0"
    assert listed() == [("1.10.0", False), ("1.9.0", True)]
    shown = client.get("/api/store/modules").json()["items"][0]
    assert (shown["variant_count"], shown["gene_count"], shown["downloads"]) == (None, 3, 7)   # 0 is no variant list
    assert client.get("/api/store/modules/nobody/nothing/versions").status_code == 404


def test_a_module_of_this_machine_downloads_as_a_zip_of_its_folder(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = home / "ünï module"
    (folder / "sub").mkdir(parents=True)
    held = {"manifest.json": b"{}", "weights.parquet": bytes(range(256)), "sub/notes.txt": "é".encode()}
    for name, content in held.items():
        (folder / name).write_bytes(content)
    here = catalog.ModuleSummary(name="mine", lead_table="weights", source="x", local_dir=str(folder))
    remote = catalog.ModuleSummary(name="remote", lead_table="weights", source="x")
    monkeypatch.setattr(catalog, "list_modules", lambda *_: [here, remote])
    answer = client.get("/api/modules/mine/download")
    assert answer.status_code == 200 and 'filename="mine.zip"' in answer.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(answer.content)) as packed:
        assert {n: packed.read(n) for n in packed.namelist()} == held
    assert [client.get(f"/api/modules/{n}/download").status_code for n in ("remote", "absent", "..hidden")] == [404, 404, 400]


def test_store_install_and_removal_refuse_what_they_cannot_do(
        client: TestClient, store_home: Path) -> None:
    assert client.get("/api/store/modules", params={"store": "no-such-store"}).status_code == 404
    assert client.post("/api/store/modules/nobody/nothing/install", json={}).status_code == 404
    assert client.post("/api/store/modules/a/b/install", json={"store": "no-such-store"}).status_code == 404
    assert client.post("/api/store/modules/..hidden/x/install", json={}).status_code == 400
    assert not any(store_home.iterdir())


def test_a_store_that_cannot_be_reached_is_a_502_naming_it(
        client: TestClient, store_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unreachable(*args: object, **kwargs: object) -> dict:
        raise httpx.ConnectError("Network is unreachable")

    monkeypatch.setattr(FakeRegistry, "list_modules", unreachable)
    monkeypatch.setattr(FakeRegistry, "get_module", unreachable)
    default = next(s for s in client.get("/api/store/stores").json() if s["default"])
    for response in (client.get("/api/store/modules"),
                     client.post("/api/store/modules/just-dna-seq/lactose_tolerance/install", json={})):
        assert response.status_code == 502 and default["url"] in response.json()["detail"], response.text
    assert not any(store_home.iterdir())


def test_annotation_refuses_a_user_that_is_not_one_folder(client: TestClient, home: Path) -> None:
    for user in ("../..", "a/b", ".hidden"):
        response = client.post("/api/annotations", json={"samples": ["x.vcf"], "modules": ["m"], "user": user})
        assert response.status_code == 400 and "is not a valid user" in response.json()["detail"], (user, response.text)


def test_removing_a_default_store_module_keeps_it_removed(client: TestClient, store_home: Path) -> None:
    namespace, name, _ = module_store.parse_default(MODULES_CONFIG.default_modules[0])
    client.post(f"/api/store/modules/{namespace}/{name}/install", json={"version": "1.0.0"})
    gone = client.delete(f"/api/store/modules/{namespace}/{name}").json()
    assert gone == {"namespace": namespace, "name": name, "local_key": module_store.local_key(namespace, name),
                    "removed": True, "declined_default": True}
    assert f"{namespace}/{name}" in json.loads((store_home / ".default_modules.json").read_text())["declined"]
    again = client.delete(f"/api/store/modules/{namespace}/{name}").json()
    assert again["removed"] is False


def test_the_public_demo_browses_the_store_but_never_installs_or_removes(
        client: TestClient, store_home: Path, immutable: None) -> None:
    assert client.get("/api/store/modules").status_code == 200
    assert client.post("/api/store/modules/just-dna-seq/lactose_tolerance/install", json={}).status_code == 403
    assert client.delete("/api/store/modules/just-dna-seq/lactose_tolerance").status_code == 403
    assert not any(store_home.iterdir())


# --- A sample's files: outputs, table pages, VCF export, the input preview ---------------------------------

# Each listed file and its kind and module.
LISTED_OUTPUTS = {
    "modules/m_weights.parquet": ("weights", "m"),
    "modules/m_annotations.parquet": ("annotations", "m"),
    "modules/m_studies.parquet": ("studies", "m"),
    "modules/apoe_phenotypes.parquet": ("phenotypes", "apoe"),
    "modules/extra.parquet": ("data", "extra"),
    "s1_ensembl_annotated.parquet": ("ensembl", "ensembl"),
    "vcf_exports/m_annotated.vcf.gz": ("vcf_export", "m"),
    "vcf_exports/all_annotations.vcf.gz": ("vcf_export", "all"),
}
# Beside them and never listed: the run's record of unread positions, an export being written, other files.
UNLISTED_OUTPUTS = ("modules/m_unread_sites.parquet", "modules/.hidden.parquet", "vcf_exports/.partial-x-m_annotated.vcf.gz",
                    "vcf_exports/notes.txt", "user_vcf_normalized.parquet", "modules/readme.txt")


def _table(rows: int) -> pl.DataFrame:
    """A table with ties, nulls, NaN, unicode and binary, so order and serialization are both tested."""
    return pl.DataFrame({
        "chrom": [None if i % 17 == 0 else ["1", "2", "X", "MT"][(i * 7) % 4] for i in range(rows)],
        "start": [(i * 7919) % 50 for i in range(rows)],                       # many ties
        "weight": [None if i % 11 == 0 else (float("nan") if i % 23 == 0 else ((i * 37) % 101) / 10 - 5)
                   for i in range(rows)],
        "gene": [f"gène{(i * 13) % 29}" for i in range(rows)],
        "raw": [bytes([i % 256]) for i in range(rows)],
        "alleles": [[i, i + 1] for i in range(rows)],
    }, schema={"chrom": pl.String, "start": pl.UInt32, "weight": pl.Float64, "gene": pl.String, "raw": pl.Binary,
               "alleles": pl.List(pl.Int64)})


def _as_json(frame: pl.DataFrame) -> list[dict]:
    if "raw" in frame.columns:
        frame = frame.with_columns(pl.col("raw").bin.encode("hex"))
    return json.loads(frame.write_json())


def add_outputs(home: Path, user: str = "alice", sample: str = "s1") -> Path:
    """Every file of LISTED_OUTPUTS and UNLISTED_OUTPUTS in the sample's folder; the first listed is the newest."""
    folder = home / "output" / user / sample
    for age, relative in enumerate([*LISTED_OUTPUTS, *UNLISTED_OUTPUTS]):
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix == ".parquet":
            _table(5 + age).write_parquet(path)
        else:
            path.write_bytes(f"file {relative}".encode())
        os.utime(path, (1_800_000_000 - age * 60, 1_800_000_000 - age * 60))
    return folder


def test_a_sample_s_outputs_are_listed_newest_first_and_downloaded_byte_for_byte(client: TestClient, home: Path) -> None:
    folder = add_outputs(home)
    listed = client.get("/api/samples/alice/s1/outputs").json()
    assert [f["name"] for f in listed] == [Path(r).name for r in LISTED_OUTPUTS]
    for item, (relative, (kind, module)) in zip(listed, LISTED_OUTPUTS.items()):
        assert (item["kind"], item["module"]) == (kind, module)
        top = Path(relative).parts[0]
        assert item["folder"] == (top if top in ("modules", "vcf_exports") else "sample")
        served = client.get(item["url"])
        assert served.status_code == 200
        assert served.content == (folder / relative).read_bytes() and item["size_bytes"] == len(served.content)
        assert served.headers["content-disposition"].startswith("attachment")
        assert (item["table_url"] is not None) == relative.endswith(".parquet")
    for relative in UNLISTED_OUTPUTS:
        assert client.get(f"/api/samples/alice/s1/outputs/{Path(relative).name}").status_code in (400, 404)
    assert client.get("/api/samples/alice/never_ran/outputs").json() == []


def test_a_report_downloads_as_an_attachment_of_the_same_bytes(client: TestClient, home: Path) -> None:
    reports_dir = add_sample(home, "alice", "s1.vcf", reports=("report.html",))
    saved = client.get("/api/reports/alice/s1/report.html/download")
    assert saved.status_code == 200
    assert saved.content == (reports_dir / "report.html").read_bytes()
    assert saved.content == client.get("/api/reports/alice/s1/report.html").content
    disposition = saved.headers["content-disposition"]
    assert disposition.startswith("attachment") and "report.html" in disposition
    assert client.get("/api/reports/alice/s1/absent.html/download").status_code == 404


def test_table_pages_are_the_parquet_s_rows_in_file_order_and_in_any_column_s_sort(client: TestClient,
                                                                                   home: Path) -> None:
    folder = home / "output" / "alice" / "s1" / "modules"
    folder.mkdir(parents=True)
    table = _table(257)
    table.write_parquet(folder / "m_weights.parquet")
    url = "/api/samples/alice/s1/outputs/m_weights.parquet/table"

    first = client.get(url, params={"limit": 50}).json()
    assert first["total"] == table.height
    assert [(c["name"], c["dtype"]) for c in first["columns"]] == [(n, str(d)) for n, d in table.schema.items()]
    pages = [client.get(url, params={"offset": offset, "limit": 50}).json() for offset in range(0, 300, 50)]
    assert [row for page in pages for row in page["rows"]] == _as_json(table)        # pages tile the file, in order
    assert all(page["total"] == table.height for page in pages)
    assert client.get(url, params={"offset": 1000}).json()["rows"] == []

    for column in ("start", "weight", "chrom", "gene"):
        for descending in (False, True):
            expected = table.sort(column, descending=descending, nulls_last=True, maintain_order=True)
            got = [row for offset in range(0, table.height, 100) for row in client.get(
                url, params={"offset": offset, "limit": 100, "sort": column, "descending": descending}).json()["rows"]]
            assert got == _as_json(expected), (column, descending)

    assert client.get(url, params={"sort": "nope"}).status_code == 400
    assert client.get(url, params={"sort": "alleles"}).status_code == 400              # a list has no order
    assert client.get(url, params={"limit": sample_files.MAX_PAGE_ROWS + 1}).status_code == 422
    assert client.get(url, params={"offset": -1}).status_code == 422
    vcf = home / "output" / "alice" / "s1" / "vcf_exports" / "m_annotated.vcf"
    vcf.parent.mkdir()
    vcf.write_text("##fileformat=VCFv4.3\n", encoding="utf-8")
    assert client.get("/api/samples/alice/s1/outputs/m_annotated.vcf/table").status_code == 400


def test_a_sorted_page_is_cut_from_one_sorted_copy_made_again_only_when_the_file_changes(client: TestClient,
                                                                                        home: Path) -> None:
    folder = home / "output" / "alice" / "s1" / "modules"
    folder.mkdir(parents=True)
    path = folder / "m_weights.parquet"
    _table(120).write_parquet(path)
    url = "/api/samples/alice/s1/outputs/m_weights.parquet/table"
    cache = home / "interim" / "lite_mcp" / sample_files.SORT_CACHE_DIRNAME

    def copies() -> set[str]:
        return {p.name for p in cache.glob("*.parquet")} if cache.is_dir() else set()

    client.get(url)                                                     # unsorted: no copy
    assert copies() == set()
    for offset in (0, 40, 80):
        client.get(url, params={"sort": "start", "offset": offset, "limit": 40})
    assert len(copies()) == 1
    client.get(url, params={"sort": "start", "descending": True})
    assert len(copies()) == 2
    before = copies()
    changed = _table(60).reverse()
    changed.write_parquet(path)
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 10**9))
    page = client.get(url, params={"sort": "start", "limit": 1000}).json()
    assert page["total"] == 60 and len(copies() - before) == 1           # a new file version, a new copy
    assert page["rows"] == _as_json(changed.sort("start", nulls_last=True, maintain_order=True))


def _filter_table(rows: int) -> pl.DataFrame:
    """`_table` with a boolean, lists of text and of numbers, a date, a struct, and a column named with a colon."""
    base = _table(rows)
    return base.with_columns(
        pl.Series("called", [None if i % 13 == 0 else i % 3 == 0 for i in range(rows)], dtype=pl.Boolean),
        pl.Series("genotype", [None if i % 19 == 0 else [["A", "G"], ["g", "g"], ["T"], []][i % 4] for i in range(rows)],
                  dtype=pl.List(pl.String)),
        pl.Series("seen", [date(2026, 1, 1) + timedelta(days=i % 40) for i in range(rows)], dtype=pl.Date),
        pl.Series("pair", [{"a": i, "b": str(i)} for i in range(rows)]),
        pl.Series("rsid:m", [None if i % 5 == 0 else f"rs{i}:x" for i in range(rows)], dtype=pl.String),
    )


# Each filter and the Polars predicate it stands for, computed on the same table at test time.
FILTER_CASES = [
    ("gene:contains:GÈNE1", pl.col("gene").str.to_lowercase().str.contains("gène1", literal=True)),
    ("gene:eq:gène3", pl.col("gene") == "gène3"),
    ("chrom:eq:MT", pl.col("chrom") == "MT"),
    ("chrom:gt:1", pl.col("chrom") > "1"),                       # text compares as text
    ("start:eq:7", pl.col("start") == 7),
    ("start:gt:40", pl.col("start") > 40),
    ("start:lt:3", pl.col("start") < 3),
    ("start:ge:40", pl.col("start") >= 40),
    ("start:le:3", pl.col("start") <= 3),
    ("weight:gt:-0.5", pl.col("weight") > -0.5),
    ("weight:le:1e-1", pl.col("weight") <= 0.1),
    ("weight:null", pl.col("weight").is_null()),
    ("weight:notnull", pl.col("weight").is_not_null()),
    ("chrom:null", pl.col("chrom").is_null()),
    ("called:eq:true", pl.col("called")),
    ("called:eq:False", ~pl.col("called")),
    ("genotype:contains:g", pl.col("genotype").list.eval(pl.element().str.to_lowercase() == "g").list.any()),
    ("genotype:null", pl.col("genotype").is_null()),
    ("alleles:contains:12", pl.col("alleles").list.contains(12)),
    ("seen:ge:2026-02-01", pl.col("seen") >= date(2026, 2, 1)),
    ("rsid:m:contains:RS1", pl.col("rsid:m").str.to_lowercase().str.contains("rs1", literal=True)),   # a colon in the name
    ("rsid:m:eq:rs21:x", pl.col("rsid:m") == "rs21:x"),                                               # and in the value
    ("rsid:m:null", pl.col("rsid:m").is_null()),
]


def _kept(table: pl.DataFrame, *predicates: pl.Expr) -> pl.DataFrame:
    for predicate in predicates:
        table = table.filter(predicate.fill_null(False))
    return table


def _filter_url(home: Path, table: pl.DataFrame) -> str:
    folder = home / "output" / "alice" / "s1" / "modules"
    folder.mkdir(parents=True)
    table.write_parquet(folder / "m_weights.parquet")
    return "/api/samples/alice/s1/outputs/m_weights.parquet/table"


@pytest.mark.parametrize("text,predicate", FILTER_CASES, ids=[text for text, _ in FILTER_CASES])
def test_a_filter_keeps_the_rows_its_operator_allows_and_counts_them(client: TestClient, home: Path, text: str,
                                                                     predicate: pl.Expr) -> None:
    table = _filter_table(300)
    url = _filter_url(home, table)
    expected = _kept(table, predicate)
    assert 0 < expected.height < table.height, "the case must tell rows apart"
    page = client.get(url, params={"filter": text, "limit": 1000})
    assert page.status_code == 200, page.text
    body = page.json()
    assert body["rows"] == _as_json(expected)                      # the kept rows, in file order
    assert (body["total"], body["unfiltered_total"], body["filters"]) == (expected.height, table.height, [text])


def test_filters_join_with_and_and_keep_the_sort_and_the_paging(client: TestClient, home: Path) -> None:
    table = _filter_table(300)
    url = _filter_url(home, table)
    filters = ["start:ge:10", "gene:contains:gène", "chrom:notnull", "called:eq:false"]
    predicates = [pl.col("start") >= 10, pl.col("gene").str.contains("gène", literal=True),
                  pl.col("chrom").is_not_null(), ~pl.col("called")]
    kept = _kept(table, *predicates)
    assert 30 < kept.height < table.height
    assert kept.height < _kept(table, predicates[0]).height           # each further filter narrows
    for sort, descending in ((None, False), ("weight", False), ("gene", True), ("start", False)):
        expected = kept if sort is None else kept.sort(sort, descending=descending, nulls_last=True, maintain_order=True)
        params = {"filter": filters, "limit": 25, "descending": descending, **({"sort": sort} if sort else {})}
        pages = [client.get(url, params={**params, "offset": offset}).json() for offset in range(0, kept.height + 25, 25)]
        assert [row for page in pages for row in page["rows"]] == _as_json(expected), (sort, descending)
        assert all(page["total"] == kept.height and page["unfiltered_total"] == table.height for page in pages)
        assert pages[-1]["rows"] == []                                 # past the kept rows, not past the file's
    nothing = client.get(url, params={"filter": ["start:gt:10", "start:lt:5"]}).json()
    assert (nothing["rows"], nothing["total"]) == ([], 0)


def test_filtered_pages_of_one_sort_share_its_sorted_copy(client: TestClient, home: Path) -> None:
    url = _filter_url(home, _filter_table(120))
    cache = home / "interim" / "lite_mcp" / sample_files.SORT_CACHE_DIRNAME
    for text in ("start:gt:5", "start:gt:10", "gene:contains:1"):
        assert client.get(url, params={"sort": "start", "filter": text}).status_code == 200
    assert len(list(cache.glob("*.parquet"))) == 1                     # the copy is the file's, not a filter's
    client.get(url, params={"filter": "start:gt:5"})
    assert len(list(cache.glob("*.parquet"))) == 1                     # an unsorted filtered page writes none


@pytest.mark.parametrize("text,named", [
    ("nope:eq:1", "nope"),                      # an unknown column
    ("start", "start"),                         # no operator at all
    ("start:near:3", "near"),                   # an unknown operator
    ("start:eq:seven", "seven"),                # a number column, a value that is not a number
    ("start:eq:7.5", "7.5"),                    # a whole-number column, a fraction
    ("weight:gt:heavy", "heavy"),
    ("called:eq:maybe", "maybe"),
    ("seen:gt:yesterday", "yesterday"),
    ("start:eq", "needs a value"),
    ("start:null:3", "takes no value"),
    ("start:contains:4", "contains"),           # contains is for text and lists
    ("alleles:eq:3", "lists"),                  # a list has only contains, null and notnull
    ("alleles:contains:x", "'x'"),              # a list of numbers, a value that is not one
    ("pair:eq:1", "Struct"),
    ("raw:eq:00", "Binary"),
])
def test_a_filter_the_table_cannot_apply_is_a_400_naming_what_is_wrong(client: TestClient, home: Path, text: str,
                                                                        named: str) -> None:
    url = _filter_url(home, _filter_table(40))
    refused = client.get(url, params={"filter": ["start:ge:0", text]})
    assert refused.status_code == 400, refused.text
    assert named in refused.json()["detail"] and "m_weights.parquet" in refused.json()["detail"]
    assert client.get(url, params={"filter": ["start:ge:0"] * (table_filters.MAX_FILTERS + 1)}).status_code == 400


def test_the_input_preview_and_the_filtered_out_page_take_filters_too(client: TestClient, home: Path) -> None:
    add_sample(home, "alice", "s1.vcf")
    folder = home / "output" / "alice" / "s1"
    folder.mkdir(parents=True, exist_ok=True)
    genome = _filter_table(90)
    genome.write_parquet(folder / "user_vcf_normalized.parquet")
    dropped = genome.select("chrom", "start").unique(maintain_order=True)
    dropped.write_parquet(folder / "user_vcf_filtered_out_sites.parquet")
    preview = client.get("/api/samples/alice/s1/input", params={"filter": ["chrom:eq:X", "start:lt:30"], "limit": 1000})
    assert preview.status_code == 200, preview.text
    expected = _kept(genome, pl.col("chrom") == "X", pl.col("start") < 30)
    assert 0 < expected.height < genome.height
    assert preview.json()["table"]["rows"] == _as_json(expected) and preview.json()["table"]["total"] == expected.height
    assert preview.json()["filtered_out_sites"] == dropped.height           # the file's count, whatever the filter
    page = client.get("/api/samples/alice/s1/input/filtered-out", params={"filter": "start:ge:25", "limit": 1000}).json()
    kept = _kept(dropped, pl.col("start") >= 25)
    assert page["rows"] == _as_json(kept) and (page["total"], page["unfiltered_total"]) == (kept.height, dropped.height)
    assert client.get("/api/samples/alice/s1/input", params={"filter": "nope:null"}).status_code == 400


def _run_export(client: TestClient, url: str, body: dict) -> dict:
    """Start an export through the API (its worker not spawned) and run the worker in this process."""
    response = client.post(url, json=body)
    assert response.status_code == 202, response.text
    view = response.json()
    assert view["kind"] == "vcf_export" and response.headers["Location"] == f"/api/jobs/{view['job_id']}"
    done = vcf_export_worker.run_export(jobs.job_dir(view["job_id"]))
    assert done.status == "succeeded", done.error
    return client.get(f"/api/jobs/{view['job_id']}").json()


def test_a_vcf_export_writes_the_files_the_old_ui_wrote_and_lists_them(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An export is a job in its own worker: the combined export of a genome held 48 GB inside the API (2026-12-22)."""
    monkeypatch.setattr(jobs, "_spawn_worker", lambda record, module: record)
    folder = home / "output" / "alice" / "s1"
    (folder / "modules").mkdir(parents=True)
    normalized = pl.DataFrame(
        {"chrom": ["1", "1", "2", "X"], "start": [100, 200, 300, 400], "ref": ["A", "C", "G", "T"],
         "alt": ["G", "T", "A", "C"], "id": ["rs1", None, "rs3", None], "GT": ["0/1", "1/1", "0/1", "0/1"]},
        schema_overrides={"start": pl.UInt32})
    normalized.write_parquet(folder / "user_vcf_normalized.parquet")
    weights = {
        "m": pl.DataFrame({"chrom": ["1", "2"], "start": [100, 300], "ref": ["A", "G"], "alt": ["G", "A"],
                           "rsid": ["rs1", "rs3"], "genotype": ["A/G", "A/G"], "weight": [0.5, -1.0],
                           "phenotype": ["tastes bitter; ünïcode", None]}, schema_overrides={"start": pl.UInt32}),
        "n": pl.DataFrame({"chrom": ["X"], "start": [400], "ref": ["T"], "alt": ["C"], "rsid": ["rs4"],
                           "genotype": ["T/C"], "weight": [1.0]}, schema_overrides={"start": pl.UInt32}),
    }
    for name, frame in weights.items():
        frame.write_parquet(folder / "modules" / f"{name}_weights.parquet")
    url = "/api/samples/alice/s1/vcf-exports"

    _run_export(client, url, {"modules": ["m"], "combined": False})
    assert sorted(p.name for p in (folder / "vcf_exports").iterdir()) == ["m_annotated.vcf.gz"]

    job = _run_export(client, url, {})
    assert job["output_path"] == str(folder / "vcf_exports") and job["status"] == "succeeded"
    expected_rows = {"m_annotated.vcf.gz": weights["m"].height, "n_annotated.vcf.gz": weights["n"].height,
                     "all_annotations.vcf.gz": normalized.height}
    listed = {f["name"]: f for f in client.get("/api/samples/alice/s1/outputs").json() if f["kind"] == "vcf_export"}
    assert set(listed) == set(expected_rows)
    assert not [p for p in (folder / "vcf_exports").iterdir() if p.name.startswith(".")]   # no partial left behind
    for name, rows in expected_rows.items():
        text = gzip.decompress(client.get(listed[name]["url"]).content).decode()
        assert len([line for line in text.splitlines() if line and not line.startswith("#")]) == rows
    combined = gzip.decompress(client.get(listed["all_annotations.vcf.gz"]["url"]).content).decode()
    assert "m_weight=0.5" in combined and "n_weight=1" in combined      # each module's columns, by module
    body = [line.split("\t")[:2] for line in combined.splitlines() if line and not line.startswith("#")]
    assert body == [[c, str(p)] for c, p in normalized.select("chrom", "start").iter_rows()]   # written by chromosome
    assert combined.count("#CHROM") == 1                                 # one header, however many chromosomes

    _run_export(client, url, {"compression": "bgz"})                    # BGZF: gzip members carrying their size
    bgz = (folder / "vcf_exports" / "all_annotations.vcf.bgz").read_bytes()
    assert bgz[12:14] == b"BC" and gzip.decompress(bgz).decode() == combined

    assert client.post(url, json={"modules": ["absent"]}).status_code == 400
    assert client.post("/api/samples/alice/never_ran/vcf-exports", json={}).status_code == 404
    assert client.post("/api/samples/alice/%2e%2e/vcf-exports", json={}).status_code in (400, 404)


def test_a_second_export_of_one_sample_while_one_runs_is_a_409(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(jobs, "_spawn_worker", lambda record, module: record)
    folder = home / "output" / "alice" / "s1" / "modules"
    folder.mkdir(parents=True)
    _table(3).write_parquet(folder / "m_weights.parquet")
    first = client.post("/api/samples/alice/s1/vcf-exports", json={})
    assert first.status_code == 202                                     # queued, its worker not started here
    response = client.post("/api/samples/alice/s1/vcf-exports", json={})
    assert response.status_code == 409 and "already being written" in response.json()["detail"]
    assert not (folder.parent / "vcf_exports").exists()


def test_the_input_preview_pages_the_normalized_genome_with_normalization_s_counts(client: TestClient,
                                                                                 home: Path) -> None:
    add_sample(home, "alice", "s1.vcf")
    url = "/api/samples/alice/s1/input"
    assert client.get(url).json() == sample_files.InputPreview(
        sample_id="alice/s1", status="not_normalized").model_dump(mode="json")
    folder = home / "output" / "alice" / "s1"
    genome = _table(140).drop("raw", "alleles")
    genome.write_parquet(folder / "user_vcf_normalized.parquet")

    unrecorded = client.get(url, params={"limit": 1000}).json()
    assert unrecorded["status"] == "ready"
    assert unrecorded["filtered_out_sites"] is None and unrecorded["filtered_out_url"] is None  # predates the record
    assert unrecorded["normalization"]["rows_before_filter"] is None                        # never materialized
    assert unrecorded["table"]["rows"] == _as_json(genome)
    assert client.get(f"{url}/filtered-out").status_code == 404

    dropped = pl.DataFrame({"chrom": ["1", "2", "2"], "start": [5, 9, 3]}, schema_overrides={"start": pl.UInt32})
    dropped.write_parquet(folder / restoration.FILTERED_OUT_SITES_NAME)
    with DagsterInstance.get() as instance:
        instance.report_runless_asset_event(AssetMaterialization(
            asset_key="user_vcf_normalized", partition="alice/s1",
            metadata={"rows_before_filter": MetadataValue.int(genome.height + dropped.height),
                      "rows_after_filter": MetadataValue.int(genome.height),
                      "rows_removed": MetadataValue.int(dropped.height),
                      "quality_filters_hash": MetadataValue.text("abc"),
                      "normalization_version": MetadataValue.int(5)}))
    page = client.get(url, params={"offset": 20, "limit": 30, "sort": "start", "descending": True}).json()
    counts = page["normalization"]
    assert counts["rows_before_filter"] - counts["rows_after_filter"] == counts["rows_removed"] == page["filtered_out_sites"]
    assert counts["rows_after_filter"] == page["table"]["total"] == genome.height
    assert (counts["quality_filters_hash"], counts["normalization_version"]) == ("abc", 5)
    assert page["table"]["rows"] == _as_json(
        genome.sort("start", descending=True, nulls_last=True, maintain_order=True).slice(20, 30))
    sites = client.get(page["filtered_out_url"], params={"sort": "start"}).json()
    assert sites["rows"] == dropped.sort("start", maintain_order=True).to_dicts() and sites["total"] == dropped.height


@pytest.mark.parametrize(
    "url",
    [
        "/api/samples/alice/s1/outputs/..%2F..%2Fsecret.parquet",
        "/api/samples/alice/s1/outputs/%2e%2e",
        "/api/samples/alice/s1/outputs/..%5Csecret.parquet",
        "/api/samples/alice/%2e%2e/outputs/secret.parquet",
        "/api/samples/%2e%2e/s1/outputs",
        "/api/samples/alice/s1/outputs/link_weights.parquet",
        "/api/samples/alice/s1/outputs/link_weights.parquet/table",
        "/api/samples/alice/s1/outputs/secret.parquet",
        "/api/samples/alice/s1/outputs/secret.parquet/table",
        "/api/samples/alice/s1/outputs/user_vcf_normalized.parquet/table",
        "/api/samples/alice/%2e%2e/input",
        "/api/samples/alice/s1%2F..%2Fs2/input",
    ],
)
def test_no_url_reads_a_file_outside_the_sample_s_outputs(client: TestClient, home: Path, url: str) -> None:
    folder = add_outputs(home)
    secret = pl.DataFrame({"SECRET": ["SECRET"]})
    for place in (home / "output", home / "output" / "alice", folder, home):
        secret.write_parquet(place / "secret.parquet")
    (folder / "modules" / "link_weights.parquet").symlink_to(home / "secret.parquet")
    response = client.get(url)
    assert response.status_code in (400, 404)
    assert "SECRET" not in response.text
    assert "link_weights.parquet" not in {f["name"] for f in client.get("/api/samples/alice/s1/outputs").json()}


@pytest.mark.usefixtures("immutable")
def test_the_public_demo_serves_the_public_user_s_files_and_writes_no_export(client: TestClient, home: Path) -> None:
    folder = add_outputs(home, user="public", sample="open")
    _table(9).drop("raw", "alleles").write_parquet(folder / "user_vcf_normalized.parquet")
    listed = client.get("/api/samples/public/open/outputs").json()
    assert [f["name"] for f in listed] == [Path(r).name for r in LISTED_OUTPUTS]
    assert client.get(listed[0]["table_url"]).json()["total"] == 5
    assert client.get(listed[0]["url"]).status_code == 200
    assert client.get("/api/samples/public/open/input").json()["table"]["total"] == 9
    before = sorted(p.name for p in (folder / "vcf_exports").iterdir())
    refused = client.post("/api/samples/public/open/vcf-exports", json={})
    assert refused.status_code == 403
    assert sorted(p.name for p in (folder / "vcf_exports").iterdir()) == before


def test_the_public_demo_shows_no_folders_jobs_or_sorted_copies(client: TestClient, home: Path, immutable: None) -> None:
    """The review, 2026-12-22: status named this machine's folders, jobs their logs, and any visitor's ?sort= wrote
    a sorted copy of a whole genome."""
    write_job(home, status="succeeded")
    status_now = client.get("/api/status").json()
    assert status_now["immutable_mode"] is True
    assert all(status_now[k] == "" for k in ("workspace_root", "dagster_home", "input_dir", "output_dir"))
    assert client.get("/api/jobs").json() == []
    assert client.get(f"/api/jobs/{JOB_ID}").status_code == 404
    folder = add_outputs(home, user="public", sample="open")
    _table(9).drop("raw", "alleles").write_parquet(folder / "user_vcf_normalized.parquet")
    table_url = client.get("/api/samples/public/open/outputs").json()[0]["table_url"]
    assert client.get(table_url).status_code == 200                      # paging in file order stays
    for url in (table_url, "/api/samples/public/open/input"):
        assert client.get(url, params={"sort": "chrom"}).status_code == 403
    assert not (home / "interim" / "lite_mcp" / "table_sort_cache").exists()


def test_no_listing_of_the_public_demo_names_a_folder_of_its_server(
        client: TestClient, home: Path, immutable: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """Found on the live demo, 2027-01-02: the lists of samples and of modules gave each file's full path."""
    add_sample(home, "public", "open.vcf")
    folder = home / "registered_modules" / "mine"
    here = catalog.ModuleSummary(name="mine", lead_table="weights", source=str(folder.parent), local_dir=str(folder))
    remote = catalog.ModuleSummary(name="remote", lead_table="weights", source="org/repo")
    monkeypatch.setattr(catalog, "list_modules", lambda *_: [here, remote])
    plain = [path for path, routes in client.get("/openapi.json").json()["paths"].items() if "get" in routes and "{" not in path
             and not path.startswith(("/api/prs/", "/api/store/modules"))]      # these two ask the network
    answers = {path: client.get(path) for path in plain}
    assert {"/api/samples", "/api/modules", "/api/status"} <= set(answers)
    assert [s["sample_id"] for s in answers["/api/samples"].json()["samples"]] == ["public/open"]
    assert [(m["source"], m["local_dir"]) for m in answers["/api/modules"].json()] == [("this server", None), ("org/repo", None)]
    told = [answer.model_dump_json() for answer in (server.status(), server.list_samples())]                # the MCP's tools
    told += [m.model_dump_json() for m in server.list_modules()]
    assert [path for path, answer in answers.items() if str(home) in answer.text] == []
    assert [text for text in told if str(home) in text] == []


def test_a_worker_that_cannot_start_leaves_a_failed_job_not_a_queued_one(
        home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_process(*args: object, **kwargs: object) -> None:
        raise OSError("no such interpreter")

    monkeypatch.setattr(jobs.subprocess, "Popen", no_process)
    with pytest.raises(OSError):
        jobs.create_vcf_export_job(jobs.VcfExportRequest(user="alice", sample_id="alice/s1"))
    (record,) = jobs.list_jobs()
    assert record.status == "failed" and "could not start" in record.error


def test_two_uploads_of_one_name_place_one_file_and_refuse_the_other(home: Path) -> None:
    contents = {b: bytes([b]) * 3_000_000 for b in (1, 2)}
    barrier = threading.Barrier(2)

    def upload(byte: int) -> str:
        barrier.wait()
        try:
            samples_store.store_upload("alice", "same.vcf", io.BytesIO(contents[byte]))
        except samples_store.SampleExists:
            return "refused"
        return "placed"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(upload, contents))
    assert outcomes == ["placed", "refused"]
    folder = home / "input" / "alice"
    assert [p.name for p in folder.iterdir()] == ["same.vcf"]          # no partial file left behind
    assert (folder / "same.vcf").read_bytes() in contents.values()


def test_scores_are_removed_for_everyone_and_a_trait_says_how_heritable_it_is(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both were in the old interface and missing in the new one (the click-through of 2026-12-30)."""
    folders = [_prepared(home, "alice", s) for s in ("s1", "s2")]
    ids = ["PGS000010", "PGS000011", "PGS000012"]
    for folder in folders:
        module_prs.score_ids_cached(folder, ids, "EUR", _FakeScorer())
    module_prs.score_ids_cached(folders[0], ids[:1], "AFR", _FakeScorer(), basis=ScoreBasis(against="AFR"))
    (folders[1] / "prs_results.json").write_text(json.dumps([{"pgs_id": i, "percentile": 12.5} for i in ids]), encoding="utf-8")
    cohort = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1", "alice/s2"]}).json()
    url = f"/api/users/alice/cohorts/{cohort['cohort_id']}/prs"

    row = {"trait_label": "Chronotype", "source_detail": "Pan-UKBB EUR", "confidence": "high"}
    asked: list[list[str]] = []
    estimates = {"EFO_2": [{**row, "ancestry": "EUR", "h2_liability": 0.13}, {**row, "ancestry": "EUR", "h2_liability": 0.10},
                           {**row, "ancestry": "EUR", "h2_liability": None, "h2_observed": 0.9},
                           {**row, "ancestry": "EUR", "h2_liability": 1.7}, {**row, "ancestry": "AFR", "h2_liability": 0.4}]}
    monkeypatch.setattr(cohort_prs, "score_trait_ids", lambda found: {"PGS000010": ["EFO_1"], "PGS000011": ["EFO_1", "EFO_2"]})
    monkeypatch.setattr(cohort_prs, "heritability_rows", lambda traits: asked.append(traits) or estimates.get(traits[0], []))
    people = client.get(f"{url}/summary", params={"pgs_ids": ",".join(ids)}).json()["people"]
    assert asked == [["EFO_1"], ["EFO_2"]]                                   # the most named trait first, then one with a figure
    assert [(p["heritability"]["low"], p["heritability"]["high"], p["heritability"]["group"]) for p in people] == [(0.10, 0.13, "European")] * 2

    with sample_run_lock(folders[1]):                                        # an analysis of one of them is going
        busy = client.delete(url, params={"pgs_ids": "PGS000010"})
    assert busy.status_code == 400 and "alice/s2 is running" in busy.json()["detail"]
    assert len(list(folders[0].glob(f"{PRS_SCORES_DIRNAME}/PGS*.json"))) == 3   # nobody's were touched
    gone = client.delete(url, params={"pgs_ids": "pgs000010,PGS000011"})
    assert gone.status_code == 200 and gone.json() == ["PGS000010", "PGS000011"]
    assert {s["pgs_id"] for s in client.get(url).json()["scores"]} == {"PGS000012"}
    assert client.get(url, params={"against": "AFR"}).json()["scores"] == [] or all(
        s["pgs_id"] == "PGS000012" for s in client.get(url, params={"against": "AFR"}).json()["scores"])
    assert all((folder / "user_vcf_normalized.parquet").exists() for folder in folders)
    assert client.delete(url, params={"pgs_ids": "PGS000010"}).status_code == 404
    assert client.delete(url, params={"pgs_ids": "PGS10"}).status_code == 400


def test_scores_can_be_read_against_a_group_chosen_and_on_the_listed_positions_only(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The old PRS tab's choices in the new UI: each keeps results of its own, and the default ones never change."""
    monkeypatch.setattr(jobs, "create_prs_job", jobs.new_prs_job)
    monkeypatch.setattr(prs_assets, "sample_ancestry", lambda folder: {"superpopulation": "EUR", "confidence": 0.95})
    asked: list[tuple[str, bool]] = []

    def scorer(normalized: Path, pgs_ids: list[str], ancestry: str, restore: bool = True) -> list[dict]:
        asked.append((ancestry, restore))
        return [{"pgs_id": i, "percentile": {"EUR": 60.0, "AFR": 20.0}[ancestry] + (0 if restore else 1), "score": 1.0,
                 "percentile_reliable": True, "match_rate": 0.9, "trait_reported": "Height", "quality_label": "Low"}
                for i in pgs_ids]

    monkeypatch.setattr(module_prs, "just_prs_scorer", scorer)
    _prepared(home, "alice", "s1")
    add_sample(home, "alice", "s1.vcf")
    url = "/api/samples/alice/s1/prs"

    def score(basis: dict | None) -> dict:
        started = client.post(url, json={"pgs_ids": ["PGS000011"]} | ({"basis": basis} if basis else {}))
        assert started.status_code == 202, started.text
        assert prs_worker.run_prs(jobs.job_dir(started.json()["job_id"])).status == "succeeded"
        return jobs.read_job(started.json()["job_id"]).prs.basis.model_dump()

    def percentile(query: str = "") -> float | None:
        [row] = client.get(url + query).json()["scores"]
        return row["results"]["alice/s1"] and row["results"]["alice/s1"]["percentile"]

    assert score(None) == {"against": None, "as_read": False}
    assert percentile() == 60.0 == percentile("?against=EUR")            # the person's own group is the same result
    assert percentile("?against=AFR") is None is percentile("?as_read=true")   # listed, not computed that way yet
    score({"against": "AFR"})
    score({"as_read": True})
    score({"against": "AFR", "as_read": True})
    assert asked == [("EUR", True), ("AFR", True), ("EUR", False), ("AFR", False)]
    assert [percentile(q) for q in ("", "?against=AFR", "?as_read=true", "?against=AFR&as_read=true")] == [60.0, 20.0, 61.0, 21.0]
    assert "20.0" in client.get(f"{url}/PGS000011/question?against=AFR").json()["question"]

    for path in ("", "/chart", "/summary", "/PGS000011/question"):
        assert client.get(f"{url}{path}?pgs_ids=PGS000011&against=FIN").status_code == 422
    assert client.post(url, json={"pgs_ids": ["PGS000011"], "basis": {"against": "FIN"}}).status_code == 422

    counted = {m: client.get(f"{url}/summary?pgs_ids=PGS000011&models={m}").json()["people"][0]["n_counted"]
               for m in ("high_quality", "high_moderate", "usable", "all")}
    assert counted == {"high_quality": 0, "high_moderate": 0, "usable": 1, "all": 1}
    assert client.get(f"{url}/summary?pgs_ids=PGS000011&models=best").status_code == 422


def test_the_variants_that_move_a_score_are_downloaded_for_a_saved_result(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = _prepared(home, "alice", "s1")
    add_sample(home, "alice", "s1.vcf")
    module_prs.score_ids_cached(folder, ["PGS000011"], "EUR", lambda path, ids, ancestry: [
        {"pgs_id": i, "percentile": 40.0, "trait_reported": "Height"} for i in ids])
    asked: list[dict] = []
    written: list[Path] = []

    def extract(command: list[str], **options: object) -> subprocess.CompletedProcess:
        request = json.loads(command[-1])
        asked.append(request)
        if request["top"] == 13:
            return subprocess.CompletedProcess(command, 1, "", "Traceback\nOSError: scoring file unreachable\n")
        written.append(Path(request["output"]))
        written[-1].write_text("chrom,contribution\n1,0.5\n", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(cohort_ops.subprocess, "run", extract)
    url = "/api/samples/alice/s1/prs/PGS000011/variants"
    got = client.get(url)
    assert got.status_code == 200 and got.text == "chrom,contribution\n1,0.5\n"
    assert 'filename="s1_PGS000011_top100_variants.csv"' in got.headers["content-disposition"]
    assert asked[-1] | {"output": ""} == {"normalized": str(folder / "user_vcf_normalized.parquet"), "pgs_id": "PGS000011",
                                          "top": 100, "restore": True, "output": ""}
    everything = client.get(f"{url}?top=0&format=parquet")
    assert 's1_PGS000011_all_variants.parquet' in everything.headers["content-disposition"] and asked[-1]["top"] is None
    assert not any(path.parent.exists() for path in written)                 # nothing left behind

    failed = client.get(f"{url}?top=13")
    assert failed.status_code == 500 and "OSError: scoring file unreachable" in failed.json()["detail"]
    before = len(asked)
    assert client.get(f"{url}?as_read=true").status_code == 404              # no result read that way
    assert client.get("/api/samples/alice/s1/prs/PGS000012/variants").status_code == 404
    assert client.get(f"{url}?format=exe").status_code == 422
    assert len(asked) == before


def test_a_score_is_asked_about_in_the_units_it_is_read_in_wherever_it_was_scored(home: Path, client: TestClient) -> None:
    """The PRS tab saves the percentile as text and the match rate as a percentage; a cohort job a number and a share.
    Both read the same in the table and in the question, and the question names no file."""
    folder = _prepared(home, "alice", "s1")
    add_sample(home, "alice", "s1.vcf")
    shared = {"variants_matched": 298, "variants_total": 313, "trait_reported": "Breast cancer", "score": -1.2829000000000002,
              "reference_panel_ancestry": "EUR", "curation_status": "resolved", "higher_percentile_means": "more risk"}
    module_prs.score_ids_cached(folder, ["PGS000004"], "EUR", lambda path, ids, ancestry: [
        shared | {"pgs_id": i, "percentile": 0.0, "percentile_reliable": True, "percentile_caveat": "", "match_rate": 0.952}
        for i in ids])
    (folder / PRS_CHECKPOINT_FILENAME).write_text(json.dumps([
        shared | {"pgs_id": "PGS000010", "percentile": "43.2", "match_rate": 95.2, "genome_file": "my-name.vcf",
                  "percentile_reliable": False, "percentile_caveat": "few variants"},
        shared | {"pgs_id": "PGS000018", "percentile": "", "match_rate": 95.2}]))

    cells = {s["pgs_id"]: s["results"]["alice/s1"] for s in client.get("/api/samples/alice/s1/prs").json()["scores"]}
    assert [cells[i]["percentile"] for i in ("PGS000004", "PGS000010", "PGS000018")] == [0.0, 43.2, None]
    assert all(cell["match_rate"] == pytest.approx(0.952) for cell in cells.values())

    asked = {i: client.get(f"/api/samples/alice/s1/prs/{i}/question").json()["question"] for i in cells}
    assert all("298/313" in q and "(95.2%)" in q and "Trait: Breast cancer" in q for q in asked.values())
    assert "Percentile: 0.0" in asked["PGS000004"] and "European" in asked["PGS000004"]
    assert "Percentile: 43.2" in asked["PGS000010"] and "few variants" in asked["PGS000010"]
    assert "my-name" not in asked["PGS000010"] and "alice" not in "".join(asked.values())
    assert "no population percentile" in asked["PGS000018"]
    assert all(len(q) <= MAX_PROMPT_CHARS for q in asked.values())
    assert client.get("/api/samples/alice/s1/prs/PGS000999/question").status_code == 404
    assert client.get("/api/samples/alice/s1/prs/PGS18/question").status_code == 422
    set_species(client, "alice/s1", "Dog (Canis lupus familiaris)")
    assert client.get("/api/samples/alice/s1/prs/PGS000004/question").status_code == 409


# --- Other species (RM22) ---------------------------------------------------------------------------------

DOG = "canis_lupus_familiaris"
HUMAN = species_vocab.HUMAN_ID
ALL_FALSE = species_vocab.SpeciesCapabilities().model_dump()
PRS_READS = ("/prs", "/prs/chart?pgs_ids=PGS000018", "/prs/summary?pgs_ids=PGS000018")


def set_species(client: TestClient, sample_id: str, text: str) -> None:
    assert client.patch(f"/api/samples/{sample_id}/details", json={"species": text}).status_code == 200


@pytest.fixture
def dog_module(module: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """The compiled module again under another name, stated to be for the dog (as `modules.yaml` would state it)."""
    name = "dog_coat_ünïcode"
    info = hf_modules.MODULE_INFOS[module].model_copy(
        update={"name": name, "species": DOG, "assembly": "ROS_Cfam_1.0", "species_source": "config"})
    monkeypatch.setitem(hf_modules.MODULE_INFOS, name, info)
    return name


def test_the_species_vocabulary_is_served_and_only_human_can_be_analysed(client: TestClient) -> None:
    served = client.get("/api/species").json()
    assert [s["id"] for s in served] == [s.id for s in species_vocab.SPECIES]
    # The six the roadmap names, and the two more the sample form offers (the review of RM22): all eight listed.
    assert {s["id"] for s in served} == {HUMAN, DOG, "felis_catus", "bos_taurus", "equus_caballus", "mus_musculus",
                                         "rattus_norvegicus", "danio_rerio"}
    assert len({s["taxon_id"] for s in served}) == len(served)
    assert all(s["assemblies"] and s["common_name"] and s["scientific_name"] for s in served)
    assert "aliases" not in served[0]
    for entry in served:
        expected = dict.fromkeys(ALL_FALSE, entry["id"] == HUMAN)
        assert entry["capabilities"] == expected, entry["id"]
    # Every name of a species leads back to it, however it is written.
    for known in species_vocab.SPECIES:
        for text in (known.id, known.scientific_name, known.common_name.upper(), f"  {known.scientific_name.lower()} ",
                     str(known.taxon_id), known.id.replace("_", "-")):
            assert species_vocab.resolve_species(text).species_id == known.id, text


@pytest.mark.parametrize(("text", "species_id", "status"), [
    ("Canis lupus familiaris", DOG, "recognised"),
    ("dog", DOG, "recognised"),
    ("  HOMO_SAPIENS ", HUMAN, "recognised"),
    ("Mus musculus", "mus_musculus", "recognised"),
    ("Other", None, "other"),                             # the form's own choice: no species of ours, on purpose
    ("Rattus norvegicus", "rattus_norvegicus", "recognised"),   # the form offers it, so the vocabulary holds it
    ("Danio rerio", "danio_rerio", "recognised"),
    ("Human (Homo sapiens)", HUMAN, "recognised"),        # the labels the app itself prints
    ("Homo sapiens (human)", HUMAN, "recognised"),
    ("dog (Canis lupus familiaris)", DOG, "recognised"),
    ("NCBITaxon:9606", HUMAN, "recognised"),
    ("ncbitaxon:9615", DOG, "recognised"),
    ("Human (Canis lupus familiaris)", None, "unrecognised"),   # a label whose two names disagree names nothing
    ("Human (unicorn)", None, "unrecognised"),
    ("NCBITaxon:1", None, "unrecognised"),
    ("Homo sapiens neanderthalensis", None, "unrecognised"),
    ("собака", None, "unrecognised"),
])
def test_a_sample_carries_its_species_id_and_capabilities_and_unknown_text_is_never_human(
        client: TestClient, home: Path, text: str, species_id: str | None, status: str) -> None:
    add_sample(home, "alice", "s1.vcf")
    fresh = client.get("/api/samples/alice/s1/species").json()                  # nothing saved: read as human, and said
    assert (fresh["species"], fresh["species_id"], fresh["species_status"]) == (None, HUMAN, "not_given")
    assert fresh["capabilities"] == dict.fromkeys(ALL_FALSE, True)

    set_species(client, "alice/s1", text)
    listed = next(s for s in client.get("/api/samples").json()["samples"] if s["sample_id"] == "alice/s1")
    assert (listed["species"], listed["species_id"], listed["species_status"]) == (text.strip(), species_id, status)
    assert listed["capabilities"] == dict.fromkeys(ALL_FALSE, species_id == HUMAN)
    one = client.get("/api/samples/alice/s1/species").json()
    assert one == {"sample_id": "alice/s1", **{k: listed[k] for k in ("species", "species_id", "species_status", "capabilities")}}
    assert client.get("/api/samples/alice/nope/species").status_code == 404


@pytest.mark.parametrize("text", ["N/A", "n/a", "unknown", "Unknown", "  ", "not specified"])
def test_a_species_written_as_not_known_reads_as_not_given(client: TestClient, home: Path, text: str) -> None:
    """The review of RM22: "N/A" and "unknown" are a field left open, not a species the app does not know."""
    add_sample(home, "alice", "s1.vcf")
    set_species(client, "alice/s1", text)
    found = client.get("/api/samples/alice/s1/species").json()
    assert (found["species_id"], found["species_status"]) == (HUMAN, "not_given")
    assert found["capabilities"] == dict.fromkeys(ALL_FALSE, True)
    assert species_vocab.capability_refusal(text, "prs") == "" == species_vocab.no_modules_refusal(text)


def test_every_species_the_sample_form_offers_is_answered_in_its_own_words() -> None:
    """The review of RM22: rat, zebrafish and "Other" come from our own dropdown, and were told to "set the
    species in the sample's details"."""
    offered = [s.scientific_name for s in species_vocab.SPECIES]
    assert {species_vocab.resolve_species(s).status for s in offered} == {"recognised"}
    assert len({species_vocab.resolve_species(s).species_id for s in offered}) == len(offered)
    for text in (*offered, "Other"):
        match = species_vocab.resolve_species(text)
        for refusal in (species_vocab.no_modules_refusal(text), species_vocab.capability_refusal(text, "prs"),
                        species_vocab.annotation_refusal(text, {})):
            assert "not a species the app knows" not in refusal and "Set the species" not in refusal, (text, refusal)
            assert (refusal == "") == (match.species_id == HUMAN), (text, refusal)
    other = species_vocab.resolve_species("Other")
    assert (other.species_id, other.status, other.capabilities.model_dump()) == (None, "other", ALL_FALSE)
    for refusal in (species_vocab.no_modules_refusal(" other "), species_vocab.capability_refusal("OTHER", "predictions")):
        assert "No analysis exists for other species yet" in refusal
    assert "switched off" in species_vocab.no_modules_refusal("Other")
    assert "No modules exist yet for rat" in species_vocab.no_modules_refusal("Rattus norvegicus")
    assert "zebrafish (Danio rerio)" in species_vocab.capability_refusal("Danio rerio", "prs")


def test_each_module_states_its_species_and_the_listing_filters_by_it(client: TestClient, module: str,
                                                                      dog_module: str) -> None:
    listed = {m["name"]: m for m in client.get("/api/modules").json()}
    # Its manifest states `genome_build` and no species, and the 0.14 compiler stamped it: human by its build, in the
    # format's own words for that reading.
    assert (listed[module]["species"], listed[module]["assembly"], listed[module]["species_source"]) == (
        HUMAN, "GRCh38", "genome_build")
    assert (listed[dog_module]["species"], listed[dog_module]["assembly"], listed[dog_module]["species_source"]) == (
        DOG, "ROS_Cfam_1.0", "config")

    for_dogs = {m["name"] for m in client.get("/api/modules", params={"species": "dog"}).json()}
    for_people = {m["name"] for m in client.get("/api/modules", params={"species": HUMAN}).json()}
    assert for_dogs == {dog_module} == {n for n, m in listed.items() if m["species"] == DOG}
    assert for_people == set(listed) - {dog_module} and module in for_people
    assert client.get("/api/modules", params={"species": "felis_catus"}).json() == []
    unknown = client.get("/api/modules", params={"species": "unicorn"})
    assert unknown.status_code == 422 and "unicorn" in unknown.json()["detail"] and DOG in unknown.json()["detail"]
    assert _mcp("list_modules", {"species": "Canis lupus familiaris"})["result"] == [listed[dog_module]]
    assert str(_mcp("list_modules", {"species": "unicorn"})).startswith("refused: Unknown species")


def test_a_module_s_requirement_is_its_manifest_s_then_modules_yaml_s_then_human() -> None:
    read = species_vocab.module_requirement
    assert read().model_dump() == {"species": HUMAN, "assembly": "GRCh38", "source": "default"}
    assert read(None, ModuleMetadata()).model_dump() == read().model_dump()
    from_config = read(None, ModuleMetadata(species="Dog", assembly="CanFam3.1"))
    assert from_config.model_dump() == {"species": DOG, "assembly": "CanFam3.1", "source": "config"}
    assert read(None, ModuleMetadata(species="Felis catus")).assembly == species_vocab.SPECIES_BY_ID["felis_catus"].assemblies[0]
    # A manifest that states it wins over modules.yaml, at its top level or under identity.
    assert read({"species": "mus_musculus", "assembly": "GRCm39"}, ModuleMetadata(species="dog")).model_dump() == {
        "species": "mus_musculus", "assembly": "GRCm39", "source": "manifest"}
    assert read({"identity": {"species": "Bos taurus"}}, None).species == "bos_taurus"
    assert read({"identity": {"name": "x"}, "species": "  "}, ModuleMetadata(species="horse")).species == "equus_caballus"
    # Text naming no known species is kept, so the module matches no sample rather than a human one.
    odd = read(None, ModuleMetadata(species="Unicornus rex"))
    assert (odd.species, odd.source) == ("Unicornus rex", "config")
    assert species_vocab.annotation_refusal("Homo sapiens", {"myth": odd}) != ""
    # A manifest of today's format states its build and no species, so every discovered module is human unless configured.
    assert {(i.species, i.assembly) for i in hf_modules.MODULE_INFOS.values() if i.species_source != "config"} <= {
        (HUMAN, "GRCh38")}


def test_a_manifest_of_format_0_14_states_its_species_as_a_taxon_id_and_its_assembly_as_genome_build() -> None:
    """The compiler team's trial of 2026-12-23: a dog manifest (`species: 9615`, `genome_build`) read as human on
    GRCh38, because a number was not text and `genome_build` was not looked at. Silently wrong, not refused."""
    read = species_vocab.module_requirement
    dog = read({"species": 9615, "genome_build": "CanFam3.1"}, None)
    assert dog.model_dump() == {"species": DOG, "assembly": "CanFam3.1", "source": "manifest"}
    assert species_vocab.annotation_refusal("Homo sapiens", {"dogs": dog}) != ""           # a person's file is refused
    assert read({"species": 9606, "genome_build": "GRCh37"}, None).model_dump() == {
        "species": HUMAN, "assembly": "GRCh37", "source": "manifest"}
    # A taxon id the vocabulary does not know is kept as written, so the module fits no sample, human least of all.
    odd = read({"species": 4932}, None)
    assert (odd.species, odd.source) == ("4932", "manifest")
    assert species_vocab.annotation_refusal("Homo sapiens", {"yeast": odd}) != ""
    # The format's spelling of the T2T assembly is ours; `assembly` wins where both keys are stated.
    assert read({"genome_build": "T2T-CHM13"}, None).assembly == "T2T-CHM13v2.0"
    assert read({"assembly": "GRCh38", "genome_build": "GRCh37"}, None).assembly == "GRCh38"
    assert read({"species": True, "genome_build": 38}, None).species == HUMAN                # a bool states nothing
    # The manifest is one statement, its top level and its `identity` together (the review, 2026-12-24).
    under_identity = read({"identity": {"species": 9615}, "genome_build": "CanFam3.1"}, None)
    assert (under_identity.species, under_identity.assembly) == (DOG, "CanFam3.1")
    assert read({"identity": {"species": "Homo sapiens"}, "genome_build": "GRCh37"}, None).assembly == "GRCh37"
    # modules.yaml may state the taxon id as a number too.
    assert ModuleMetadata(species=9615).species == "9615"
    assert read(None, ModuleMetadata(species=9615)).species == DOG


def test_a_requirement_that_states_only_its_assembly_says_where_that_was_stated() -> None:
    """The review of RM22: the source was set on the species branch only, so a stated assembly read as `default`."""
    read = species_vocab.module_requirement
    assert read(None, {"assembly": "GRCh37"}).model_dump() == {"species": HUMAN, "assembly": "GRCh37", "source": "config"}
    assert read(None, ModuleMetadata(assembly="GRCh37")).source == "config"
    assert read({"assembly": "T2T-CHM13v2.0"}, None).source == "manifest"
    assert read({"identity": {"assembly": "GRCh37"}}, ModuleMetadata()).source == "manifest"
    # The species and its assembly are one statement: a config entry naming the species does not inherit the
    # assembly a manifest states for itself (every manifest of today says `genome_build: GRCh38`).
    both = read({"genome_build": "GRCh38"}, ModuleMetadata(species="mouse"))
    assert (both.species, both.assembly, both.source) == (
        "mus_musculus", species_vocab.SPECIES_BY_ID["mus_musculus"].assemblies[0], "config")
    own = read({"genome_build": "GRCh38"}, ModuleMetadata(species="mouse", assembly="GRCm38"))
    assert (own.assembly, own.source) == ("GRCm38", "config")
    assert read({"assembly": "  "}, {"assembly": ""}).source == "default"


def test_a_module_is_matched_only_to_a_sample_analysed_on_its_assembly(module: str) -> None:
    """Format 0.14's rule: the same species and the same build. A person's sample is analysed on GRCh38 whatever
    build its file was written on (a GRCh37 file is lifted at normalization), so that is what a module is held to.
    One rule, in the engine: the module is left out of the run with both builds named, and the others run
    (`builds.module_assembly_refusal`); the species check never refuses a run for a build."""
    def on(assembly: str) -> dict[str, species_vocab.ModuleRequirement]:
        return {module: species_vocab.ModuleRequirement(species=HUMAN, assembly=assembly, source="config")}

    lifted = builds.ParquetBuild(assembly_label="GRCh38", lifted_from="GRCh37")
    assert builds.module_assembly_refusal("Homo sapiens", lifted, "GRCh38") == ""
    for assembly, named in (("GRCh37", "GRCh37"), ("T2T-CHM13v2.0", "T2T-CHM13v2.0"), ("T2T-CHM13", "T2T-CHM13v2.0"),
                            ("", "an assembly it does not state")):
        assert species_vocab.annotation_refusal("Homo sapiens", on(assembly)) == ""
        for sample in ("Homo sapiens", None):
            left_out = builds.module_assembly_refusal(sample, lifted, assembly)
            assert f"positions are on {named}" in left_out and "analysed on GRCh38" in left_out, (assembly, left_out)
    assert "Checked" in (species_vocab.ModuleRequirement.model_fields["assembly"].description or "")


def test_the_listing_serves_the_format_s_own_reading_of_a_module_s_species(
        client: TestClient, home: Path, module: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Format 0.14: a manifest states `species` (an NCBI taxon id) and `genome_build`, read through the format's
    `module_species`, whose `source` the listing serves. A module compiled by 0.14 that states no species on a
    build the format does not know has none: it is listed, under no species, and starts on no sample."""
    dog_dir = tmp_path / "canine_coat"
    dog_dir.mkdir()
    assert compile_module(DOG_SPEC, dog_dir, resolve_with_ensembl=True, ensembl_cache=None).success
    unknown_dir = tmp_path / "unstated_rat"
    shutil.copytree(dog_dir, unknown_dir)
    manifest = json.loads((unknown_dir / "manifest.json").read_text(encoding="utf-8"))
    del manifest["species"], manifest["species_name"]
    manifest["genome_build"] = "mRatBN7.2"
    manifest["compilation"]["compiler_version"] = "just-dna-compiler 0.14.0"
    (unknown_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for folder in (dog_dir, unknown_dir):
        info = hf_modules._probe_module_at_path(LocalFileSystem(), str(folder), "file", folder.name, str(folder), str(folder))
        assert info is not None
        monkeypatch.setitem(hf_modules.MODULE_INFOS, folder.name, info)

    listed = {m["name"]: (m["species"], m["assembly"], m["species_source"]) for m in client.get("/api/modules").json()}
    assert listed["canine_coat"] == (DOG, "ROS_Cfam_1.0", "stated")
    assert listed["unstated_rat"] == ("", "mRatBN7.2", "unknown")
    assert listed[module] == (HUMAN, "GRCh38", "genome_build")
    by_species = {s.id: {m["name"] for m in client.get("/api/modules", params={"species": s.id}).json()}
                  for s in species_vocab.SPECIES}
    assert by_species[DOG] == {"canine_coat"} and module in by_species[HUMAN]
    assert {name for names in by_species.values() for name in names} == set(listed) - {"unstated_rat"}
    assert _mcp("list_modules", {"species": "dog"})["result"][0]["species_source"] == "stated"

    started: list[jobs.JobRequest] = []
    monkeypatch.setattr(jobs, "create_job", lambda request: started.append(request) or write_job(home))
    add_sample(home, "alice", "anna.vcf")
    add_sample(home, "alice", "ratty.vcf")
    set_species(client, "alice/ratty", "Rattus norvegicus")

    def start(sample: str, *modules: str) -> httpx.Response:
        return client.post("/api/annotations", json={"samples": [sample], "modules": list(modules), "user": "alice"})

    dog_on_a_person = start("alice/anna", module, "canine_coat")
    assert dog_on_a_person.status_code == 400
    said = dog_on_a_person.json()["detail"]
    assert "human (Homo sapiens)" in said and "canine_coat is for dog (Canis lupus familiaris)" in said
    unknown_on_a_person = start("alice/anna", "unstated_rat")
    assert unknown_on_a_person.status_code == 400
    assert "unstated_rat is for a species its manifest does not state" in unknown_on_a_person.json()["detail"]
    assert start("alice/ratty", "unstated_rat").status_code == 400
    assert started == []


class _Untouched:
    """Stands where Dagster would: a refused run must not use it."""

    def __getattr__(self, name: str) -> object:
        raise AssertionError(f"the refused run used {name}")


def test_a_vcf_given_by_its_path_is_the_sample_it_names_and_is_not_annotated_as_human(
        client: TestClient, home: Path, module: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The review of RM22: a path read as "no species stated", so a sample saved as a dog was annotated with the
    human modules through `start_annotation`, `POST /api/annotations` and `uv run annotate`."""
    started: list[jobs.JobRequest] = []
    monkeypatch.setattr(jobs, "create_job", lambda request: started.append(request) or write_job(home))
    add_sample(home, "alice", "rex.vcf")
    set_species(client, "alice/rex", "Canis lupus familiaris")
    listed = home / "input" / "alice" / "rex.vcf"
    outside = home / "elsewhere" / "rex.vcf"                       # the same sample once placed: alice/rex
    outside.parent.mkdir()
    shutil.copy2(listed, outside)
    by_id = client.post("/api/annotations", json={"samples": ["alice/rex"], "modules": [module], "user": "alice"})
    assert by_id.status_code == 400

    cases = [(listed, "alice"), (listed, "bob"), (outside, "alice")]  # bob names alice's own file by its path
    for path, user in cases:
        body = {"samples": [str(path)], "modules": [module], "user": user}
        answer = client.post("/api/annotations", json=body)
        assert answer.status_code == 400, (path, user, answer.text)
        assert answer.json()["detail"] == by_id.json()["detail"].replace("alice/rex:", f"{path}:", 1)
        assert "No modules exist yet for dog" in answer.json()["detail"]
        assert _mcp("start_annotation", body) == f"refused: {answer.json()['detail']}"
    assert started == [] and not (home / "interim" / "lite_mcp" / "jobs").exists()
    assert not (home / "input" / "bob").exists()                    # refused before anything was placed

    # The worker gives the run the saved species too, should a request reach it another way.
    for path, user in cases[::2]:
        _, placed_user, meta = annotation_worker.resolve_sample(str(path), user)
        assert (placed_user, meta.get("species")) == (user, "Canis lupus familiaris")
    # So does the command line: `annotate PATH` builds its request from the saved species and the runner refuses.
    asked: list[AnnotationRequest] = []

    def refusing_runner(request: AnnotationRequest, instance: object, definitions: object) -> object:
        asked.append(request)
        return run_annotation(request, _Untouched(), _Untouched())
    monkeypatch.setattr(cli_annotate, "run_annotation", refusing_runner)
    monkeypatch.setattr(hf_modules, "DISCOVERED_MODULES", [module])
    cli = typer.Typer()
    cli.command()(cli_annotate.annotate)
    for path in (listed, outside):
        ran = CliRunner().invoke(cli, [str(path), "-m", module, "--user", "alice"])
        assert ran.exit_code == 1, ran.output
        assert "No modules exist yet for dog" in " ".join(ran.output.split())
    assert [r.species for r in asked] == ["Canis lupus familiaris"] * 2
    assert not (home / "output" / "alice" / "rex" / "modules").exists()

    # A path that names a sample nobody saved a species for is human as before, and so is a human's own file.
    add_sample(home, "alice", "anna.vcf")
    for sample, user in ((str(outside), "carol"), (str(home / "input" / "alice" / "anna.vcf"), "alice")):
        assert client.post("/api/annotations", json={"samples": [sample], "modules": [module], "user": user}).status_code == 202
    assert annotation_worker.resolve_sample(str(outside), "carol")[2] == {}
    assert len(started) == 2


class _DagsterReads:
    """Counts what a request asks Dagster about samples: how often it opens it, and for which partitions."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.opened = 0
        self.partitions: list[str] = []
        real_open, real_read = samples_store.ensure_dagster_home, samples_store._latest_source_metadata

        def counted_open() -> Path:
            self.opened += 1
            return real_open()

        def counted_read(instance: DagsterInstance, partition_key: str) -> dict:
            self.partitions.append(partition_key)
            return real_read(instance, partition_key)
        monkeypatch.setattr(samples_store, "ensure_dagster_home", counted_open)
        monkeypatch.setattr(samples_store, "_latest_source_metadata", counted_read)

    def during(self, call: object) -> tuple[int, list[str]]:
        self.opened, self.partitions = 0, []
        answer = call()
        assert answer.status_code < 300, answer.text
        return self.opened, sorted(self.partitions)


def test_a_request_reads_the_species_of_the_samples_it_names_only_and_once(
        client: TestClient, home: Path, module: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The review of RM22: `start_annotation` listed every sample of the installation once per requested sample,
    and a sample's PRS routes read all of the user's samples and then that sample again."""
    monkeypatch.setattr(jobs, "create_job", lambda request: write_job(home))
    monkeypatch.setattr(cohort_prs, "distributions", lambda: _distributions(["PGS000010"]))
    for sample in ("s1", "s2", "s3", "s4", "s5"):
        folder = _prepared(home, "alice", sample)
        module_prs.score_ids_cached(folder, ["PGS000010"], "EUR", lambda normalized, ids, ancestry: [
            {"pgs_id": i, "percentile": 50.0, "score": 1.0, "z_score": 1.0, "quality_label": "Moderate",
             "trait_reported": "t"} for i in ids])
    cohort = client.post("/api/users/alice/cohorts", json={"members": ["alice/s1", "alice/s2"]}).json()["cohort_id"]
    reads = _DagsterReads(monkeypatch)

    assert reads.during(lambda: client.post("/api/annotations", json={
        "samples": ["alice/s1", str(home / "input" / "alice" / "s2.vcf")], "modules": [module], "user": "alice",
    })) == (1, ["alice/s1", "alice/s2"])
    for path in PRS_READS:
        assert reads.during(lambda: client.get("/api/samples/alice/s3" + path.replace("PGS000018", "PGS000010"))) == (
            1, ["alice/s3"]), path
        assert reads.during(lambda: client.get(f"/api/users/alice/cohorts/{cohort}" + path.replace("PGS000018", "PGS000010"))) == (
            1, ["alice/s1", "alice/s2"]), path
    assert reads.during(lambda: client.get("/api/samples/alice/s4/species")) == (1, ["alice/s4"])
    # The listing itself still reads everyone, once.
    assert reads.during(lambda: client.get("/api/samples"))[0] == 1 and len(reads.partitions) == 5


def test_an_annotation_of_a_module_for_another_species_starts_no_job_and_names_both(
        client: TestClient, home: Path, module: str, dog_module: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Anton, 2026-12-23: an analysis on a dog must not run human modules, and the other way round."""
    started: list[jobs.JobRequest] = []
    monkeypatch.setattr(jobs, "create_job", lambda request: started.append(request) or write_job(home))
    add_sample(home, "alice", "rex.vcf")
    add_sample(home, "alice", "anna.vcf")
    add_sample(home, "alice", "odd.vcf")
    set_species(client, "alice/rex", "Canis lupus familiaris")
    set_species(client, "alice/odd", "Other")

    def start(sample: str, *modules: str) -> httpx.Response:
        return client.post("/api/annotations", json={"samples": [sample], "modules": list(modules), "user": "alice"})

    dog_with_human = start("alice/rex", module)
    assert dog_with_human.status_code == 400
    said = dog_with_human.json()["detail"]
    assert "alice/rex" in said and "dog (Canis lupus familiaris)" in said and "human (Homo sapiens)" in said
    assert "No modules exist yet for dog" in said and module in said

    human_with_dog = start("alice/anna", module, dog_module)
    assert human_with_dog.status_code == 400
    said = human_with_dog.json()["detail"]
    assert "human (Homo sapiens)" in said and f"{dog_module} is for dog (Canis lupus familiaris)" in said
    assert f"{module} is for" not in said                                       # the module that fits is not blamed

    unknown = start("alice/odd", module)
    assert unknown.status_code == 400 and '"Other"' in unknown.json()["detail"]
    assert "No analysis exists for other species yet" in unknown.json()["detail"]
    set_species(client, "alice/odd", "unicorn")
    assert "not a species the app knows" in start("alice/odd", module).json()["detail"]
    # Even a dog's own module does not run: the species has no capability yet, and the message says so.
    assert "No modules exist yet for dog" in start("alice/rex", dog_module).json()["detail"]
    # One refused genome refuses the request; the MCP says the same words.
    both = client.post("/api/annotations", json={"samples": ["alice/anna", "alice/rex"], "modules": [module]})
    assert both.status_code == 400 and "alice/anna" not in both.json()["detail"]
    assert _mcp("start_annotation", {"samples": ["alice/rex"], "modules": [module]}) == f"refused: {dog_with_human.json()['detail']}"
    assert started == [] and not (home / "interim" / "lite_mcp" / "jobs").exists()

    # The same requests for a human genome (saved as human, or never saved) do start.
    set_species(client, "alice/anna", "Homo sapiens")
    assert start("alice/anna", module).status_code == 202
    assert client.post("/api/annotations", json={"samples": ["alice/never_saved", str(home / "x.vcf")],
                                                 "modules": [module]}).status_code == 202
    assert [r.modules for r in started] == [[module], [module]]


def test_the_shared_runner_refuses_a_module_for_another_species_before_it_touches_dagster(
        home: Path, module: str, dog_module: str) -> None:
    Untouched = _Untouched

    def request(species: str, *modules: str) -> AnnotationRequest:
        return AnnotationRequest(vcf_path=home / "input" / "alice" / "rex.vcf", user_name="alice",
                                 modules=list(modules), species=species)

    for species, modules, words in (
        ("Canis lupus familiaris", (module,), ("No modules exist yet for dog", f"{module} is for human (Homo sapiens)")),
        ("Homo sapiens", (module, dog_module), ("human (Homo sapiens) genome", f"{dog_module} is for dog")),
        ("Other", (module,), ('"Other"', "No analysis exists for other species yet")),
        ("unicorn", (module,), ('"unicorn"', "not a species the app knows")),
    ):
        outcome = run_annotation(request(species, *modules), Untouched(), Untouched())
        assert outcome.success is False and outcome.job_name == "" and outcome.run_id == ""
        assert all(word in (outcome.error or "") for word in words), outcome.error
        assert outcome.error == hf_modules.species_refusal(species, list(modules))
    assert not (home / "output" / "alice" / "rex").exists()
    assert hf_modules.species_refusal("Homo sapiens", [module]) == hf_modules.species_refusal(None, [module]) == ""
    with pytest.raises(hf_modules.SpeciesMismatchError, match="is for dog"):
        hf_modules.require_modules_fit("human", [dog_module])


@pytest.mark.parametrize(("text", "why"), [
    ("Canis lupus familiaris", "Polygenic scores are not available for dog (Canis lupus familiaris) genomes yet"),
    ("Mus musculus", "mouse (Mus musculus)"),
    ("Danio rerio", "zebrafish (Danio rerio)"),
    ("Other", "No analysis exists for other species yet"),
    ("unicorn", "not a species the app knows"),
])
def test_polygenic_scores_answer_409_for_a_sample_that_is_not_human(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch, text: str, why: str) -> None:
    """Anton, 2026-12-23: what a species does not have is not shown; a route asked anyway says why. So does a
    cohort none of whose members is human."""
    monkeypatch.setattr(jobs, "create_prs_job", jobs.new_prs_job)
    _prepared(home, "alice", "rex")
    _prepared(home, "alice", "anna")
    only_rex = client.post("/api/users/alice/cohorts", json={"members": ["alice/rex"]}).json()["cohort_id"]
    people = client.post("/api/users/alice/cohorts", json={"members": ["alice/anna"]}).json()["cohort_id"]
    assert client.get("/api/samples/alice/rex/prs").status_code == 200          # human until told otherwise
    set_species(client, "alice/rex", text)

    for base in ("/api/samples/alice/rex", f"/api/users/alice/cohorts/{only_rex}"):
        answers = [client.get(base + path) for path in PRS_READS] + [client.post(base + "/prs", json={"pgs_ids": ["PGS000018"]})]
        assert [a.status_code for a in answers] == [409] * 4, [a.text for a in answers]
        for answer in answers:
            assert "alice/rex" in answer.json()["detail"] and why in answer.json()["detail"]
    assert jobs.list_jobs() == []
    assert str(_mcp("get_sample_scores", {"user": "alice", "sample": "rex"})) == (
        f"refused: {client.get('/api/samples/alice/rex/prs').json()['detail']}")
    # The human sample and the cohort without the dog answer as before.
    assert client.get("/api/samples/alice/anna/prs").status_code == 200
    assert client.get(f"/api/users/alice/cohorts/{people}/prs").status_code == 200
    assert client.post(f"/api/users/alice/cohorts/{people}/prs", json={"pgs_ids": ["PGS000018"]}).status_code == 202


def test_a_cohort_with_a_member_of_another_species_scores_and_shows_its_human_members(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The review of RM22: one dog in a cohort answered 409 for the whole cohort, its people included. The people
    are shown and scored; the dog has a cell with the reason, is left out of the chart and the summary by name,
    and is in the job as skipped."""
    monkeypatch.setattr(jobs, "create_prs_job", jobs.new_prs_job)
    monkeypatch.setattr(cohort_prs, "distributions", lambda: _distributions(["PGS000010", "PGS000018"]))
    monkeypatch.setattr(prs_assets, "sample_ancestry", lambda folder: {"superpopulation": "EUR", "confidence": 0.95})
    scored_folders: list[str] = []

    def scorer(normalized: Path, pgs_ids: list[str], ancestry: str) -> list[dict]:
        scored_folders.append(normalized.parent.name)
        return [{"pgs_id": i, "percentile": 61.0, "percentile_reliable": True, "match_rate": 0.9, "score": 1.5,
                 "z_score": 1.5, "quality_label": "Moderate", "trait_reported": "Coronary artery disease"}
                for i in pgs_ids]
    monkeypatch.setattr(module_prs, "just_prs_scorer", scorer)
    members = ["alice/anna", "alice/rex", "alice/ben"]
    for member in members:      # each scored once while all three were taken for human
        module_prs.score_ids_cached(_prepared(home, *member.split("/")), ["PGS000010"], "EUR", scorer)
    cohort = client.post("/api/users/alice/cohorts", json={"members": members}).json()["cohort_id"]
    url = f"/api/users/alice/cohorts/{cohort}/prs"
    before = client.get(url).json()
    assert before["scores"][0]["results"]["alice/rex"]["percentile"] == 61.0
    set_species(client, "alice/rex", "Canis lupus familiaris")
    why = species_vocab.capability_refusal("Canis lupus familiaris", "prs")
    assert "dog (Canis lupus familiaris)" in why

    table = client.get(url)
    assert table.status_code == 200, table.text
    table = table.json()
    assert table["members"] == members and table["not_for_species"] == {"alice/rex": why} and table["not_ready"] == {}
    assert [row["pgs_id"] for row in table["scores"]] == ["PGS000010"]
    cells = table["scores"][0]["results"]
    assert (cells["alice/anna"]["source"], cells["alice/anna"]["percentile"], cells["alice/anna"]["reason"]) == ("cohort", 61.0, "")
    assert cells["alice/ben"] == cells["alice/anna"]
    # The dog's cell says why, and shows nothing of the score saved for it earlier.
    assert cells["alice/rex"] == {**dict.fromkeys(cells["alice/anna"], None), "source": "not_for_species", "reason": why,
                                  "caveat": "", "ancestry": "", "quality_label": "", "not_counted": ""}

    names = [("names", n) for n in ("Anna", "Rex", "Ben")]
    chart = client.get(f"{url}/chart", params=[("pgs_ids", "PGS000010"), *names])
    assert chart.status_code == 200, chart.text
    assert {p["sample"] for p in _chart_points(chart.json()) if p.get("pgs_id") == "PGS000010" and "sample" in p} == {"Anna", "Ben"}
    assert chart.json()["usermeta"]["not_for_species"] == {"alice/rex": why}
    summary = client.get(f"{url}/summary", params=[("pgs_ids", "PGS000010"), *names])
    assert summary.status_code == 200, summary.text
    assert [(p["member"], p["label"]) for p in summary.json()["people"]] == [("alice/anna", "Anna"), ("alice/ben", "Ben")]
    assert summary.json()["not_for_species"] == {"alice/rex": why}
    # One name per member is still asked for, the member left out included.
    assert client.get(f"{url}/chart", params=[("pgs_ids", "PGS000010"), *names[:2]]).status_code == 422

    scored_folders.clear()
    started = client.post(url, json={"pgs_ids": ["PGS000018"]})
    assert started.status_code == 202, started.text
    assert [(s["sample_id"], s["status"], s["error"]) for s in started.json()["samples"]] == [
        ("alice/anna", "queued", None), ("alice/rex", "skipped", why), ("alice/ben", "queued", None)]
    record = jobs.read_job(started.json()["job_id"])
    assert [Path(d).name for d in record.prs.sample_dirs] == ["anna", "ben"]
    done = prs_worker.run_prs(jobs.job_dir(record.job_id))
    assert [(s.sample_id, s.status, s.error) for s in done.samples] == [
        ("alice/anna", "succeeded", None), ("alice/rex", "skipped", why), ("alice/ben", "succeeded", None)]
    assert scored_folders == ["anna", "ben"] and done.status == "partial"   # not everyone asked about was scored
    assert not (home / "output" / "alice" / "rex" / PRS_SCORES_DIRNAME / "PGS000018.json").exists()
    after = {row["pgs_id"]: row["results"] for row in client.get(url).json()["scores"]}
    assert after["PGS000018"]["alice/ben"]["percentile"] == 61.0 and after["PGS000018"]["alice/rex"]["reason"] == why
    # The MCP says the same.
    assert _mcp("get_cohort_scores", {"user": "alice", "cohort_id": cohort})["not_for_species"] == {"alice/rex": why}
    # A member whose file is gone is still refused by name, and a cohort of people alone has nobody skipped.
    add_sample(home, "alice", "raw.vcf")
    with_raw = client.post("/api/users/alice/cohorts", json={"members": ["alice/rex", "alice/raw"]}).json()["cohort_id"]
    (home / "input" / "alice" / "raw.vcf").unlink()
    refused = client.post(f"/api/users/alice/cohorts/{with_raw}/prs", json={"pgs_ids": ["PGS000018"]})
    assert refused.status_code == 400 and "alice/raw" in refused.json()["detail"] and "alice/rex" not in refused.json()["detail"]
    set_species(client, "alice/rex", "Homo sapiens")
    assert client.get(url).json()["not_for_species"] == {}
    assert client.get(url).json()["scores"][0]["results"]["alice/rex"]["percentile"] == 61.0


def test_a_comparison_needs_samples_of_one_species_that_has_modules(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The review of RM22: `POST .../comparisons` asked nothing about species, so a dog's file was compared with a
    person's, module by module."""
    started: list[list[str]] = []
    monkeypatch.setattr(jobs, "create_comparison_job",
                        lambda sample_ids, request: started.append(sample_ids) or write_job(home))
    for sample in ("anna", "ben", "rex", "odd"):
        annotated(home, "alice", sample)
    set_species(client, "alice/rex", "Canis lupus familiaris")
    set_species(client, "alice/odd", "unicorn")

    def compare(*samples: str) -> httpx.Response:
        return client.post("/api/users/alice/comparisons", json={"samples": list(samples)})

    mixed = compare("alice/anna", "alice/rex", "alice/ben")
    assert mixed.status_code == 409, mixed.text
    said = mixed.json()["detail"]
    assert said == species_vocab.comparison_refusal(
        {"alice/anna": None, "alice/rex": "Canis lupus familiaris", "alice/ben": None})
    assert "alice/rex" in said and "dog (Canis lupus familiaris)" in said
    assert "alice/anna" not in said and "alice/ben" not in said                 # the people are not blamed
    unknown = compare("alice/odd", "alice/anna")
    assert unknown.status_code == 409 and "alice/odd" in unknown.json()["detail"] and '"unicorn"' in unknown.json()["detail"]
    neither = compare("alice/rex", "alice/odd")
    assert neither.status_code == 409 and "alice/rex" in neither.json()["detail"] and "alice/odd" in neither.json()["detail"]
    assert _mcp("start_comparison", {"user": "alice", "samples": ["alice/anna", "alice/rex"]}) == (
        f"refused: {compare('alice/anna', 'alice/rex').json()['detail']}")
    assert started == [] and not (home / "interim" / "lite_mcp" / "jobs").exists()

    # Two species that both have modules (none does yet beside human: the dog is given them for this test) still
    # may not share a comparison, and each sample is named with its species.
    dog = species_vocab.SPECIES_BY_ID[DOG]
    monkeypatch.setitem(species_vocab.SPECIES_BY_ID, DOG, dog.model_copy(
        update={"capabilities": species_vocab.SpeciesCapabilities(annotation_modules=True)}))
    annotated(home, "alice", "fido")
    set_species(client, "alice/fido", "dog")
    two_species = compare("alice/anna", "alice/rex", "alice/ben")
    assert two_species.status_code == 409
    assert "alice/anna, alice/ben are human (Homo sapiens)" in two_species.json()["detail"]
    assert "alice/rex is dog (Canis lupus familiaris)" in two_species.json()["detail"]
    assert started == []
    assert compare("alice/rex", "alice/fido").status_code == 202                # one species, with modules
    assert compare("alice/anna", "alice/ben").status_code == 202
    assert started == [["alice/rex", "alice/fido"], ["alice/anna", "alice/ben"]]


def test_a_cached_ancestry_is_not_shown_for_a_sample_that_is_not_human(client: TestClient, home: Path) -> None:
    add_sample(home, "alice", "s1.vcf")
    folder = home / "output" / "alice" / "s1"
    normalized = folder / "user_vcf_normalized.parquet"
    pl.DataFrame(QC_ROWS, schema={"chrom": pl.String, "start": pl.UInt32, "ref": pl.String, "alt": pl.String,
                                  "GT": pl.String, "DP": pl.Int32, "GQ": pl.Int32}, orient="row").write_parquet(normalized)
    (folder / sample_qc.SAMPLE_ANCESTRY_FILENAME).write_text(
        json.dumps({"source": sample_qc._source_key(normalized), "superpopulation": "EUR", "confidence": 0.97}),
        encoding="utf-8")
    human = client.get("/api/samples/alice/s1/qc").json()
    assert (human["ancestry"], human["ancestry_confidence"]) == ("EUR", 0.97)
    set_species(client, "alice/s1", "Felis catus")
    cat = client.get("/api/samples/alice/s1/qc").json()
    assert (cat["ancestry"], cat["ancestry_confidence"]) == (None, None)
    assert {k: v for k, v in cat.items() if "ancestry" not in k} == {k: v for k, v in human.items() if "ancestry" not in k}


def test_the_store_states_each_module_s_species_and_filters_by_it(client: TestClient, store_home: Path,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    plain = client.get("/api/store/modules").json()
    assert [(i["species"], i["assembly"], i["species_source"]) for i in plain["items"]] == [(HUMAN, "GRCh38", "default")] * 2
    assert plain["filtered_out"] == 0
    assert client.get("/api/store/modules", params={"species": "human"}).json() == plain
    for_dogs = client.get("/api/store/modules", params={"species": DOG}).json()
    assert (for_dogs["items"], for_dogs["filtered_out"], for_dogs["total"]) == ([], 2, len(STORE_CARDS))
    assert client.get("/api/store/modules", params={"species": "unicorn"}).status_code == 422

    # A card that states its species (the manifest field to come), and one this installation's modules.yaml states.
    cards = [*STORE_CARDS, {"namespace": "vets", "name": "coat", "latest_version": "1.0.0", "species": "Canis lupus familiaris",
                            "assembly": "CanFam3.1"},
             {"namespace": "vets", "name": "whiskers", "latest_version": "1.0.0"}]
    monkeypatch.setattr(sys.modules[__name__], "STORE_CARDS", cards)
    monkeypatch.setitem(module_config.MODULES_CONFIG.module_metadata, module_store.local_key("vets", "whiskers"),
                        ModuleMetadata(species="cat"))
    stated = {i["name"]: (i["species"], i["assembly"], i["species_source"]) for i in client.get("/api/store/modules").json()["items"]}
    assert stated["coat"] == (DOG, "CanFam3.1", "manifest")
    assert stated["whiskers"] == ("felis_catus", species_vocab.SPECIES_BY_ID["felis_catus"].assemblies[0], "config")
    dogs = client.get("/api/store/modules", params={"species": "dog"}).json()
    assert ([i["name"] for i in dogs["items"]], dogs["filtered_out"]) == (["coat"], 3)


def test_the_store_s_card_states_its_species_as_an_object(client: TestClient, store_home: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """Registry 0.44 writes `{"species": 9615, ...}`; read as nothing, a dog module was listed as human (issue 65)."""
    def card(name: str, taxon: int | None, build: str) -> dict:
        return {"namespace": "vets", "name": name, "latest_version": "1.0.0", "genome_build": build,
                "species": {"species": taxon, "name": None, "source": "stated" if taxon else "unknown"}}
    cards = [card("person", 9606, "GRCh38"), card("coat", 9615, "ROS_Cfam_1.0"), card("old_coat", 9615, "CanFam3.1"),
             card("riddle", None, "XYZ1")]
    monkeypatch.setattr(sys.modules[__name__], "STORE_CARDS", cards)
    monkeypatch.setattr(FakeRegistry, "species_asked", [])

    def names(**asked: str) -> list[str]:
        page = client.get("/api/store/modules", params=asked).json()
        assert page["total"] - page["filtered_out"] == len(page["items"])
        return [i["name"] for i in page["items"]]
    listed = {i["name"]: (i["species"], i["assembly"]) for i in client.get("/api/store/modules").json()["items"]}
    assert listed == {"person": (HUMAN, "GRCh38"), "coat": (DOG, "ROS_Cfam_1.0"), "old_coat": (DOG, "CanFam3.1"),
                      "riddle": (species_vocab.UNKNOWN_SPECIES, "XYZ1")}
    assert names(species=HUMAN) == ["person"]
    assert names(species=DOG) == ["coat", "old_coat"]
    assert names(species=DOG, assembly="CanFam3.1") == ["old_coat"]
    assert names(species=HUMAN, assembly="CanFam3.1") == []
    # The store is asked for the species itself, so its total and pages hold; never for every species' page.
    assert FakeRegistry.species_asked == [None, 9606, 9615, 9615, 9606]
    # A taxon that is no number is unknown; a module from before 0.14, human by default, yields to `modules.yaml`.
    read = species_vocab.module_requirement
    assert read({"species": {"species": True, "source": "odd"}, "genome_build": "GRCh38"}).species == species_vocab.UNKNOWN_SPECIES
    old = {"species": {"species": 9606, "source": "pre_0_14_default"}, "genome_build": "GRCh38"}
    assert (read(old).species, read(old).assembly) == (HUMAN, "GRCh38")
    configured = read(old, ModuleMetadata(species="cat", assembly="Felis_catus_9.0"))
    assert (configured.species, configured.assembly, configured.source) == ("felis_catus", "Felis_catus_9.0", "config")
    # A species `modules.yaml` states is one the store cannot know: then nothing is asked of it.
    monkeypatch.setitem(module_config.MODULES_CONFIG.module_metadata, module_store.local_key("vets", "riddle"),
                        ModuleMetadata(species="cat"))
    assert names(species=DOG) == ["coat", "old_coat"] and FakeRegistry.species_asked[-1] is None



def test_the_store_s_listing_namespace_and_order_are_passed_to_it(client: TestClient, store_home: Path,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FakeRegistry, "filters", [])
    assert len(client.get("/api/store/modules").json()["items"]) == len(STORE_CARDS)
    narrowed = client.get("/api/store/modules", params={"group": "curated", "namespace": "someone", "sort": "recent"}).json()
    assert {i["namespace"] for i in narrowed["items"]} == {"someone"}
    assert narrowed["total"] == sum(c["namespace"] == "someone" for c in STORE_CARDS)
    # No choice sends no listing and no namespace (the store then hides its test namespaces), an empty one too.
    client.get("/api/store/modules", params={"namespace": ""})
    assert FakeRegistry.filters == [(None, None, "name"), ("curated", "someone", "recent"), (None, None, "name")]
    for bad in ({"group": "everything"}, {"sort": "price"}):
        assert client.get("/api/store/modules", params=bad).status_code == 422
    assert len(FakeRegistry.filters) == 3


def test_modules_yaml_states_a_store_module_s_species_under_the_key_discovery_finds_it_by(
        client: TestClient, store_home: Path, compiled_module: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The review of RM22: the store listing looked `modules.yaml` up by the module's bare name, discovery by the
    install key (`{namespace}__{name}`), so the two could state different species for one installed module."""
    key = module_store.local_key("vets", "whiskers")
    assert key == "vets__whiskers"
    installed = store_home / "custom_modules" / key
    shutil.copytree(compiled_module, installed)
    # Compiled before 0.14: the only kind of module whose species `modules.yaml` may state. One the 0.14 compiler
    # stamped reads by its own manifest (`genome_build` here), whatever `modules.yaml` says.
    manifest = json.loads((installed / "manifest.json").read_text(encoding="utf-8"))
    manifest["compilation"]["compiler_version"] = "just-dna-compiler 0.13.1"
    (installed / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "STORE_CARDS",
                        [*STORE_CARDS, {"namespace": "vets", "name": "whiskers", "latest_version": "1.0.0"}])

    def both() -> tuple[tuple[str, str, str], tuple[str, str, str]]:
        """(the store listing's, discovery's) species, assembly and source for the one module."""
        card = next(i for i in client.get("/api/store/modules").json()["items"] if i["name"] == "whiskers")
        assert card["local_key"] == key and (installed / "manifest.json").is_file()    # the same module, installed
        found = hf_modules._probe_module_at_path(LocalFileSystem(), str(installed), "file", installed.name,
                                                 str(installed), str(installed))
        assert found is not None and found.name == key
        return ((card["species"], card["assembly"], card["species_source"]),
                (found.species, found.assembly, found.species_source))

    # The store's card states nothing; the installed manifest is from before 0.14, which the format reads as human.
    assert both() == ((HUMAN, "GRCh38", "default"), (HUMAN, "GRCh38", "pre_0_14_default"))
    # The configuration as a refresh leaves it (`hf_modules.refresh_modules`, run by every install): a new object
    # in `module_config`, which discovery reads. The store listing must read that one too, not the one it imported.
    in_force = module_config.MODULES_CONFIG.model_copy(deep=True)
    monkeypatch.setattr(module_config, "MODULES_CONFIG", in_force)
    monkeypatch.setattr(hf_modules, "MODULES_CONFIG", in_force)
    # Stated under the bare name: that is a local module `whiskers`' entry, and applies to neither.
    # (Set in the object the store module imported as well, where the lookup by bare name used to find it.)
    for config in (in_force, store_api.MODULES_CONFIG):
        monkeypatch.setitem(config.module_metadata, "whiskers", ModuleMetadata(species="cat"))
    assert both() == ((HUMAN, "GRCh38", "default"), (HUMAN, "GRCh38", "pre_0_14_default"))
    # Stated under the install key: both say cat, and the species filter follows.
    monkeypatch.setitem(in_force.module_metadata, key, ModuleMetadata(species="Felis catus", assembly="Felis_catus_9.0"))
    cat = ("felis_catus", "Felis_catus_9.0", "config")
    assert both() == (cat, cat)
    assert [i["name"] for i in client.get("/api/store/modules", params={"species": "cat"}).json()["items"]] == ["whiskers"]


@pytest.mark.parametrize(("route", "rows_key", "id_key", "columns"), [
    ("/api/prs/traits", "traits", "trait", ("trait", "also_known_as", "n_scores", "n_with_percentile")),
    ("/api/prs/scores", "scores", "pgs_id", ("concept", "pgs_id", "n_variants", "quality_label", "higher_percentile_means")),
])
def test_a_picker_s_whole_list_is_ordered_by_a_column_with_empty_cells_last(
        client: TestClient, route: str, rows_key: str, id_key: str, columns: tuple[str, ...]) -> None:
    """Anton, 2026-12-25: the picker's columns had no sort arrow. The order is of the whole list, not of the loaded
    page, so pages read in a row are checked together against the same rows sorted here."""
    _prs_catalog_or_skip()
    quality = {"very low": 0, "low": 1, "moderate": 2, "high": 3}

    def key(row: dict, column: str) -> object:
        if column == "concept":
            return (row["concept"].strip() or row["trait"].strip() or row["name"].strip()).lower() or None
        value = row[column]
        if column == "quality_label":
            return quality.get(value.strip().lower())
        return value.strip().lower() or None if isinstance(value, str) else value

    def read(**params: object) -> list[dict]:
        pages = [client.get(route, params={"query": "cholesterol", "limit": 40, "offset": off, **params}).json()[rows_key]
                 for off in (0, 40, 80)]
        return [row for page in pages for row in page]

    unsorted = client.get(route, params={"query": "cholesterol", "limit": 500}).json()[rows_key]
    if not unsorted:
        pytest.skip("no PGS Catalog metadata in this cache")
    for column in columns:
        for descending in (False, True):
            got = [key(r, column) for r in read(sort=column, descending=descending)]
            stated = sorted((k for r in unsorted if (k := key(r, column)) is not None), reverse=descending)
            assert got == (stated + [None] * (len(unsorted) - len(stated)))[:120], (column, descending)
    assert client.get(route, params={"sort": "nonsense"}).status_code == 422


@pytest.mark.parametrize(("route", "rows_key", "filters", "keep"), [
    ("/api/prs/traits", "traits", ["n_scores:ge:5", "trait:contains:CHOLESTEROL"],
     lambda r: r["n_scores"] >= 5 and "cholesterol" in r["trait"].lower()),
    ("/api/prs/traits", "traits", ["also_known_as:null"], lambda r: not r["also_known_as"].strip()),
    ("/api/prs/scores", "scores", ["n_variants:le:100", "concept:contains:cancer"],
     lambda r: (r["n_variants"] or 101) <= 100 and "cancer" in " · ".join([r["concept"], r["trait"], r["name"]]).lower()),
    ("/api/prs/scores", "scores", ["quality_label:eq:High"], lambda r: r["quality_label"] == "High"),
    ("/api/prs/scores", "scores", ["higher_percentile_means:notnull"], lambda r: bool(r["higher_percentile_means"].strip())),
], ids=["bounds-and-words", "empty-cells", "fewer-variants", "quality", "reviewed-direction"])
def test_a_picker_s_filters_hold_for_the_whole_list(client: TestClient, route: str, rows_key: str, filters: list[str], keep) -> None:
    """Anton, 2026-12-25: "a typical bug is when something works only on a part of data". The expected rows come from
    the whole unfiltered list, and the filtered answer is read in small pages, sorted by another column."""
    _prs_catalog_or_skip()

    def read(limit: int, **params: object) -> tuple[int, list[dict]]:
        rows: list[dict] = []
        while True:
            page = client.get(route, params={"limit": limit, "offset": len(rows), **params}).json()
            rows += page[rows_key]
            if not page[rows_key] or len(rows) >= page["total"]:
                return page["total"], rows

    _, everything = read(500)
    if not everything:
        pytest.skip("no PGS Catalog metadata in this cache")
    ident = "trait" if rows_key == "traits" else "pgs_id"
    expected = {r[ident] for r in everything if keep(r)}
    assert expected and len(expected) < len(everything)
    total, rows = read(min(500, max(40, len(expected) // 3)), filter=filters, sort=ident)
    assert total == len(rows) == len(expected) and {r[ident] for r in rows} == expected
    for bad in ("nonsense:eq:1", "pgs_ids:notnull"):
        assert client.get(route, params={"filter": bad}).status_code == 400
