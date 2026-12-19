"""The page bench (`scripts/ui_bench/`) against a tiny local page, no app: it measures a page that loads, and refuses
to report one that never loads or a server that never answers (desk #882: the hand-made bench twice reported a
result from a page that never loaded). The browser tests skip where no Chromium is installed."""

import asyncio
import sys
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from typer.testing import CliRunner

BENCH_DIR = Path(__file__).resolve().parents[1] / "scripts" / "ui_bench"
sys.path.insert(0, str(BENCH_DIR))

import bench  # noqa: E402
from cdp import find_chromium, free_port  # noqa: E402

needs_chromium = pytest.mark.skipif(find_chromium() is None, reason="no Chromium on this machine")

STALL_SEC = 0.8

LOADS = b"""<!doctype html><html><body><p id=s>Loading</p>
<script>
setTimeout(() => {
  document.getElementById('s').innerText = 'READY';
  const b = document.createElement('button'); b.innerText = 'Go';
  b.onclick = () => { fetch('/stall'); setTimeout(() => { document.body.append('DONE'); }, 200); };
  document.body.append(b);
}, 300);
</script></body></html>"""

NEVER = b"<!doctype html><html><body><p>Loading</p></body></html>"


class _Handler(BaseHTTPRequestHandler):
    stall_until = 0.0

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/ping":
            if time.monotonic() < _Handler.stall_until:
                time.sleep(STALL_SEC)
            body = b"pong"
        elif self.path == "/stall":
            _Handler.stall_until = time.monotonic() + 2.0
            body = b""
        elif self.path == "/never":
            body = NEVER
        else:
            body = LOADS
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        return


@pytest.fixture()
def site() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _drive(url: str, ready: str, steps: list[str], workdir: Path, ready_timeout: float = 15.0) -> bench.BenchResult:
    parsed = [bench.Step.parse(s) for s in steps]
    return asyncio.run(bench.drive(url, ready, parsed, workdir, workdir / "shot.png",
                                   ready_timeout=ready_timeout, settle=1.5, boot_timeout=10.0))


@needs_chromium
def test_a_page_that_loads_is_measured_step_by_step(site: str, tmp_path: Path) -> None:
    result = _drive(site + "/", "READY", ["click:Go", "until:DONE:10", "wait:0.2"], tmp_path)
    assert result.verdict is bench.Verdict.passed, result.reason
    assert [r.step for r in result.steps] == ["click:Go", "until:DONE", "wait:0.2"]
    assert all(r.ok and r.unanswered_pings == 0 for r in result.steps)
    assert result.ready_after is not None
    assert result.steps[1].shown_after is not None and result.steps[1].shown_after <= 10
    # the click starts the server's stall: its window holds the slow pings, so the stall is counted against it
    assert result.steps[0].worst_ping is not None and result.steps[0].worst_ping >= STALL_SEC
    assert "DONE" in result.page_text
    assert (tmp_path / "shot.png").stat().st_size > 0


@needs_chromium
def test_a_page_that_never_loads_is_not_assessed_and_reports_no_timing(site: str, tmp_path: Path) -> None:
    result = _drive(site + "/never", "READY", ["click:Go", "until:DONE:2"], tmp_path, ready_timeout=2.0)
    assert result.verdict is bench.Verdict.not_assessed
    assert result.steps == []
    assert result.ready_after is None
    assert "never showed 'READY'" in result.reason
    assert "Loading" in result.page_text


@needs_chromium
def test_a_step_whose_text_is_not_on_the_page_fails(site: str, tmp_path: Path) -> None:
    result = _drive(site + "/", "READY", ["click:Nowhere", "until:Never shown:1"], tmp_path)
    assert result.verdict is bench.Verdict.failed
    assert [r.ok for r in result.steps] == [False, False]
    assert result.steps[0].note == "no visible element shows that text"
    assert result.steps[1].shown_after is None


def test_a_server_that_never_answers_is_not_assessed(tmp_path: Path) -> None:
    url = f"http://127.0.0.1:{free_port()}/"
    result = asyncio.run(bench.drive(url, "READY", [], tmp_path, boot_timeout=2.0))
    assert result.verdict is bench.Verdict.not_assessed
    assert "/ping" in result.reason and result.steps == []


def test_the_cli_exits_4_when_nothing_could_be_measured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JUST_DNA_PIPELINES_CACHE_DIR", str(tmp_path))
    out = CliRunner().invoke(bench.app, ["drive", f"http://127.0.0.1:{free_port()}/", "--ready", "READY",
                                         "--boot-timeout", "1"])
    assert out.exit_code == 4, out.output
    assert out.output.startswith("not_assessed:")
    assert (tmp_path / "ui-bench" / "drive").is_dir()


@pytest.mark.parametrize(("text", "kind", "arg", "limit"), [
    ("click:Start Analysis", "click", "Start Analysis", 0.0),
    ("until:Restored 134", "until", "Restored 134", 60.0),
    ("until:Restored 134:90", "until", "Restored 134", 90.0),
    ("until:a: b", "until", "a: b", 60.0),
    ("until:12:30:5", "until", "12:30", 5.0),
    ("wait:2.5", "wait", "2.5", 2.5),
    ("until:Ünïcode ✓", "until", "Ünïcode ✓", 60.0),
])
def test_steps_parse(text: str, kind: str, arg: str, limit: float) -> None:
    step = bench.Step.parse(text)
    assert (step.kind.value, step.arg, step.limit) == (kind, arg, limit)


@pytest.mark.parametrize("text", ["click", "click:", "hover:x", "", "wait:soon"])
def test_malformed_steps_are_refused(text: str) -> None:
    with pytest.raises((bench.typer.BadParameter, ValueError)):
        bench.Step.parse(text)


def test_serve_refuses_a_main_checkout(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    with pytest.raises(bench.typer.BadParameter, match="main checkout"):
        bench.serve_tree(tmp_path, free_port(), tmp_path / "work", tmp_path / "serve.log")


def test_serve_refuses_a_tree_without_its_venv(tmp_path: Path) -> None:
    (tmp_path / ".git").write_text("gitdir: elsewhere\n")
    with pytest.raises(bench.typer.BadParameter, match="uv sync"):
        bench.serve_tree(tmp_path, free_port(), tmp_path / "work", tmp_path / "serve.log")
