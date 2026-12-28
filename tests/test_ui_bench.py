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
import cdp  # noqa: E402
from cdp import find_chromium, free_port  # noqa: E402

needs_chromium = pytest.mark.skipif(find_chromium() is None, reason="no Chromium on this machine")

STALL_SEC = 0.8
LONG_STALL_SEC = 4.0  # longer than the settle the tests use (1.5 s)

LOADS = b"""<!doctype html><html><body><p id=s>Loading</p>
<script>
setTimeout(() => {
  document.getElementById('s').innerText = 'READY';
  const b = document.createElement('button'); b.innerText = 'Go';
  b.onclick = () => { fetch('/stall'); setTimeout(() => { document.body.append('DONE'); }, 200); };
  document.body.append(b);
  const f = document.createElement('button'); f.innerText = 'Freeze';
  f.onclick = () => { fetch('/longstall'); };
  document.body.append(f);
  const o = document.createElement('button'); o.innerText = 'Open PRS panel'; document.body.append(o);
  const t = document.createElement('span'); t.innerText = 'PRS'; document.body.append(t);
  const busy = document.createElement('span'); busy.innerText = 'Busy'; document.body.append(busy);
  const h = document.createElement('button'); h.innerText = 'Hide';
  h.onclick = () => { setTimeout(() => { busy.remove(); }, 3000); };  // outlasts the settle the tests use
  document.body.append(h);
}, 300);
</script></body></html>"""

NEVER = b"<!doctype html><html><body><p>Loading</p></body></html>"

# a prerendered page whose app never starts: its text is in the HTML, and no script ever runs
PRERENDERED = b"<!doctype html><html><body><p>Try a public genome</p><script>/* app bundle */</script></body></html>"


class _Handler(BaseHTTPRequestHandler):
    stall_until = 0.0
    long_stalls = 0

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/api/status":
            if _Handler.long_stalls:
                _Handler.long_stalls -= 1
                time.sleep(LONG_STALL_SEC)
            elif time.monotonic() < _Handler.stall_until:
                time.sleep(STALL_SEC)
            body = b"pong"
        elif self.path == "/stall":
            _Handler.stall_until = time.monotonic() + 2.0
            body = b""
        elif self.path == "/longstall":
            _Handler.long_stalls = 1
            body = b""
        elif self.path == "/never":
            body = NEVER
        elif self.path == "/prerendered":
            body = PRERENDERED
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
    _Handler.stall_until = 0.0
    _Handler.long_stalls = 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _drive(url: str, ready: str, steps: list[str], workdir: Path, ready_timeout: float = 15.0,
           max_ping: float | None = None) -> bench.BenchResult:
    parsed = [bench.Step.parse(s) for s in steps]
    return asyncio.run(bench.drive(url, ready, parsed, workdir, workdir / "shot.png",
                                   ready_timeout=ready_timeout, settle=1.5, boot_timeout=10.0, max_ping=max_ping))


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
def test_a_stall_longer_than_the_settle_is_charged_to_the_step_that_started_it(site: str, tmp_path: Path) -> None:
    result = _drive(site + "/", "READY", ["click:Freeze", "wait:0.1"], tmp_path)
    assert result.verdict is bench.Verdict.passed, result.reason
    click, after = result.steps
    assert click.worst_ping is not None and click.worst_ping >= LONG_STALL_SEC - 0.2
    assert after.worst_ping is not None and after.worst_ping < STALL_SEC


@needs_chromium
def test_a_stall_that_ends_in_an_answer_fails_its_step_over_the_ping_limit(site: str, tmp_path: Path) -> None:
    # without a limit the same 4 s stall passes (the test above): a 39 s pause on the live demo would have too
    result = _drive(site + "/", "READY", ["click:Freeze", "wait:0.1"], tmp_path, max_ping=LONG_STALL_SEC - 1.0)
    assert result.verdict is bench.Verdict.failed
    click, after = result.steps
    assert not click.ok and click.unanswered_pings == 0 and "over" in click.note
    assert after.ok
    assert result.reason == "click:Freeze"


@needs_chromium
def test_gone_waits_until_the_text_leaves_the_page(site: str, tmp_path: Path) -> None:
    result = _drive(site + "/", "READY", ["click:Hide", "gone:Busy:5", "gone:READY:1"], tmp_path)
    assert result.verdict is bench.Verdict.failed and result.reason == "gone:READY"
    _, busy, ready = result.steps
    assert busy.ok and busy.shown_after is not None and busy.shown_after >= 1.0  # 3 s less the 1.5 s settle
    assert not ready.ok and ready.note == "still shown after 1 s"


def test_no_chromium_is_not_assessed(site: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cdp, "find_chromium", lambda: None)
    result = asyncio.run(bench.drive(site + "/", "READY", [bench.Step.parse("click:Go")], tmp_path,
                                     boot_timeout=5.0))
    assert result.verdict is bench.Verdict.not_assessed
    assert result.reason == "no Chromium on this machine" and result.steps == []


def test_ready_text_the_html_already_shows_is_refused(site: str, tmp_path: Path) -> None:
    result = asyncio.run(bench.drive(site + "/prerendered", "Try a public genome", [bench.Step.parse("click:Go")],
                                     tmp_path, boot_timeout=5.0))
    assert result.verdict is bench.Verdict.not_assessed
    assert "before any script runs" in result.reason and result.steps == []


def test_text_written_by_a_script_is_not_prerendered(site: str) -> None:
    static = bench.prerendered_text(site + "/")
    assert static is not None and "Loading" in static
    assert "READY" not in static  # it is in the script's source, which is never shown


@needs_chromium
def test_a_page_that_never_loads_is_not_assessed_and_reports_no_timing(site: str, tmp_path: Path) -> None:
    result = _drive(site + "/never", "READY", ["click:Go", "until:DONE:2"], tmp_path, ready_timeout=2.0)
    assert result.verdict is bench.Verdict.not_assessed
    assert result.steps == []
    assert result.ready_after is None
    assert "never showed 'READY'" in result.reason
    assert "Loading" in result.page_text


@needs_chromium
def test_a_click_prefers_the_element_showing_exactly_the_text(site: str, tmp_path: Path) -> None:
    # a button whose text only contains "PRS" ranks above a span showing exactly "PRS"; the span is meant
    result = _drive(site + "/", "READY", ["click:PRS"], tmp_path)
    assert result.steps[0].note == "clicked 'PRS'"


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
    assert "/api/status" in result.reason and result.steps == []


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
    ("gone:Preparing the summary", "gone", "Preparing the summary", 60.0),
    ("gone:Preparing:120", "gone", "Preparing", 120.0),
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


def test_serve_runs_apart_from_the_persons_app(tmp_path: Path) -> None:
    env = bench.serve_env(4321, tmp_path / "work")
    assert env["APP_PORT"] == "4321"
    assert env["DAGSTER_PORT"] != "3005" and int(env["DAGSTER_PORT"]) > 0
    assert Path(env["DAGSTER_HOME"]) == (tmp_path / "work" / "dagster").resolve()
    data = (tmp_path / "work" / "data").resolve()
    assert {Path(env[k]) for k in ("JUST_DNA_PIPELINES_OUTPUT_DIR", "JUST_DNA_PIPELINES_INPUT_DIR",
                                   "JUST_DNA_PIPELINES_INTERIM_DIR")} == {data / "output", data / "input" / "users",
                                                                          data / "interim"}
    assert all(Path(env[k]).is_dir() for k in ("DAGSTER_HOME", "JUST_DNA_PIPELINES_INPUT_DIR"))
