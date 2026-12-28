"""The API routes the old UI's panels had and the new UI lacked: prediction runs, the local model settings, the
module store account and publishing, and uploading your own module.

Against real files in a temporary installation, as `test_api.py`. Patched only where the real thing would leave
the machine or start a process: the registry client (its server), the worker spawn (a job is recorded, not run),
and ``set_env_var`` (it writes the checkout's ``.env``). The local model test talks to a real OpenAI-compatible
server on localhost (`fake_openai`). Every route that takes a secret is checked never to send it back.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import httpx
import pytest
from fake_openai import FakeUpstream, free_port, upstream  # noqa: F401 - fixtures by name
from fastapi.testclient import TestClient
from just_dna_compiler.compiler import compile_module
from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME
from just_dna_pipelines.lite_mcp import catalog, jobs, server, turn
from just_dna_pipelines.lite_mcp.catalog import InstallError, InstallResult
from just_dna_pipelines.module_config import default_registry_store, get_registry_stores
from just_dna_pipelines.module_registry import copy_spec_files
from just_dna_pipelines.predictions.download import model_files_present
from just_dna_pipelines.predictions.models import (
    DEFAULT_PREDICTION_MODEL,
    PREDICTION_MODELS,
    REGISTERED_MODELS,
    UNPUBLISHED_REVISION,
    is_superseded,
)
from just_dna_pipelines.predictions.run_config import MAX_REGION_BP
from just_dna_registry.client import VersionMismatchError
from just_dna_registry.version import VersionInfo
from just_dna_lite.registry_errors import describe_contract_mismatch

from just_dna_lite.api import local_model, own_modules, registry, registry_account
from just_dna_lite.api.app import create_app
from just_dna_lite import local_llm, registry_identity

REPO_ROOT = Path(__file__).resolve().parent.parent
MODULE = "hfe_compound_het"
MODULE_SPEC = REPO_ROOT / "just-dna-pipelines" / "tests" / "fixtures" / "phenotypes" / MODULE
SECRET = "sk-test-0123456789abcdef-never-shown"
PROXY_VARS = ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")

NEW_ROUTES = {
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
}


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty installation (as in test_api.py), with no local model configured and no proxy to localhost."""
    for name, folder in (
        ("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"),
        ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
        ("JUST_DNA_PIPELINES_INPUT_DIR", "input"),
        ("DAGSTER_HOME", "dagster"),
    ):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "false")
    for name in (local_llm.BASE_URL_ENV, local_llm.MODEL_ENV, local_llm.API_KEY_ENV, *PROXY_VARS):
        monkeypatch.delenv(name, raising=False)
    for store in get_registry_stores():
        if store.token_env:
            monkeypatch.delenv(store.token_env, raising=False)
    monkeypatch.setattr(registry_identity, "identity_path", lambda: tmp_path / "interim" / "registry_identity.json")
    return tmp_path


@pytest.fixture
def client(home: Path) -> Iterator[TestClient]:
    with TestClient(create_app(poll_seconds=0.05, ui_dist=home / "no-ui-build")) as test_client:
        yield test_client


@pytest.fixture
def immutable(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")


@pytest.fixture
def env_writes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """`set_env_var` without touching the checkout's `.env`: records each write and sets os.environ."""
    written: list[tuple[str, str]] = []

    def record(name: str, value: str) -> None:
        written.append((name, value))
        monkeypatch.setenv(name, value)

    monkeypatch.setattr(local_model, "set_env_var", record)
    monkeypatch.setattr(registry_account, "set_env_var", record)
    monkeypatch.setattr(registry, "set_env_var", record)
    return written


@pytest.fixture
def no_spawn(monkeypatch: pytest.MonkeyPatch) -> None:
    """Jobs are recorded exactly as the routes record them, but no worker process starts."""
    monkeypatch.setattr(jobs, "create_prediction_job", jobs.new_prediction_job)
    monkeypatch.setattr(jobs, "create_module_build_job", jobs.new_module_build_job)


def job_dirs(home: Path) -> list[Path]:
    root = home / "interim" / "lite_mcp" / "jobs"
    return sorted(root.iterdir()) if root.is_dir() else []


def add_prepared_sample(home: Path, user: str, sample: str, build: str | None = "GRCh38",
                        annotated: bool = True) -> Path:
    """A VCF, its normalized parquet (empty: nothing here reads it), the build record and an analysis manifest."""
    vcf = home / "input" / user / f"{sample}.vcf"
    vcf.parent.mkdir(parents=True, exist_ok=True)
    vcf.write_text("##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\n", encoding="utf-8")
    out = home / "output" / user / sample
    out.mkdir(parents=True, exist_ok=True)
    (out / "user_vcf_normalized.parquet").write_bytes(b"")
    if build is not None:
        (out / VCF_FACET_NAME).write_text(json.dumps({"assembly_label": build}), encoding="utf-8")
    if annotated:
        (out / "modules").mkdir(exist_ok=True)
        (out / "modules" / "manifest.json").write_text("{}", encoding="utf-8")
    return out


# --- The surface ------------------------------------------------------------------------------------------


def test_the_schema_lists_the_new_routes_once_each(client: TestClient) -> None:
    schema = client.get("/openapi.json").json()
    routes = {(method.upper(), path) for path, item in schema["paths"].items() for method in item}
    assert NEW_ROUTES <= routes
    operation_ids = [op["operationId"] for item in schema["paths"].values() for op in item.values()]
    assert len(set(operation_ids)) == len(operation_ids)


@pytest.mark.usefixtures("immutable")
@pytest.mark.parametrize(
    ("method", "url", "body"),
    [
        ("POST", "/api/samples/public/s/predictions", {}),
        ("POST", "/api/jobs/20261222-120000-abcdef/again", {}),
        ("PUT", "/api/settings/local-model", {"base_url": "http://127.0.0.1:1/v1"}),
        ("POST", "/api/settings/local-model/test", {}),
        ("PUT", "/api/registry/stores/prod/token", {"token": SECRET}),
        ("DELETE", "/api/registry/stores/prod/token", None),
        ("POST", "/api/registry/stores/prod/check", {"module": MODULE, "namespace": "ns"}),
        ("POST", "/api/registry/stores/prod/account", {"display_name": "Alice"}),
        ("POST", "/api/registry/stores/prod/namespaces", {"namespace": "ns"}),
        ("GET", "/api/registry/stores/prod/published/ns", None),
        ("GET", "/api/registry/stores/prod/published/ns/m/versions", None),
        ("PATCH", "/api/registry/stores/prod/published/ns/m/versions/1.0.0", {"withdrawn": True}),
        ("PUT", "/api/registry/stores/prod/published/ns/m/versions/1.0.0/logo", None),
        ("POST", "/api/registry/stores/prod/publish", {"module": MODULE, "namespace": "ns"}),
    ],
)
def test_the_public_demo_refuses_every_change(client: TestClient, home: Path, env_writes: list,
                                              method: str, url: str, body: dict) -> None:
    add_prepared_sample(home, "public", "s")
    response = client.request(method, url, json=body)
    assert response.status_code == 403
    assert "turned off on this public demo" in response.json()["detail"]
    assert env_writes == []
    assert job_dirs(home) == []
    assert not registry_identity.identity_path().exists()


@pytest.mark.usefixtures("immutable")
def test_the_public_demo_refuses_a_module_upload(client: TestClient, home: Path) -> None:
    response = client.post("/api/modules/uploads", files={"file": ("m.zip", spec_zip(MODULE_SPEC), "application/zip")})
    assert response.status_code == 403
    assert not own_modules.uploads_dir().exists()


@pytest.mark.usefixtures("immutable")
def test_the_public_demo_hides_the_settings_and_any_account(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(local_llm.BASE_URL_ENV, "http://127.0.0.1:11434/v1")
    monkeypatch.setenv(local_llm.API_KEY_ENV, SECRET)
    store = default_registry_store()
    registry_identity.save_store_identity(store.key, {"token": SECRET, "account": "alice", "namespaces": ["a"]})

    settings = client.get("/api/settings/local-model")
    assert settings.json() == {"available": False, "base_url": "", "model": "", "api_key_set": False,
                               "configured": False}
    stores = client.get("/api/registry/stores")
    assert all(not s["token_set"] and not s["account"] and not s["namespaces"] for s in stores.json()["stores"])
    assert SECRET not in settings.text + stores.text


# --- Prediction runs --------------------------------------------------------------------------------------


def test_the_models_are_the_registry_s_with_their_limits(client: TestClient) -> None:
    listing = client.get("/api/predictions/models").json()
    assert [m["id"] for m in listing["models"]] == list(PREDICTION_MODELS)
    for card in listing["models"]:
        model = PREDICTION_MODELS[card["id"]]
        assert card["title"] == model.title and card["licence"] == model.licence
        assert card["card_url"] == model.model_card_url
        assert card["cached"] is model_files_present(model)
    assert listing["default_model"] in PREDICTION_MODELS
    assert listing["max_region_bp"] == MAX_REGION_BP
    assert 1 <= listing["default_max_variants"] <= listing["max_variants_limit"]


@pytest.mark.usefixtures("no_spawn")
def test_a_prediction_is_a_job_of_its_own_kind_with_what_was_asked(client: TestClient, home: Path) -> None:
    add_prepared_sample(home, "alice", "s1")
    body = {"model_id": "krongenome_f", "variant_set": "region", "region": "chr7:117,559,000-117,560,000",
            "max_variants": 7}
    response = client.post("/api/samples/alice/s1/predictions", json=body)
    assert response.status_code == 202, response.text
    view = response.json()
    assert view["kind"] == "prediction" and view["status"] == "queued"
    assert response.headers["Location"] == f"/api/jobs/{view['job_id']}"
    assert [s["sample_id"] for s in view["samples"]] == ["alice/s1"]

    record = jobs.read_job(view["job_id"])
    assert record.prediction is not None
    assert record.prediction.model_dump(exclude={"user", "sample_id"}) == body
    assert (record.prediction.user, record.prediction.sample_id) == ("alice", "alice/s1")
    assert client.get(f"/api/jobs/{view['job_id']}").json()["kind"] == "prediction"
    assert view["job_id"] in [j["job_id"] for j in client.get("/api/jobs").json()]

    # A second run of the same sample waits for the first, as the old panel's per-file running state did.
    again = client.post("/api/samples/alice/s1/predictions", json=body)
    assert again.status_code == 409 and view["job_id"] in again.json()["detail"]
    assert len(job_dirs(home)) == 1


@pytest.mark.usefixtures("no_spawn")
@pytest.mark.parametrize(
    ("build", "annotated", "body", "needle"),
    [
        ("GRCh37", True, {}, "GRCh37"),                                     # prepared before the lift
        ("CHM13", True, {}, "CHM13"),                                       # a build the app does not convert
        ("GRCh38", False, {}, "Run an analysis first"),                    # the annotated set needs an analysis
        ("GRCh38", False, {"variant_set": "region"}, "Give a region"),
        ("GRCh38", False, {"variant_set": "region", "region": f"1:1-{MAX_REGION_BP + 1}"}, "the limit is"),
        ("GRCh38", False, {"variant_set": "region", "region": "nonsense"}, "not of the form"),
        ("GRCh38", True, {"model_id": "no_such_model"}, "Unknown prediction model"),
    ],
)
def test_a_sample_that_cannot_be_predicted_is_refused_with_the_reason(
    client: TestClient, home: Path, build: str, annotated: bool, body: dict, needle: str
) -> None:
    add_prepared_sample(home, "alice", "s1", build=build, annotated=annotated)
    response = client.post("/api/samples/alice/s1/predictions", json=body)
    assert response.status_code == 400
    assert needle in response.json()["detail"]
    assert job_dirs(home) == []


def test_a_prediction_of_the_default_model_starts_through_the_queue_as_a_heavy_job(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker is `lite_mcp.turn` waiting for its turn, then the prediction worker; never the worker directly."""
    started: list[list[str]] = []

    class _Process:
        pid = os.getpid()

    def _popen(argv: list[str], **kwargs: object) -> _Process:
        started.append(argv)
        return _Process()

    monkeypatch.setattr(jobs.subprocess, "Popen", _popen)
    add_prepared_sample(home, "alice", "s1", build="GRCh38", annotated=True)
    response = client.post("/api/samples/alice/s1/predictions", json={})
    assert response.status_code == 202, response.text
    record = jobs.read_job(response.json()["job_id"])
    assert record.kind == "prediction" and record.kind in turn.HEAVY_KINDS
    assert record.prediction.model_id == DEFAULT_PREDICTION_MODEL == client.get("/api/predictions/models").json()["default_model"]
    assert started == [[sys.executable, "-m", jobs.TURN_MODULE, jobs.PREDICTION_WORKER_MODULE, str(jobs.job_dir(record.job_id))]]


def test_a_model_card_says_its_heads_and_an_unpublished_model_is_neither_listed_nor_run(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listing = client.get("/api/predictions/models").json()
    assert [m["id"] for m in listing["models"]] == [m.id for m in REGISTERED_MODELS if m.is_published]
    for card in listing["models"]:
        model = PREDICTION_MODELS[card["id"]]
        assert card["heads"] == list(model.heads) and card["seconds_per_variant"] == model.seconds_per_variant
        assert card["superseded"] is is_superseded(model)
    # A registered model with no pinned revision: refused by name with its reason, no job made.
    first = REGISTERED_MODELS[0]
    unpublished = first.model_copy(update={"id": "zz_unpublished", "title": "Zz model", "revision": UNPUBLISHED_REVISION})
    monkeypatch.setattr("just_dna_pipelines.predictions.models.REGISTERED_MODELS", (*REGISTERED_MODELS, unpublished))
    add_prepared_sample(home, "alice", "s1", build="GRCh38", annotated=True)
    response = client.post("/api/samples/alice/s1/predictions", json={"model_id": unpublished.id})
    assert response.status_code == 400
    assert "Zz model is not published yet" in response.json()["detail"]
    assert job_dirs(home) == []


@pytest.mark.usefixtures("no_spawn")
@pytest.mark.parametrize(("species", "said"), [
    ("Canis lupus familiaris", "Prediction models are not available for dog (Canis lupus familiaris) genomes yet: "
                               "the packaged models are set to human DNA and cannot be told the species yet."),
    ("Danio rerio", "Prediction models are not available for zebrafish (Danio rerio) genomes yet: "
                    "the packaged models are set to human DNA and cannot be told the species yet."),
    ("Other", "No analysis exists for other species yet"),
])
def test_a_prediction_for_another_species_is_refused_in_words_about_prediction_models(
        client: TestClient, home: Path, species: str, said: str) -> None:
    """The review of RM22: the refusal came from `build_refusal`, which speaks of modules and of analysis being
    switched off; a prediction runs no module."""
    add_prepared_sample(home, "alice", "rex")
    body = {"variant_set": "region", "region": "chr7:117,559,000-117,560,000"}
    assert client.patch("/api/samples/alice/rex/details", json={"species": species}).status_code == 200
    response = client.post("/api/samples/alice/rex/predictions", json=body)
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert said in detail and "modules exist" not in detail and "switched off" not in detail
    assert job_dirs(home) == []
    assert client.patch("/api/samples/alice/rex/details", json={"species": "Homo sapiens"}).status_code == 200
    assert client.post("/api/samples/alice/rex/predictions", json=body).status_code == 202


@pytest.mark.usefixtures("no_spawn")
def test_a_prediction_needs_a_prepared_listed_sample_and_a_cap_in_range(client: TestClient, home: Path) -> None:
    assert client.post("/api/samples/alice/nobody/predictions", json={}).status_code == 404
    out = add_prepared_sample(home, "alice", "s1")
    (out / "user_vcf_normalized.parquet").unlink()
    response = client.post("/api/samples/alice/s1/predictions", json={})
    assert response.status_code == 400 and "has not been read yet" in response.json()["detail"]
    for cap in (0, 201):
        assert client.post("/api/samples/alice/s1/predictions", json={"max_variants": cap}).status_code == 422
    assert client.post("/api/samples/alice/..%2Fx/predictions", json={}).status_code in (400, 404)
    assert job_dirs(home) == []


def finish(job_id: str, status: str = "succeeded") -> None:
    jobs.save_job(jobs.read_job(job_id).model_copy(update={"status": status}))


@pytest.mark.usefixtures("no_spawn")
def test_a_finished_run_starts_again_with_exactly_what_it_was_asked(client: TestClient, home: Path,
                                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    """The Reflex UI's re-run, for every kind: a new job, the same request, the old job's record untouched."""
    monkeypatch.setattr(jobs, "create_comparison_job", jobs.new_comparison_job)
    monkeypatch.setattr(jobs, "create_prs_job", jobs.new_prs_job)
    for sample in ("s1", "s2"):
        add_prepared_sample(home, "alice", sample)
    pair = ["alice/s2", "alice/s1"]
    asked = {
        "comparison": client.post("/api/users/bob/comparisons", json={
            "samples": pair, "labels": ["Zoë", "Al"], "allow_mismatch": True}),
        "prs": client.post("/api/samples/alice/s1/prs", json={"pgs_ids": ["PGS000018", "PGS000004"]}),
        "prediction": client.post("/api/samples/alice/s1/predictions", json={
            "variant_set": "region", "region": "7:117,559,000-117,560,000", "max_variants": 7}),
    }
    for kind, first in asked.items():
        assert first.status_code == 202, first.text
        old_id = first.json()["job_id"]
        going = client.post(f"/api/jobs/{old_id}/again", json={})
        assert going.status_code == 409 and "still going" in going.json()["detail"]
        finish(old_id, "failed")
        before = jobs.read_job(old_id)
        again = client.post(f"/api/jobs/{old_id}/again", json={})
        assert again.status_code == 202, again.text
        new = jobs.read_job(again.json()["job_id"])
        assert new.job_id != old_id and new.kind == kind and new.status == "queued" and new.error is None
        assert getattr(new, kind) == getattr(before, kind) and new.request == before.request
        assert [s.requested for s in new.samples] == [s.requested for s in before.samples]
        assert jobs.read_job(old_id) == before
        assert client.post(f"/api/jobs/{old_id}/again", json={"read_file_again": True}).status_code == 400


@pytest.mark.usefixtures("no_spawn")
def test_an_annotation_run_again_keeps_its_scores_and_columns_and_can_read_the_file_anew(
        client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    started: list[dict] = []

    def start(**asked: object) -> object:
        started.append(asked)
        return server._view(jobs.read_job(old.job_id))

    old = jobs.JobRecord(
        job_id="20261222-120000-abcdef", status="succeeded", created_at=jobs.utc_now(),
        request=jobs.JobRequest(samples=["/x/family.vcf"], modules=["m"], user="alice", ensembl=True,
                                pgs_ids=["PGS000018"], vcf_samples={"/x/family.vcf": "child"}),
        samples=[jobs.SampleRun(requested="/x/family.vcf", sample_id="alice/family", status="succeeded")],
        log_path=str(home / "interim" / "lite_mcp" / "jobs" / "20261222-120000-abcdef" / "worker.log"))
    jobs.save_job(old)
    monkeypatch.setattr(server, "start_annotation", start)
    for anew in (False, True):
        assert client.post(f"/api/jobs/{old.job_id}/again", json={"read_file_again": anew}).status_code == 202
    same = {"samples": ["alice/family"], "modules": ["m"], "user": "alice", "ensembl": True, "pgs_ids": ["PGS000018"],
            "vcf_samples": {"alice/family": "child"}}
    assert started == [same | {"reuse_normalized": True}, same | {"reuse_normalized": False}]


@pytest.mark.usefixtures("no_spawn")
def test_a_run_whose_sample_no_longer_fits_and_a_kind_with_no_rerun_are_refused(client: TestClient, home: Path) -> None:
    out = add_prepared_sample(home, "alice", "s1")
    first = client.post("/api/samples/alice/s1/predictions", json={}).json()["job_id"]
    finish(first)
    (out / "modules" / "manifest.json").unlink()
    gone = client.post(f"/api/jobs/{first}/again", json={})
    assert gone.status_code == 400 and "Run an analysis first" in gone.json()["detail"]
    (home / "input" / "alice" / "s1.vcf").unlink()
    assert client.post(f"/api/jobs/{first}/again", json={}).status_code == 404
    download = jobs.new_zenodo_import_job("alice", "https://zenodo.org/records/1").job_id
    finish(download)
    assert client.post(f"/api/jobs/{download}/again", json={}).status_code == 400
    assert client.post("/api/jobs/no-such-job/again", json={}).status_code == 404
    assert len(job_dirs(home)) == 2


def test_a_prediction_report_is_listed_with_the_sample_s_reports_as_one(client: TestClient, home: Path) -> None:
    out = add_prepared_sample(home, "alice", "s1")
    reports = out / "reports"
    reports.mkdir()
    stem = PREDICTION_MODELS["krongenome_f"].output_stem
    names = {f"{stem}_20261222_120000.html": "prediction", "longevity_report_20261222.html": "annotation"}
    for name in names:
        (reports / name).write_text("<html></html>", encoding="utf-8")
    listed = client.get("/api/samples/alice/s1/reports").json()
    assert {r["name"]: r["kind"] for r in listed} == names


# --- The local model settings -----------------------------------------------------------------------------


def test_saving_the_local_model_writes_the_old_form_s_variables_and_never_returns_the_key(
    client: TestClient, env_writes: list[tuple[str, str]]
) -> None:
    assert client.get("/api/settings/local-model").json() == {
        "available": True, "base_url": "", "model": "", "api_key_set": False, "configured": False}

    saved = client.put("/api/settings/local-model",
                       json={"base_url": " http://127.0.0.1:11434/v1/ ", "model": "llama3.2", "api_key": SECRET})
    assert saved.status_code == 200
    assert saved.json() == {"available": True, "base_url": "http://127.0.0.1:11434/v1", "model": "llama3.2",
                            "api_key_set": True, "configured": True}
    assert dict(env_writes) == {local_llm.BASE_URL_ENV: "http://127.0.0.1:11434/v1", local_llm.MODEL_ENV: "llama3.2",
                                local_llm.API_KEY_ENV: SECRET}
    assert local_llm.local_llm_config() == local_llm.LocalLlmConfig(
        base_url="http://127.0.0.1:11434/v1", model="llama3.2", api_key=SECRET)

    # Leaving the key out keeps it; clearing it removes it; neither answer carries it.
    env_writes.clear()
    kept = client.put("/api/settings/local-model", json={"base_url": "http://127.0.0.1:11434/v1"})
    assert kept.json()["api_key_set"] is True and local_llm.API_KEY_ENV not in dict(env_writes)
    cleared = client.put("/api/settings/local-model", json={"base_url": "", "clear_api_key": True})
    assert cleared.json() == {"available": True, "base_url": "", "model": "", "api_key_set": False,
                              "configured": False}
    for response in (saved, kept, cleared, client.get("/api/settings/local-model")):
        assert SECRET not in response.text


def test_an_address_that_is_not_a_url_is_refused_and_nothing_is_written(
    client: TestClient, env_writes: list[tuple[str, str]]
) -> None:
    for bad in ("ftp://host/v1", "localhost:11434", "http://"):
        response = client.put("/api/settings/local-model", json={"base_url": bad, "api_key": SECRET})
        assert response.status_code == 400 and SECRET not in response.text
        response = client.post("/api/settings/local-model/test", json={"base_url": bad})
        assert response.status_code == 400
    assert env_writes == []


@pytest.mark.parametrize(("model", "ok", "needle"), [("", True, "fake-small"), ("nope", False, "does not list 'nope'")])
def test_test_connection_says_what_the_server_lists(client: TestClient, upstream: FakeUpstream,  # noqa: F811
                                                    model: str, ok: bool, needle: str) -> None:
    response = client.post("/api/settings/local-model/test",
                           json={"base_url": upstream.base_url, "model": model, "api_key": SECRET})
    assert response.status_code == 200
    assert response.json()["ok"] is ok
    assert needle in response.json()["message"] and upstream.base_url in response.json()["message"]
    assert SECRET not in response.text


def test_test_connection_uses_the_saved_settings_and_names_a_dead_server(
    client: TestClient, env_writes: list, upstream: FakeUpstream  # noqa: F811
) -> None:
    client.put("/api/settings/local-model", json={"base_url": upstream.base_url})
    assert client.post("/api/settings/local-model/test", json={}).json()["ok"] is True
    dead = f"http://127.0.0.1:{free_port()}/v1"
    answer = client.post("/api/settings/local-model/test", json={"base_url": dead}).json()
    assert answer["ok"] is False and dead in answer["message"]


def test_the_saved_key_goes_only_to_the_saved_address(
    client: TestClient, upstream: FakeUpstream, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    """The review, 2026-12-22: a test of any address the body named was sent the saved key."""
    upstream.model_list_auth.clear()                                    # the fake server is shared between tests
    monkeypatch.setenv(local_model.API_KEY_ENV, SECRET)
    monkeypatch.setenv(local_model.BASE_URL_ENV, f"http://127.0.0.1:{free_port()}/v1")   # saved: another server
    assert client.post("/api/settings/local-model/test", json={"base_url": upstream.base_url}).json()["ok"] is True
    assert len(upstream.model_list_auth) == 1 and SECRET not in upstream.model_list_auth[0]   # not to a server not saved
    monkeypatch.setenv(local_model.BASE_URL_ENV, upstream.base_url + "/")
    client.post("/api/settings/local-model/test", json={"base_url": upstream.base_url})
    assert upstream.model_list_auth[-1] == f"Bearer {SECRET}"            # the saved address still gets its key


def test_test_connection_gives_up_after_its_bound(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """A server that accepts the connection and never answers holds the test for the bound, not the SDK's 300 s."""
    monkeypatch.setattr(local_model, "TEST_TIMEOUT_S", 0.5)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen(8)
        url = f"http://127.0.0.1:{silent.getsockname()[1]}/v1"
        answer = client.post("/api/settings/local-model/test", json={"base_url": url}).json()
    assert answer["ok"] is False
    assert url in answer["message"] and "did not list its models within 0.5 seconds" in answer["message"]


# --- A report's Local model button ------------------------------------------------------------------------

REPORT_HTML = ('<html><head><title>r</title></head><body><div class="ai-explain-links" data-q="Explain%20rs1">'
               '<a class="ai-explain-link" href="https://chatgpt.com/?q=">x</a></div></body></html>')


def add_report(home: Path) -> Path:
    reports = add_prepared_sample(home, "alice", "s1") / "reports"
    reports.mkdir()
    (reports / "report.html").write_text(REPORT_HTML, encoding="utf-8")
    return reports / "report.html"


def test_a_served_report_and_comparison_gain_the_button_only_while_a_model_is_set_up(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = add_report(home)
    comparison = home / "output" / "alice" / "comparisons" / "both.html"
    comparison.parent.mkdir(parents=True)
    comparison.write_text(REPORT_HTML, encoding="utf-8")
    views = ("/api/reports/alice/s1/report.html", "/api/users/alice/comparisons/both.html")
    for view in views:
        assert client.get(view).content == report.read_bytes()

    monkeypatch.setenv(local_llm.BASE_URL_ENV, "http://127.0.0.1:11434/v1")
    monkeypatch.setenv(local_llm.MODEL_ENV, "llama3.2")
    monkeypatch.setenv(local_llm.API_KEY_ENV, SECRET)
    for view in views:
        served = client.get(view)
        assert served.status_code == 200 and served.headers["content-type"].startswith("text/html")
        head, _, body = served.text.rpartition("</head>")   # the button's own code mentions the tag in a comment
        assert body == REPORT_HTML.partition("</head>")[2], "the report itself is unchanged"
        assert head.startswith(REPORT_HTML.partition("</head>")[0])
        assert f'"endpoint": "{local_model.EXPLAIN_PATH}"' in head and '"model": "llama3.2"' in head
        assert head.count(f"window.{local_llm.REPORT_CONFIG_GLOBAL} =") == 1
        assert SECRET not in served.text
    # A saved copy has no backend to ask: byte for byte, whatever is set up.
    assert client.get(views[0] + "/download").content == report.read_bytes()
    # An address that is not a URL counts as no model.
    monkeypatch.setenv(local_llm.BASE_URL_ENV, "localhost:11434")
    assert client.get(views[0]).content == report.read_bytes()


def test_the_public_demo_serves_reports_without_the_button(client: TestClient, home: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    reports = add_prepared_sample(home, "public", "open") / "reports"
    reports.mkdir()
    (reports / "report.html").write_text(REPORT_HTML, encoding="utf-8")
    monkeypatch.setenv(local_llm.BASE_URL_ENV, "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")
    assert client.get("/api/reports/public/open/report.html").text == REPORT_HTML


def test_the_question_is_answered_by_the_saved_model_as_streamed_text(
    client: TestClient, upstream: FakeUpstream, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    monkeypatch.setenv(local_llm.BASE_URL_ENV, upstream.base_url)
    question = "Explain rs1 A/G\nin plain words: żółć"
    before = len(upstream.received)
    answer = client.post(local_model.EXPLAIN_PATH, json={"prompt": f"  {question}  "})
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"].startswith("text/plain")
    model = answer.headers["x-local-model"]
    assert answer.text == upstream.answer_for(model, question)
    assert len(upstream.received) == before + 1


@pytest.mark.parametrize(("setup", "prompt", "code", "needle"), [
    ("none", "Explain rs1", 503, "No local model is set up"),
    ("configured", "   ", 422, "empty"),
    ("configured", "x" * (local_llm.MAX_PROMPT_CHARS + 1), 413, f"the limit is {local_llm.MAX_PROMPT_CHARS}"),
    ("immutable", "Explain rs1", 403, "public demo"),
])
def test_a_question_that_cannot_be_asked_never_reaches_the_model(
    client: TestClient, upstream: FakeUpstream, monkeypatch: pytest.MonkeyPatch,  # noqa: F811
    setup: str, prompt: str, code: int, needle: str,
) -> None:
    if setup != "none":
        monkeypatch.setenv(local_llm.BASE_URL_ENV, upstream.base_url)
    if setup == "immutable":
        monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")
    before = len(upstream.received)
    response = client.post(local_model.EXPLAIN_PATH, json={"prompt": prompt})
    assert response.status_code == code and needle in response.json()["detail"]
    # Another site can post text/plain without a preflight; only a JSON body is read.
    plain = client.post(local_model.EXPLAIN_PATH, content=b'{"prompt": "Explain rs1"}', headers={"content-type": "text/plain"})
    assert plain.status_code in (403, 422)
    assert len(upstream.received) == before


def test_a_model_server_that_is_not_running_is_named_in_a_502(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    dead = f"http://127.0.0.1:{free_port()}/v1"
    monkeypatch.setenv(local_llm.BASE_URL_ENV, dead)
    answer = client.post(local_model.EXPLAIN_PATH, json={"prompt": "Explain rs1"})
    assert answer.status_code == 502 and dead in answer.text


# --- The module store account and publishing --------------------------------------------------------------


class FakeRegistry:
    """Stands in for the registry server: what it was asked, and what it answers."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.whoami_answer: dict | Exception = {"account": "alice-1a2b3c", "namespaces": ["alice"],
                                                "display_name": "Alice"}
        self.validation = SimpleNamespace(valid=True, would_publish_module_level=True, errors=[],
                                          warnings=["a warning"], published_elsewhere=[])
        self.check_answer: Any = SimpleNamespace(validation=self.validation, would_publish=True, skipped_reason=None)
        self.publish_answer: Any = SimpleNamespace(artifact=SimpleNamespace(digest="sha256:server"))

    def client(self, url: str, token: str | None, timeout: float = 600.0) -> FakeRegistry:
        self.calls.append(("client", (url, token)))
        return self

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def whoami(self) -> dict:
        self.calls.append(("whoami", None))
        if isinstance(self.whoami_answer, Exception):
            raise self.whoami_answer
        return self.whoami_answer

    def check(self, namespace: str, name: str, spec_dir: Path, pack: bool = False) -> Any:
        self.calls.append(("check", (namespace, name, Path(spec_dir), pack)))
        if isinstance(self.check_answer, Exception):
            raise self.check_answer
        return self.check_answer

    def validate(self, namespace: str, name: str, spec_dir: Path, pack: bool = False) -> Any:
        self.calls.append(("validate", (namespace, name, Path(spec_dir), pack)))
        return self.validation

    def publish(self, namespace: str, name: str, version: str, spec_dir: Path, changelog: str = "",
                pack: bool = False) -> Any:
        self.calls.append(("publish", (namespace, name, version, Path(spec_dir), changelog, pack)))
        if isinstance(self.publish_answer, Exception):
            raise self.publish_answer
        return self.publish_answer


@pytest.fixture
def fake_registry(monkeypatch: pytest.MonkeyPatch) -> FakeRegistry:
    fake = FakeRegistry()
    monkeypatch.setattr(registry, "registry_client", fake.client)
    return fake


@pytest.fixture(scope="module")
def compiled_with_spec(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The vendored module compiled, with its spec beside it, as `register_custom_module` leaves it."""
    out = tmp_path_factory.mktemp("compiled") / MODULE
    out.mkdir()
    compile_module(MODULE_SPEC, out, resolve_with_ensembl=True, ensembl_cache=None)
    copy_spec_files(MODULE_SPEC, out)
    return out


@pytest.fixture
def local_modules(home: Path, compiled_with_spec: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = home / "registered_modules"
    shutil.copytree(compiled_with_spec, folder / MODULE)
    monkeypatch.setattr(registry, "CUSTOM_MODULES_DIR", folder)
    return folder


def test_the_stores_are_the_configured_ones_with_no_token_yet(client: TestClient) -> None:
    listing = client.get("/api/registry/stores").json()
    assert [s["key"] for s in listing["stores"]] == [s.key for s in get_registry_stores()]
    assert listing["selected"] == default_registry_store().key
    assert [s["key"] for s in listing["stores"] if s["is_default"]] == [listing["selected"]]
    assert not any(s["token_set"] for s in listing["stores"])


def test_a_token_goes_to_its_store_s_slot_and_variable_only_and_never_comes_back(
    client: TestClient, fake_registry: FakeRegistry, env_writes: list[tuple[str, str]]
) -> None:
    stores = get_registry_stores()
    target = next(s for s in stores if s.token_env)
    response = client.put(f"/api/registry/stores/{target.key}/token", json={"token": f"  {SECRET} "})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["verified"] is True and saved["store"]["token_set"] is True
    assert saved["store"]["account"] == "alice-1a2b3c" and saved["store"]["namespaces"] == ["alice"]
    assert fake_registry.calls[0] == ("client", (target.base_url, SECRET))

    assert env_writes == [(target.token_env, SECRET)]                      # this store's variable, nobody else's
    assert registry_identity.load_store_identity(target.key)["token"] == SECRET
    for other in stores:
        if other.key != target.key:
            assert registry_identity.load_store_identity(other.key) == {}
    listing = client.get("/api/registry/stores")
    assert {s["key"]: s["token_set"] for s in listing.json()["stores"]} == {s.key: s.key == target.key for s in stores}
    assert SECRET not in response.text + listing.text


def test_a_token_the_store_refuses_is_not_kept(client: TestClient, fake_registry: FakeRegistry,
                                              env_writes: list) -> None:
    fake_registry.whoami_answer = registry.RegistryError(401, "invalid token")
    store = default_registry_store()
    response = client.put(f"/api/registry/stores/{store.key}/token", json={"token": SECRET})
    assert response.status_code == 400 and "nothing was saved" in response.json()["detail"]
    assert SECRET not in response.text
    assert env_writes == [] and registry_identity.load_store_identity(store.key) == {}


def test_a_token_for_a_store_out_of_reach_is_kept_unverified_naming_the_server(
    client: TestClient, fake_registry: FakeRegistry, env_writes: list
) -> None:
    fake_registry.whoami_answer = httpx.ConnectError("connection refused")
    store = default_registry_store()
    saved = client.put(f"/api/registry/stores/{store.key}/token", json={"token": SECRET}).json()
    assert saved["verified"] is False and saved["store"]["token_set"] is True
    assert store.base_url in saved["message"] and SECRET not in json.dumps(saved)


def test_an_unknown_store_is_not_found(client: TestClient, fake_registry: FakeRegistry, env_writes: list) -> None:
    assert client.put("/api/registry/stores/nowhere/token", json={"token": SECRET}).status_code == 404
    assert client.post("/api/registry/stores/nowhere/publish",
                       json={"module": MODULE, "namespace": "alice"}).status_code == 404
    assert fake_registry.calls == [] and env_writes == []


def test_the_publishable_modules_are_the_registered_ones_with_their_spec_version(
    client: TestClient, local_modules: Path
) -> None:
    (local_modules / "not_a_module").mkdir()
    listed = client.get("/api/registry/local-modules").json()
    assert [m["name"] for m in listed] == [MODULE]
    assert listed[0]["has_spec"] is True and listed[0]["version"] == "1.1.0"


def test_no_store_is_signed_in_by_the_environment_and_each_publishes_with_its_own_token(
    client: TestClient, local_modules: Path, fake_registry: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`$REGISTRY_TOKEN` is the command line's publishing credential: read here, it would sign the page in as whoever
    owns it. And one server's token never reaches another."""
    stores = get_registry_stores()
    assert len(stores) > 1
    for store in stores:
        if store.token_env:
            monkeypatch.setenv(store.token_env, "from-the-environment")
    listing = client.get("/api/registry/stores").json()["stores"]
    assert not any(s["token_set"] or s["account"] for s in listing)
    body = {"module": MODULE, "namespace": "alice"}
    for store in stores:
        assert client.post(f"/api/registry/stores/{store.key}/publish", json=body).status_code == 400
    assert fake_registry.calls == []

    for store in stores:
        registry_identity.save_store_identity(store.key, {"token": f"token-of-{store.key}"})
    for store in stores:
        fake_registry.calls.clear()
        assert client.post(f"/api/registry/stores/{store.key}/publish", json=body).status_code == 200
        assert [args for call, args in fake_registry.calls if call == "client"] == [(store.base_url, f"token-of-{store.key}")]


def test_publishing_sends_the_module_s_spec_with_the_store_s_token(
    client: TestClient, local_modules: Path, fake_registry: FakeRegistry
) -> None:
    store = default_registry_store()
    no_token = client.post(f"/api/registry/stores/{store.key}/publish", json={"module": MODULE, "namespace": "alice"})
    assert no_token.status_code == 400 and "No token" in no_token.json()["detail"]
    assert fake_registry.calls == []

    registry_identity.save_store_identity(store.key, {"token": SECRET})
    response = client.post(f"/api/registry/stores/{store.key}/publish",
                           json={"module": MODULE, "namespace": "alice", "changelog": "first"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["store"], result["namespace"], result["name"], result["version"]) == (
        store.key, "alice", MODULE, "1.1.0")
    assert result["digest"] == "sha256:server" and result["recompiled"] is True     # the local digest differs
    assert ("client", (store.base_url, SECRET)) in fake_registry.calls
    published = [args for call, args in fake_registry.calls if call == "publish"]
    assert published == [("alice", MODULE, "1.1.0", local_modules / MODULE, "first", False)]
    assert SECRET not in response.text


@pytest.mark.parametrize(
    ("answer", "code", "needle"),
    [
        (registry.RegistryError(409, "duplicate_content: same data as x/y@1.0.0"), 409, "Not published"),
        (registry.RegistryError(409, "version_exists"), 409, "bump the version"),
        (registry.RegistryError(403, "insufficient_capability"), 502, "may not own the namespace"),
        (httpx.ConnectError("Name or service not known"), 502, "Could not publish"),
    ],
)
def test_a_refused_publish_says_why_naming_the_server(
    client: TestClient, local_modules: Path, fake_registry: FakeRegistry, answer: Exception, code: int, needle: str
) -> None:
    store = default_registry_store()
    registry_identity.save_store_identity(store.key, {"token": SECRET})
    fake_registry.publish_answer = answer
    response = client.post(f"/api/registry/stores/{store.key}/publish", json={"module": MODULE, "namespace": "alice"})
    assert response.status_code == code
    assert needle in response.json()["detail"] and SECRET not in response.text
    if code == 502:
        assert store.base_url in response.json()["detail"]


def test_a_contract_mismatch_says_which_side_is_behind(
    client: TestClient, local_modules: Path, fake_registry: FakeRegistry
) -> None:
    store = default_registry_store()
    registry_identity.save_store_identity(store.key, {"token": SECRET})
    local = VersionInfo.local()
    server = local.model_copy(update={"api": "v0"})
    fake_registry.publish_answer = VersionMismatchError("mismatch", server=server, client=local)
    response = client.post(f"/api/registry/stores/{store.key}/publish", json={"module": MODULE, "namespace": "alice"})
    assert response.status_code == 409
    assert response.json()["detail"] == describe_contract_mismatch(store.base_url, server, local)
    assert "server is behind" in response.json()["detail"]


def _check(client: TestClient) -> httpx.Response:
    store = default_registry_store()
    registry_identity.save_store_identity(store.key, {"token": SECRET})
    return client.post(f"/api/registry/stores/{store.key}/check", json={"module": MODULE, "namespace": "alice"})


def test_a_check_gives_the_store_s_verdict_and_publishes_nothing(
    client: TestClient, local_modules: Path, fake_registry: FakeRegistry
) -> None:
    passed = _check(client).json()
    assert passed["would_publish"] is True and passed["scope"] == "full" and passed["warnings"] == ["a warning"]
    fake_registry.check_answer.would_publish = False
    fake_registry.validation.published_elsewhere = [SimpleNamespace(namespace="x", name="y", version="1.0.0")]
    refused = _check(client).json()
    assert refused["would_publish"] is False and "x/y@1.0.0" in refused["errors"][0]
    assert {c for c, _ in fake_registry.calls} == {"client", "check"}


def test_a_module_over_the_store_s_cap_is_said_to_be_checked_by_its_files_only(
    client: TestClient, local_modules: Path, fake_registry: FakeRegistry, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_registry.check_answer = registry.RegistryError(422, "too_many_variants")
    answer = _check(client).json()
    assert answer["scope"] == "files" and "can still find a fault" in answer["message"]
    fake_registry.calls.clear()
    monkeypatch.setattr(registry, "CHECK_MAX_VARIANTS", 0)
    fake_registry.validation.would_publish_module_level = False
    assert _check(client).json()["would_publish"] is False
    assert {c for c, _ in fake_registry.calls} == {"client", "validate"}


@pytest.mark.parametrize(("status_code", "code"), [(429, 429), (403, 502)])
def test_a_check_the_store_did_not_run_is_no_verdict_on_the_module(
    client: TestClient, local_modules: Path, fake_registry: FakeRegistry, status_code: int, code: int
) -> None:
    fake_registry.check_answer = registry.RegistryError(status_code, "no")
    response = _check(client)
    assert response.status_code == code and "says nothing about the module" in response.json()["detail"]


@pytest.mark.parametrize("by_hand", [False, True])
def test_signing_out_forgets_the_store_s_token_and_leaves_one_put_by_hand(
    client: TestClient, env_writes: list, monkeypatch: pytest.MonkeyPatch, by_hand: bool
) -> None:
    target, *others = [s for s in get_registry_stores() if s.token_env]
    for store in (target, *others):
        registry_identity.save_store_identity(store.key, {"token": SECRET, "account": "alice"})
    monkeypatch.setenv(target.token_env, "another" if by_hand else SECRET)
    view = client.delete(f"/api/registry/stores/{target.key}/token").json()
    assert view["token_set"] is False and view["account"] == ""
    assert registry_identity.load_store_identity(target.key) == {}
    assert all(registry_identity.load_store_identity(o.key)["token"] == SECRET for o in others)
    assert env_writes == ([] if by_hand else [(target.token_env, "")])


def test_a_module_without_a_spec_cannot_be_published(
    client: TestClient, local_modules: Path, fake_registry: FakeRegistry
) -> None:
    (local_modules / MODULE / "module_spec.yaml").unlink()
    store = default_registry_store()
    registry_identity.save_store_identity(store.key, {"token": SECRET})
    response = client.post(f"/api/registry/stores/{store.key}/publish", json={"module": MODULE, "namespace": "alice"})
    assert response.status_code == 400 and "no spec files" in response.json()["detail"]
    assert client.post(f"/api/registry/stores/{store.key}/publish",
                       json={"module": "missing", "namespace": "alice"}).status_code == 404
    assert [c for c, _ in fake_registry.calls if c == "publish"] == []


# --- An account made here, and what it has published: against the real store server, on this machine alone ---


REAL_STORE = """
import sys
from pathlib import Path
import uvicorn
from just_dna_registry.api.app import create_app
from just_dna_registry.config import Settings
here, port = Path(sys.argv[1]), int(sys.argv[2])
uvicorn.run(create_app(Settings(_env_file=None, mode="prod", db_path=here / "registry.db", storage_backend="local",
    local_storage_dir=here / "artifacts", enrich_enabled=False, auto_backup=False, run_dir=here / "runs",
    held_dir=here / "held", install_id_difficulty=20)), host="127.0.0.1", port=port, log_level="warning")
"""


@pytest.fixture(scope="module")
def real_store_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    here = tmp_path_factory.mktemp("store")
    (here / ".env").write_text("", encoding="utf-8")      # else the server reads the one above its package
    port = free_port()
    kept = {k: v for k, v in os.environ.items() if not k.startswith(("REGISTRY_", "HF_TOKEN"))}
    with (here / "log").open("w") as log:
        process = subprocess.Popen([sys.executable, "-c", REAL_STORE, str(here), str(port)], cwd=here, env=kept,
                                   stdout=log, stderr=log)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(240):
            with httpx.Client(trust_env=False) as probe, contextlib.suppress(httpx.HTTPError):
                if probe.get(f"{url}/api/v1/version").status_code == 200:
                    break
            assert process.poll() is None, (here / "log").read_text(encoding="utf-8")
            time.sleep(0.25)
        yield url
    finally:
        process.terminate()
        process.wait(20)


@pytest.fixture
def real_store(real_store_url: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """Every client the API makes talks to the local server, whatever store was asked for."""
    for name in PROXY_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(registry, "registry_client",
                        lambda url, token, timeout=600.0: registry.RegistryClient(real_store_url, token, timeout=timeout))
    return f"/api/registry/stores/{default_registry_store().key}"


def test_an_account_its_namespace_and_a_published_version_from_first_to_last(
    client: TestClient, local_modules: Path, real_store: str, env_writes: list
) -> None:
    store = default_registry_store()
    assert client.post(f"{real_store}/namespaces", json={"namespace": "alice-lab"}).status_code == 400   # not signed in
    assert client.post(f"{real_store}/account", json={"display_name": "a b"}).status_code == 422
    made = client.post(f"{real_store}/account", json={"display_name": "Alice_L"})
    assert made.status_code == 201, made.text
    account = made.json()["store"]["account"]
    token = registry_identity.load_store_identity(store.key)["token"]
    assert account.startswith("alice-l-") and made.json()["store"]["token_set"] is True
    assert token not in made.text and env_writes == [(store.token_env, token)]
    assert client.post(f"{real_store}/account", json={"display_name": "Bob"}).status_code == 409

    # Signed out and asking again: the store keeps one account per installation and gives it back.
    client.delete(f"{real_store}/token")
    back = client.post(f"{real_store}/account", json={"display_name": "Other"}).json()
    assert back["store"]["account"] == account and "already had an account" in back["message"]

    claimed = client.post(f"{real_store}/namespaces", json={"namespace": " Alice-Lab "})
    assert claimed.status_code == 201 and claimed.json()["store"]["namespaces"] == ["alice-lab"]
    assert client.post(f"{real_store}/namespaces", json={"namespace": "alice-lab"}).status_code == 409
    for refused in ("test-alice", "under_score", "a/b", "a?b"):
        assert client.post(f"{real_store}/namespaces", json={"namespace": refused}).status_code == 400, refused
    assert registry_identity.load_store_identity(store.key)["namespaces"] == ["alice-lab"]

    published = f"{real_store}/published/alice-lab"
    assert client.get(published).json() == []
    sent = client.post(f"{real_store}/publish", json={"module": MODULE, "namespace": "alice-lab", "changelog": "first"})
    assert sent.status_code == 200, sent.text
    assert [m["name"] for m in client.get(published).json()] == [MODULE]
    versions, one = f"{published}/{MODULE}/versions", f"{published}/{MODULE}/versions/1.1.0"
    [version] = client.get(versions).json()
    assert (version["version"], version["withdrawn"], version["notes"]) == ("1.1.0", False, "first")

    assert client.patch(one, json={}).status_code == 422
    assert client.patch(one, json={"notes": "second, ünïcode"}).status_code == 200
    assert client.patch(one, json={"withdrawn": True}).status_code == 200
    [version] = client.get(versions).json()
    assert version["withdrawn"] is True and version["notes"] == "second, ünïcode"
    # The store lists no module with every version withdrawn; it must still be found here, or it could not come back.
    assert [m["name"] for m in client.get(published).json()] == [MODULE]
    assert client.patch(one, json={"withdrawn": False}).status_code == 200
    assert client.get(versions).json()[0]["withdrawn"] is False
    assert client.patch(f"{versions}/9.9.9", json={"withdrawn": True}).status_code == 404
    assert client.get(f"{published}/nothing/versions").status_code == 404

    png = b"\x89PNG\r\n\x1a\n" + b"0" * 40
    assert client.put(f"{one}/logo", files={"file": ("a.gif", png, "image/gif")}).status_code == 200   # by its bytes
    assert client.put(f"{one}/logo", files={"file": ("a.png", b"<svg/>", "image/png")}).status_code == 400
    too_large = png + b"0" * registry_account.MAX_LOGO_BYTES
    assert client.put(f"{one}/logo", files={"file": ("a.png", too_large, "image/png")}).status_code == 413


def test_another_account_s_module_is_refused_with_the_store_s_reason(
    client: TestClient, local_modules: Path, real_store: str, real_store_url: str, env_writes: list
) -> None:
    client.post(f"{real_store}/account", json={"display_name": "Carol"})
    client.post(f"{real_store}/namespaces", json={"namespace": "carol-lab"})
    client.post(f"{real_store}/publish", json={"module": MODULE, "namespace": "carol-lab"})
    with registry.RegistryClient(real_store_url, None) as c:
        stranger = c.register(registry_identity.generate_install_id(20), "stranger-1")["token"]
    slot = registry_identity.load_store_identity(default_registry_store().key)
    registry_identity.save_store_identity(default_registry_store().key, slot | {"token": stranger})
    one = f"{real_store}/published/carol-lab/{MODULE}/versions/1.1.0"
    refused = client.patch(one, json={"withdrawn": True})
    assert refused.status_code == 502 and "does not allow your account" in refused.json()["detail"]
    registry_identity.save_store_identity(default_registry_store().key, slot | {"token": "not-a-key"})
    stale = client.patch(one, json={"withdrawn": True})
    assert stale.status_code == 502 and "no longer accepts the saved token" in stale.json()["detail"]


# --- Your own module --------------------------------------------------------------------------------------


def spec_zip(folder: Path, wrap: str | None = MODULE, extra: dict[str, bytes] | None = None) -> bytes:
    """A zip of a folder's files (in a folder named *wrap*, or at the top), plus any extra entries."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                relative = path.relative_to(folder).as_posix()
                bundle.write(path, f"{wrap}/{relative}" if wrap else relative)
        for name, data in (extra or {}).items():
            bundle.writestr(name, data)
    return buffer.getvalue()


def upload(client: TestClient, data: bytes, filename: str = "module.zip", **params: Any) -> httpx.Response:
    return client.post("/api/modules/uploads", params=params, files={"file": (filename, data, "application/zip")})


@pytest.mark.usefixtures("no_spawn")
@pytest.mark.parametrize("wrap", [MODULE, None])
def test_a_valid_spec_comes_back_with_its_findings_and_a_build_job(client: TestClient, home: Path,
                                                                   wrap: str | None) -> None:
    response = upload(client, spec_zip(MODULE_SPEC, wrap=wrap, extra={"__MACOSX/._x": b"junk"}))
    assert response.status_code == 202, response.text
    answer = response.json()
    assert answer["kind"] == "spec" and answer["module_name"] == MODULE
    assert answer["validation"]["valid"] is True and answer["validation"]["errors"] == []
    assert answer["validation"]["stats"]["module_name"] == MODULE
    assert answer["job"]["kind"] == "module_build" and answer["job"]["modules"] == [MODULE]
    assert response.headers["Location"] == f"/api/jobs/{answer['job']['job_id']}"

    record = jobs.read_job(answer["job"]["job_id"])
    assert record.module_build is not None and record.module_build.module_name == MODULE
    spec_dir = Path(record.module_build.spec_dir)
    assert spec_dir.parent == jobs.job_dir(record.job_id)
    uploaded = {p.relative_to(MODULE_SPEC).as_posix() for p in MODULE_SPEC.rglob("*") if p.is_file()}
    assert {p.relative_to(spec_dir).as_posix() for p in spec_dir.rglob("*") if p.is_file()} == uploaded
    assert list(own_modules.uploads_dir().iterdir()) == []                 # the staging folder is gone


@pytest.mark.usefixtures("no_spawn")
def test_a_spec_whose_name_is_taken_is_asked_about_before_it_is_built(client: TestClient, home: Path,
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(catalog, "CUSTOM_MODULES_DIR", home / "registered")
    monkeypatch.setattr(catalog, "module_infos", lambda: {MODULE: object()})
    monkeypatch.setattr(catalog, "local_module_dir", lambda _info: home / "registered" / MODULE)
    refused = upload(client, spec_zip(MODULE_SPEC), replace="false")
    assert refused.status_code == 409 and MODULE in refused.json()["detail"]
    assert job_dirs(home) == []
    assert upload(client, spec_zip(MODULE_SPEC), replace="true").status_code == 202

    monkeypatch.setattr(catalog, "local_module_dir", lambda _info: home / "elsewhere" / MODULE)
    shadowed = upload(client, spec_zip(MODULE_SPEC), replace="true")
    assert shadowed.status_code == 400 and "another source" in shadowed.json()["detail"]
    assert len(job_dirs(home)) == 1


def test_a_module_built_from_an_upload_may_be_removed_again(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    removed: list[str] = []
    monkeypatch.setattr(catalog, "unregister_custom_module", lambda name: removed.append(name) or True)
    with pytest.raises(InstallError):
        catalog.uninstall_module(MODULE)
    catalog.record_own_build(MODULE, home / "spec")
    assert catalog.uninstall_module(MODULE) is True and removed == [MODULE]
    with pytest.raises(InstallError):
        catalog.uninstall_module(MODULE)


@pytest.mark.usefixtures("no_spawn")
def test_an_invalid_spec_comes_back_with_its_errors_and_nothing_is_kept(client: TestClient, home: Path,
                                                                       tmp_path: Path) -> None:
    broken = tmp_path / "broken"
    shutil.copytree(MODULE_SPEC, broken)
    (broken / "diplotypes.csv").write_text("nonsense,cols\n1,2\n", encoding="utf-8")
    response = upload(client, spec_zip(broken))
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["validation"]["valid"] is False
    assert any("diplotypes.csv" in e for e in detail["validation"]["errors"])
    assert job_dirs(home) == [] and list(own_modules.uploads_dir().iterdir()) == []


def raw_zip(entries: list[tuple[zipfile.ZipInfo | str, bytes]]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for info, data in entries:
            bundle.writestr(info, data)
    return buffer.getvalue()


def _link(name: str) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    return info


@pytest.mark.usefixtures("no_spawn")
@pytest.mark.parametrize(
    ("data", "needle"),
    [
        (raw_zip([("../evil.txt", b"x"), ("module_spec.yaml", b"")]), "leads out"),
        (raw_zip([("a/../../evil.txt", b"x")]), "leads out"),
        (raw_zip([("/etc/evil.txt", b"x")]), "absolute or unsafe"),
        (raw_zip([("C:/evil.txt", b"x")]), "absolute or unsafe"),
        (raw_zip([(_link("module_spec.yaml"), b"/etc/passwd")]), "link or a device"),
        (b"this is not a zip", "not a zip"),
        (raw_zip([("readme.txt", b"hello")]), "Neither a module spec"),
        (raw_zip([("module_spec.yaml", b"schema_version: '1.0'\n")]), "no lead table"),
    ],
)
def test_an_unsafe_or_unusable_archive_is_refused_before_anything_is_kept(
    client: TestClient, home: Path, data: bytes, needle: str
) -> None:
    response = upload(client, data)
    assert response.status_code == 400
    assert needle in response.json()["detail"]
    assert job_dirs(home) == [] and list(own_modules.uploads_dir().iterdir()) == []
    assert not (home / "evil.txt").exists() and not (home / "interim" / "lite_mcp" / "evil.txt").exists()


@pytest.mark.usefixtures("no_spawn")
def test_an_archive_over_the_limits_is_refused(client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = spec_zip(MODULE_SPEC)
    monkeypatch.setattr(own_modules, "MAX_UPLOAD_BYTES", len(data) - 1)
    assert upload(client, data).status_code == 413
    monkeypatch.setattr(own_modules, "MAX_UPLOAD_BYTES", len(data))
    monkeypatch.setattr(own_modules, "MAX_ENTRIES", 2)
    response = upload(client, data)
    assert response.status_code == 400 and "entries" in response.json()["detail"]
    monkeypatch.setattr(own_modules, "MAX_ENTRIES", 10_000)
    monkeypatch.setattr(own_modules, "MAX_UNPACKED_BYTES", 100)
    response = upload(client, data)
    assert response.status_code == 400 and "unpacks to more than" in response.json()["detail"]
    assert job_dirs(home) == []


def test_a_compiled_module_is_installed_by_the_mcp_s_install(client: TestClient, home: Path,
                                                            compiled_with_spec: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    """The install itself is `catalog.install_module`'s (tested with the MCP); here, what it is handed."""
    seen: list[tuple[str, set[str], bool]] = []

    def install(folder: Path, name: str | None = None, replace: bool = True) -> InstallResult:
        seen.append((name or "", {p.name for p in folder.iterdir()}, replace))
        return InstallResult(name=name or "", installed_dir=str(home / "registered_modules" / (name or "")),
                             replaced_previous=False, lead_table="diplotypes", discovered=True)

    monkeypatch.setattr(catalog, "install_module", install)
    compiled_only = home / "compiled_only"
    shutil.copytree(compiled_with_spec, compiled_only)
    (compiled_only / "module_spec.yaml").unlink()                       # a compiled module, not a spec

    wrapped = upload(client, spec_zip(compiled_only, wrap="my_hfe"))
    assert wrapped.status_code == 201, wrapped.text
    assert wrapped.json()["kind"] == "compiled" and wrapped.json()["install"]["name"] == "my_hfe"
    at_top = upload(client, spec_zip(compiled_only, wrap=None), filename="iron.zip", replace="false")
    assert at_top.status_code == 201 and at_top.json()["module_name"] == "iron"
    named = upload(client, spec_zip(compiled_only), name="chosen")
    assert named.json()["module_name"] == "chosen"
    expected = {p.name for p in compiled_only.iterdir()}
    assert seen == [("my_hfe", expected, True), ("iron", expected, False), ("chosen", expected, True)]
    assert upload(client, spec_zip(compiled_only), name="../up").status_code == 400
    assert list(own_modules.uploads_dir().iterdir()) == []
