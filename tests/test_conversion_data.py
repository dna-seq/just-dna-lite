"""The conversion data from the page (GitHub issue 75): a chip file or a GRCh37 genome ended in "run this command", which
somebody with the Windows or Mac app cannot do. Here such a file waits, the page is told so with the size, one click
fetches the data, and the file is read by itself.

Real pieces throughout: a synthetic 23andMe file, the two small assemblies and the chain between them (`chip_files`),
served over HTTP from this machine, and the worker functions in process or as the spawned process itself."""

from __future__ import annotations

import functools
import gzip
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import polars as pl
import pytest
from fastapi.testclient import TestClient

from just_dna_lite.api.app import create_app
from just_dna_pipelines.annotation import liftover
from just_dna_pipelines.annotation.normalization import PREPARE_LIFTOVER_COMMAND, waits_for_conversion_data
from just_dna_pipelines.kinship import NORMALIZED_PARQUET_NAME
from just_dna_pipelines.lite_mcp import conversion_data, conversion_data_worker, jobs, normalize_worker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "just-dna-pipelines" / "tests"))
import chip_files  # noqa: E402


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty installation with an empty cache; jobs are recorded, never spawned."""
    for name, folder in (("JUST_DNA_PIPELINES_INTERIM_DIR", "interim"), ("JUST_DNA_PIPELINES_OUTPUT_DIR", "output"),
                         ("JUST_DNA_PIPELINES_INPUT_DIR", "input"), ("DAGSTER_HOME", "dagster"),
                         ("JUST_DNA_PIPELINES_CACHE_DIR", "cache")):
        (tmp_path / folder).mkdir()
        monkeypatch.setenv(name, str(tmp_path / folder))
    monkeypatch.setenv("JUST_VCF_REFERENCE_DIR", str(tmp_path / "cache" / "reference-store"))
    monkeypatch.delenv("JUST_DNA_REFERENCE_FASTA", raising=False)
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "false")
    monkeypatch.setattr(jobs, "create_normalize_job", jobs.new_normalize_job)
    monkeypatch.setattr(jobs, "_spawn_worker", lambda record, module: record)
    return tmp_path


@pytest.fixture
def client(home: Path) -> Iterator[TestClient]:
    with TestClient(create_app(poll_seconds=0.05, ui_dist=home / "no-ui-build")) as test_client:
        yield test_client


@pytest.fixture
def ensembl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """The chain and both assemblies served from this machine, in place of Ensembl; the folder they are served from."""
    for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "served"
    root.mkdir()
    (root / "c.chain.gz").write_bytes(gzip.compress(chip_files.chain_text().encode()))
    for name, seqs in (("source.fa.gz", chip_files.SOURCE), ("target.fa.gz", chip_files.TARGET)):
        (root / name).write_bytes(gzip.compress("".join(f">{n}\n{s}\n" for n, s in seqs.items()).encode()))
    server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(SimpleHTTPRequestHandler, directory=str(root)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setattr(liftover, "LIFT_CHAIN", liftover.ChainSource(
        file_name="c.chain.gz", url=f"{base}/c.chain.gz", sha256=hashlib.sha256((root / "c.chain.gz").read_bytes()).hexdigest()))
    monkeypatch.setattr(liftover, "FASTA_URLS", {"GRCh37": f"{base}/source.fa.gz", "GRCh38": f"{base}/target.fa.gz"})
    yield root
    server.shutdown()
    server.server_close()


def _upload_chip(client: TestClient, tmp_path: Path, name: str = "me.txt") -> None:
    sent = client.post("/api/users/alice/samples", files={"file": (name, chip_files.write_chip(tmp_path / name, "23andme").read_bytes())})
    assert sent.status_code == 201, sent.text


def _readings() -> list[jobs.JobRecord]:
    return [r for r in reversed(jobs.list_jobs()) if r.kind == "normalize"]


def _read(record: jobs.JobRecord) -> jobs.JobRecord:
    return normalize_worker.run_normalize(jobs.job_dir(record.job_id))


def test_a_chip_file_waits_the_page_offers_the_data_once_and_the_file_is_then_read_by_itself(
        client: TestClient, home: Path, ensembl: Path, tmp_path: Path) -> None:
    before = client.get("/api/conversion-data").json()
    assert (before["ready"], before["waiting"]) == (False, [])      # missing, and nobody needs it: nothing is asked
    _upload_chip(client, tmp_path)
    failed = _read(_readings()[0])
    assert failed.status == "failed" and waits_for_conversion_data(failed.samples[0].error)
    told = client.get("/api/conversion-data").json()
    assert told["waiting"] == ["alice/me"] and told["job_id"] is None and told["problem"] is None
    assert told["download_bytes"] == sum(liftover.FASTA_DOWNLOAD_BYTES.values())
    assert [j.kind for j in jobs.list_jobs()] == ["normalize"]      # nothing starts by itself

    started = client.post("/api/conversion-data")
    assert started.status_code == 202 and started.headers["Location"] == f"/api/jobs/{started.json()['job_id']}"
    assert client.get("/api/conversion-data").json()["job_id"] == started.json()["job_id"]
    assert client.post("/api/conversion-data").status_code == 409   # asked once, in every window
    done = conversion_data_worker.run_conversion_data(jobs.job_dir(started.json()["job_id"]))
    assert (done.status, done.error, done.step) == ("succeeded", None, None)
    assert done.samples[0].progress.unit == "MB" and done.samples[0].progress.done == done.samples[0].progress.total > 0
    assert client.get("/api/conversion-data").json()["ready"] is True
    # Only the chain and the store stay: no FASTA of gigabytes, no half file.
    assert sorted(p.name for p in (home / "cache" / "liftover").iterdir()) == ["c.chain.gz"]
    assert not (home / "cache" / "reference").exists()

    again = _readings()
    assert [[s.requested for s in r.samples] for r in again] == [["alice/me"], ["alice/me"]]
    read = _read(again[1])
    assert read.status == "succeeded", read.samples[0].error
    assert pl.read_parquet(home / "output" / "alice" / "me" / NORMALIZED_PARQUET_NAME).height > 0
    assert client.post("/api/conversion-data").status_code == 409   # here already


def test_a_broken_connection_is_told_keeps_what_is_whole_and_only_the_rest_is_fetched_again(
        client: TestClient, home: Path, ensembl: Path, tmp_path: Path) -> None:
    _upload_chip(client, tmp_path)
    _read(_readings()[0])
    whole = (ensembl / "target.fa.gz").read_bytes()
    (ensembl / "target.fa.gz").unlink()
    broken = conversion_data_worker.run_conversion_data(jobs.job_dir(client.post("/api/conversion-data").json()["job_id"]))
    assert broken.status == "failed" and "try again" in broken.error
    told = client.get("/api/conversion-data").json()
    assert told["problem"] == broken.error and told["waiting"] == ["alice/me"]
    assert told["download_bytes"] == liftover.FASTA_DOWNLOAD_BYTES["GRCh38"]     # GRCh37 is stored
    assert len(_readings()) == 1                                                 # nothing is read for nothing
    (ensembl / "target.fa.gz").write_bytes(whole)
    (ensembl / "source.fa.gz").unlink()                                          # asked for again, it would fail
    second = client.post(f"/api/jobs/{broken.job_id}/again", json={})
    assert second.status_code in (200, 202), second.text
    assert conversion_data_worker.run_conversion_data(jobs.job_dir(second.json()["job_id"])).status == "succeeded"
    assert len(_readings()) == 2


def test_a_full_disk_is_said_before_anything_is_fetched(client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    usage = type("Usage", (), {"free": 1_500_000_000})
    monkeypatch.setattr(conversion_data.shutil, "disk_usage", lambda path: usage)
    refused = client.post("/api/conversion-data")
    assert refused.status_code == 400 and "3.1 GB of free space" in refused.json()["detail"] and "1.5 GB" in refused.json()["detail"]
    assert jobs.list_jobs() == []


def test_a_public_demo_asks_for_nothing_and_fetches_nothing(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JUST_DNA_IMMUTABLE_MODE", "true")
    assert client.get("/api/conversion-data").json()["ready"] is True
    assert client.post("/api/conversion-data").status_code == 403


def test_only_the_human_data_s_absence_counts_as_waiting() -> None:
    assert waits_for_conversion_data(f"the file is on GRCh37 ...; run `{PREPARE_LIFTOVER_COMMAND}` first")     # 0.3.30's words
    assert not waits_for_conversion_data(f"run `{PREPARE_LIFTOVER_COMMAND} --species dog` first")
    assert not waits_for_conversion_data(None) and not waits_for_conversion_data("the file is empty")


def test_a_removed_file_and_one_read_since_no_longer_wait(client: TestClient, home: Path, tmp_path: Path) -> None:
    for name in ("gone.txt", "read.txt", "waits.txt"):
        _upload_chip(client, tmp_path, name)
    for record in _readings():
        _read(record)
    assert sorted(client.get("/api/conversion-data").json()["waiting"]) == ["alice/gone", "alice/read", "alice/waits"]
    (home / "input" / "alice" / "gone.txt").unlink()
    later = jobs.new_normalize_job("alice", ["alice/read"])
    later.status = later.samples[0].status = "succeeded"
    jobs.save_job(later)
    assert client.get("/api/conversion-data").json()["waiting"] == ["alice/waits"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows ends a process without letting it tidy up; the next start does")
def test_a_stopped_download_leaves_no_half_file(home: Path, tmp_path: Path) -> None:
    """The worker as its own process, stopped while the server holds the download open."""
    held = threading.Event()

    class Slow(SimpleHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Length", str(10**9))
            self.end_headers()
            self.wfile.write(b"x" * (1 << 20))
            self.wfile.flush()
            held.wait(60)

        def log_message(self, *_: object) -> None:
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    folder = home / "cache" / "liftover"
    folder.mkdir()
    (folder / "old.fa.gz.999999999.downloading").write_bytes(b"left by a killed one")
    script = tmp_path / "stopped.py"
    script.write_text(
        "import signal, sys\nfrom pathlib import Path\nfrom just_dna_pipelines.annotation import liftover\n"
        "signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))\n"
        f"liftover.FASTA_URLS = dict.fromkeys(liftover.FASTA_URLS, 'http://127.0.0.1:{server.server_address[1]}/a.fa.gz')\n"
        "liftover.chain_problem = lambda inputs: None\n"
        "liftover.Path.is_file = lambda self, real=Path.is_file: True if self.name.endswith('.chain.gz') else real(self)\n"
        "liftover.fetch_for_app(liftover.default_liftover_inputs(), lambda step: print(step.doing, flush=True))\n", encoding="utf-8")
    worker = subprocess.Popen([sys.executable, str(script)], env={**os.environ}, stdout=subprocess.PIPE, text=True)
    try:
        assert worker.stdout.readline().startswith("Downloading")
        deadline = time.monotonic() + 30
        while not list(folder.glob("a.fa.gz.*.downloading")):
            assert time.monotonic() < deadline and worker.poll() is None
            time.sleep(0.05)
        assert not (folder / "old.fa.gz.999999999.downloading").exists()
        worker.terminate()
        worker.wait(timeout=30)
        assert list(folder.iterdir()) == []
    finally:
        held.set()
        worker.kill()
        server.shutdown()
        server.server_close()


def test_the_job_is_named_and_followed_like_any_other(client: TestClient, home: Path) -> None:
    job_id = client.post("/api/conversion-data").json()["job_id"]
    assert [(j["kind"], j["status"]) for j in client.get("/api/jobs").json()] == [("conversion_data", "queued")]
    assert client.post(f"/api/jobs/{job_id}/cancel").json()["status"] == "canceled"
    assert json.loads((jobs.job_dir(job_id) / "job.json").read_text(encoding="utf-8"))["samples"][0]["status"] == "canceled"
    assert client.get("/api/conversion-data").json()["problem"] is None      # stopping is no failure
