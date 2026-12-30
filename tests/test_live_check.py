"""`scripts/ui_bench/live_check.py`, the check before a commit is named for the public demo: against a small site that
serves what its folder holds, then with one thing wrong at a time, each of which it must name."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import psutil
import pytest

BENCH_DIR = Path(__file__).resolve().parents[1] / "scripts" / "ui_bench"
sys.path.insert(0, str(BENCH_DIR))

import live_check  # noqa: E402
from bench import Verdict  # noqa: E402

PAGE = "<html><body>report</body></html>"
SAVED = [{"pgs_id": "PGS000001", "percentile": "43.2"}, {"pgs_id": "PGS000002", "percentile": ""},
         {"pgs_id": "PGS000003", "percentile": "99", "sample": "somebody compared then"}]


class Site:
    """What the fake server answers; a test changes one part of it."""

    def __init__(self, data: Path) -> None:
        self.data = data
        self.normalized = True
        self.samples = ["public/ann", "public/li.hard-filtered"]
        self.hidden_reports: set[str] = set()
        self.broken: set[str] = set()
        self.scores = {"PGS000001": 43.2, "PGS000002": None}
        self.open_routes: set[str] = set()

    def answer(self, method: str, path: str) -> tuple[int, object]:
        parts = unquote(path).strip("/").split("/")
        if path == "/openapi.json":
            return 200, {"paths": {"/api/samples": {"get": {}}, "/api/users/{user}/cohorts/{cohort_id}": {"get": {}, "delete": {}},
                                   "/api/annotations": {"post": {}}}}
        if method != "GET":
            return (200 if parts[1] in self.open_routes else 403), {}
        if path == "/api/samples":
            return 200, {"samples": [{"sample_id": s, "sample": s.split("/")[1], "normalized": self.normalized} for s in self.samples]}
        if parts[-1] == "reports" or parts[-1] == "comparisons":
            folder = self.data / "output" / "public" / ("comparisons" if parts[-1] == "comparisons" else f"{parts[3]}/reports")
            return 200, [{"name": p.name, "url": f"/file/{p.relative_to(self.data)}", "samples": ["public/ann", "public/li.hard-filtered"]}
                         for p in folder.glob("*.html")
                         if p.name not in self.hidden_reports]
        if parts[-1] == "prs":
            sample = f"public/{parts[3]}"
            return 200, {"scores": [{"pgs_id": k, "results": {sample: {"percentile": v, "source": "prs_tab"}}}
                                    for k, v in self.scores.items()]}
        name = parts[-1]
        return (500, "") if name in self.broken else (200, (self.data / "/".join(parts[1:])).read_text())


@pytest.fixture
def site(tmp_path: Path) -> Iterator[tuple[Site, str]]:
    for name in ("ann", "li.hard-filtered"):
        folder = tmp_path / "output" / "public" / name
        (folder / "reports").mkdir(parents=True)
        (folder / "reports" / f"{name}_1.html").write_text(PAGE)
        (folder / live_check.PRS_CHECKPOINT_FILENAME).write_text(json.dumps(SAVED))
    (tmp_path / "output" / "public" / "comparisons").mkdir()
    (tmp_path / "output" / "public" / "comparisons" / "comparison_Ann Lee_Li_1.html").write_text(PAGE)
    inputs = tmp_path / "input" / "users" / "public"
    inputs.mkdir(parents=True)
    (inputs / "ann.vcf").write_text("")
    (inputs / "li.hard-filtered.vcf.gz").write_text("")
    state = Site(tmp_path)

    class Handler(BaseHTTPRequestHandler):
        def _reply(self) -> None:
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            status, body = state.answer(self.command, self.path)
            data = (body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_DELETE = _reply

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield state, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def verdicts(state: Site, base: str) -> dict[str, tuple[Verdict, str]]:
    return {c.name: (c.verdict, c.detail) for c in live_check.server_checks(base, state.data)}


def test_a_site_that_shows_everything_passes(site) -> None:
    found = verdicts(*site)
    assert {name: v for name, (v, _) in found.items()} == dict.fromkeys(
        ("genomes", "reports", "saved scores", "comparisons", "a visitor changes nothing"), Verdict.passed)
    # The row of somebody compared with then is never this genome's own.
    assert found["saved scores"][1].startswith("all 4 shown")


@pytest.mark.parametrize(("wrong", "check", "names"), [
    (lambda s: s.samples.pop(), "genomes", "public/li.hard-filtered is not listed"),
    (lambda s: setattr(s, "normalized", False), "genomes", "public/ann reads as not prepared"),
    (lambda s: s.samples.append("private/me"), "genomes", "private/me"),
    (lambda s: s.hidden_reports.add("ann_1.html"), "reports", "ann_1.html is not listed"),
    (lambda s: s.broken.add("ann_1.html"), "reports", "ann_1.html answered 500"),
    (lambda s: s.scores.pop("PGS000001"), "saved scores", "1 of 2 saved scores are not shown"),
    (lambda s: s.scores.update(PGS000001=44.0), "saved scores", "saved at percentile 43.2 and is served at 44.0"),
    (lambda s: s.scores.update(PGS000002=0.0), "saved scores", "saved at percentile None"),
    (lambda s: s.hidden_reports.add("comparison_Ann Lee_Li_1.html"), "comparisons", "comparison_Ann Lee_Li_1.html is not listed"),
    (lambda s: s.open_routes.add("annotations"), "a visitor changes nothing", "POST /api/annotations answered 200"),
])
def test_each_thing_that_can_go_wrong_is_named(site, wrong, check, names) -> None:
    state, base = site
    wrong(state)
    found = verdicts(state, base)
    assert found[check][0] is Verdict.failed and names in found[check][1]


def test_a_folder_without_saved_scores_is_not_a_pass(site) -> None:
    state, base = site
    for path in state.data.rglob(live_check.PRS_CHECKPOINT_FILENAME):
        path.unlink()
    assert verdicts(state, base)["saved scores"][0] is Verdict.not_assessed


def test_only_the_public_folder_is_copied_and_the_site_stays_as_it_was(site, tmp_path_factory) -> None:
    state, _ = site
    private = state.data / "output" / "somebody" / "genome"
    private.mkdir(parents=True)
    before = sorted(str(p) for p in state.data.rglob("*"))
    data, _dagster = live_check.copy_site(state.data, tmp_path_factory.mktemp("work"))
    assert [p.name for p in (data / "output").iterdir()] == ["public"]
    copied = data / "output" / "public" / "ann" / live_check.PRS_CHECKPOINT_FILENAME
    copied.write_text("[]")
    assert sorted(str(p) for p in state.data.rglob("*")) == before
    assert json.loads((state.data / "output" / "public" / "ann" / live_check.PRS_CHECKPOINT_FILENAME).read_text()) == SAVED


def test_a_site_that_never_wrote_a_comparison_loses_none(site) -> None:
    state, base = site
    (state.data / "output" / "public" / "comparisons" / "comparison_Ann Lee_Li_1.html").unlink()
    assert verdicts(state, base)["comparisons"] == (Verdict.passed, "the site holds none yet")


def test_the_demo_s_own_comparison_is_waited_for_and_a_failed_job_says_why(site) -> None:
    state, base = site
    wanted = {"public/ann", "public/li.hard-filtered"}
    found = live_check.check_prepares_itself(base, state.data / "interim", wanted, 5)
    assert found.verdict is Verdict.passed and found.detail.startswith("comparison_Ann Lee_Li_1.html answered 200")
    state.hidden_reports.add("comparison_Ann Lee_Li_1.html")
    job = state.data / "interim" / "lite_mcp" / "jobs" / "j1" / "job.json"
    job.parent.mkdir(parents=True)
    job.write_text(json.dumps({"kind": "comparison", "status": "failed", "error": "no room on the disk",
                               "samples": [{"sample_id": s} for s in sorted(wanted)]}))
    found = live_check.check_prepares_itself(base, state.data / "interim", wanted, 5)
    assert (found.verdict, found.detail) == (Verdict.failed, "its job is failed: no room on the disk")


def test_the_cores_are_read_from_the_children_too() -> None:
    """The launcher gives each child a process group of its own, so the group alone saw one process."""
    two = sorted(os.sched_getaffinity(0))[:2]
    code = "import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], " \
           "start_new_session=True); print('up', flush=True); time.sleep(30)"
    launcher = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
    try:
        assert launcher.stdout is not None and launcher.stdout.readline() == b"up\n"
        for process in (psutil.Process(launcher.pid), *psutil.Process(launcher.pid).children(recursive=True)):
            process.cpu_affinity(two[:1])
        held = live_check.check_cores(launcher.pid, 1)
        assert held.verdict is Verdict.passed and held.detail.startswith("2 processes")
        psutil.Process(launcher.pid).children()[0].cpu_affinity(two)
        assert live_check.check_cores(launcher.pid, 1).verdict is Verdict.not_assessed
    finally:
        for process in (*psutil.Process(launcher.pid).children(recursive=True), psutil.Process(launcher.pid)):
            process.kill()
        launcher.wait()


@pytest.mark.parametrize(("parts", "worst"), [([Verdict.passed, Verdict.not_assessed], Verdict.not_assessed),
                                              ([Verdict.not_assessed, Verdict.failed], Verdict.failed),
                                              ([Verdict.passed], Verdict.passed)])
def test_the_worst_part_decides(parts, worst) -> None:
    assert live_check.combine(parts) is worst
