"""The HTTP API (`just_dna_lite.api`): every route, against real files in a temporary installation.

The API is the MCP server's logic behind HTTP routes, so most tests hold a route's answer equal to
what the MCP's own function gives for the same state on disk, and the rest pin what only HTTP adds:
status codes, the public demo's refusals, the report files, and the event stream of a job.

The module in these tests is a vendored spec compiled at test time and probed the way discovery
probes a local module. One test starts a real worker process (for a sample that does not exist, so
it ends at once) and follows it through the event stream.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from fsspec.implementations.local import LocalFileSystem
from just_dna_compiler.compiler import compile_module
from typer.testing import CliRunner

from just_dna_lite.api.app import UI_DIST_ENV, create_app, default_ui_dist, resolve_report_file
from just_dna_lite.api.cli import API_PORT_ENV, DEFAULT_API_PORT, resolve_api_port
from just_dna_lite.cli import app as pipelines_app
from just_dna_pipelines.annotation import hf_modules
from just_dna_pipelines.lite_mcp import catalog, jobs, server
from just_dna_pipelines.module_config import get_immutable_config

REPO_ROOT = Path(__file__).resolve().parent.parent
MODULE = "hfe_compound_het"
MODULE_SPEC = REPO_ROOT / "just-dna-pipelines" / "tests" / "fixtures" / "phenotypes" / MODULE
JOB_ID = "20260926T000000Z-deadbeef"
POLL_SECONDS = 0.05

EXPECTED_ROUTES = {
    ("GET", "/api/status"),
    ("GET", "/api/samples"),
    ("GET", "/api/samples/{user}/{sample}/reports"),
    ("GET", "/api/reports/{user}/{sample}/{name}"),
    ("GET", "/api/modules"),
    ("POST", "/api/modules/install"),
    ("DELETE", "/api/modules/{name}"),
    ("POST", "/api/annotations"),
    ("GET", "/api/jobs"),
    ("GET", "/api/jobs/{job_id}"),
    ("GET", "/api/jobs/{job_id}/events"),
    ("POST", "/api/jobs/{job_id}/cancel"),
    ("GET", "/api/jobs/{job_id}/results"),
    ("GET", "/api/jobs/{job_id}/modules/{module}/validation"),
    ("GET", "/api/jobs/{job_id}/modules/{module}/rows"),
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
    assert client.get(f"/api/jobs/{JOB_ID}").json()["status"] == "succeeded"
    assert read_events(client.get(f"/api/jobs/{JOB_ID}/events"))[-1][0] == "end"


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
        deadline = time.monotonic() + 180
        status: dict | None = None
        while status is None:
            assert proc.poll() is None and time.monotonic() < deadline, log.read_text(encoding="utf-8")
            try:
                status = httpx.get(f"http://127.0.0.1:{port}/api/status", timeout=5, trust_env=False).json()
            except httpx.TransportError:
                time.sleep(0.5)
        assert status["samples"] == 1
        assert Path(status["dagster_home"]) == home / "dagster"
    finally:
        proc.terminate()
        proc.wait(timeout=30)
