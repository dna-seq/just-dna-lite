"""The page bench: drive a page of the web UI in headless Chromium, and say how long each step took to show, how
slowly `/api/status` answered meanwhile, and what the page showed. A page that never loaded is never measured.

    uv run python scripts/ui_bench/bench.py drive URL --ready TEXT [--step STEP]... [--shot PNG] [--json OUT]
    uv run python scripts/ui_bench/bench.py run TREE --ready TEXT [--step STEP]... [--cpus N] [--data DIR]

`drive` measures a server already running at URL. `run` starts `serve` from TREE (a worktree with its own `.venv`,
never the shared checkout, whose app the person runs) on a free port, with its
Dagster home and work files under `<cache>/ui-bench/<name>`, drives it, then stops the whole process group.

A STEP is one of:
  click:TEXT      click the visible element showing TEXT (exactly TEXT first, then a button or tab, then the
                  shortest text containing it)
  until:TEXT[:S]  wait until the page shows TEXT, at most S seconds (default 60)
  gone:TEXT[:S]   wait until the page no longer shows TEXT (a "building..." notice), at most S seconds
  wait:S          wait S seconds

Every step is followed by `--settle` seconds in which `/api/status` is still read, so a stall a click starts is counted
against it. `--max-ping S` also fails a step whose slowest `/api/status` answer took longer than S: without it a 39 s pause
that ends in an answer passes. Exit 0 every step done and every ping answered (within S); 1 a step failed, a ping
went unanswered or answered late; 4 not
assessed: no Chromium, the server never answered `/api/status`, or the page never showed the `--ready` text, in which case
no step is run and no timing is reported (a bench that reported a page that never loaded counted for nothing,
desk #882). A `--ready` text the page's HTML already shows before any script runs is refused too (exit 4): a
prerendered page shows it while the app behind it is dead.
"""

import asyncio
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from enum import Enum
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

import typer
from just_dna_pipelines.runtime import load_env
from pydantic import BaseModel

from cdp import Browser, BrowserUnavailable, free_port

PING_INTERVAL_SEC = 0.1
PING_TIMEOUT_SEC = 60.0
STOP_GRACE_SEC = 15.0


class Verdict(str, Enum):
    passed = "passed"
    failed = "failed"
    not_assessed = "not_assessed"


EXIT_CODES = {Verdict.passed: 0, Verdict.failed: 1, Verdict.not_assessed: 4}


class StepKind(str, Enum):
    click = "click"
    until = "until"
    gone = "gone"
    wait = "wait"


class Step(BaseModel):
    kind: StepKind
    arg: str
    limit: float

    @classmethod
    def parse(cls, text: str) -> "Step":
        kind, sep, rest = text.partition(":")
        if not sep or kind not in StepKind.__members__ or not rest:
            raise typer.BadParameter(f"{text!r}: a step is click:TEXT, until:TEXT[:S], gone:TEXT[:S] or wait:S")
        if kind == "wait":
            return cls(kind=StepKind.wait, arg=rest, limit=float(rest))
        if kind in ("until", "gone"):
            head, colon, tail = rest.rpartition(":")
            if colon and head and tail.replace(".", "", 1).isdigit():
                return cls(kind=StepKind(kind), arg=head, limit=float(tail))
            return cls(kind=StepKind(kind), arg=rest, limit=60.0)
        return cls(kind=StepKind.click, arg=rest, limit=0.0)


class StepResult(BaseModel):
    step: str
    ok: bool
    shown_after: Optional[float]
    worst_ping: Optional[float]
    unanswered_pings: int
    note: str


class BenchResult(BaseModel):
    url: str
    verdict: Verdict
    reason: str
    ready_after: Optional[float]
    steps: list[StepResult]
    page_text: str
    screenshot: Optional[str]


class Pinger:
    """Reads `/api/status` in a thread; each reading is (start, seconds, answered). One ping is in flight at a time."""

    def __init__(self, ping_url: str) -> None:
        self.ping_url = ping_url
        self.readings: list[tuple[float, float, bool]] = []
        self.in_flight_since: Optional[float] = None
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _loop(self) -> None:
        while not self._stop.is_set():
            t0 = time.monotonic()
            self.in_flight_since = t0
            answered = ping_once(self.ping_url, PING_TIMEOUT_SEC)
            self.readings.append((t0, time.monotonic() - t0, answered))
            self.in_flight_since = None
            self._stop.wait(PING_INTERVAL_SEC)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=PING_TIMEOUT_SEC + 1)

    async def settled(self, t1: float) -> None:
        """Wait until the ping in flight at T1, if any, has returned or timed out: a stall that outlasts a step's
        settle is the step's, and would otherwise belong to no step (its ping started before the next one)."""
        deadline = time.monotonic() + PING_TIMEOUT_SEC + 1
        while time.monotonic() < deadline:
            since = self.in_flight_since
            if since is None or since > t1:
                return
            await asyncio.sleep(0.05)

    def window(self, t0: float, t1: float) -> tuple[Optional[float], int]:
        """The slowest answered ping that overlaps [t0, t1], and how many overlapping ones went unanswered. A ping
        spanning two steps counts in both."""
        inside = [(d, ok) for start, d, ok in list(self.readings) if start <= t1 and start + d >= t0]
        answered = [d for d, ok in inside if ok]
        return (max(answered) if answered else None), sum(1 for _, ok in inside if not ok)


def ping_once(ping_url: str, timeout: float) -> bool:
    try:
        with urllib.request.urlopen(ping_url, timeout=timeout) as r:
            r.read()
            return 200 <= r.status < 300
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return False


def ping_url_for(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "/api/status", "", ""))


class _VisibleText(HTMLParser):
    """The text a page shows before any script runs: everything outside <script>, <style> and <template>."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag in ("script", "style", "template"):
            self._hidden += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "template") and self._hidden:
            self._hidden -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self.parts.append(data)


def prerendered_text(url: str, timeout: float = 60.0) -> Optional[str]:
    """The visible text of URL's HTML as the server sends it, or None when it could not be read."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            html = r.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
        return None
    parser = _VisibleText()
    parser.feed(html)
    return " ".join(" ".join(parser.parts).split())


def wait_for_ping(ping_url: str, limit: float, alive: Optional[subprocess.Popen[bytes]] = None) -> bool:
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if alive is not None and alive.poll() is not None:
            return False
        if ping_once(ping_url, 5.0):
            return True
        time.sleep(1.0)
    return False


CLICK_JS = """((want) => {
  want = want.toLowerCase();
  const els = [...document.querySelectorAll('button,[role=tab],[role=button],a,label,span,div,td,p,li')]
    .filter(e => e.offsetParent !== null && (e.innerText || '').trim().toLowerCase().includes(want));
  if (!els.length) return null;
  const exact = e => (e.innerText || '').trim().toLowerCase() === want ? 0 : 1;
  const rank = e => (e.tagName === 'BUTTON' || ['tab', 'button'].includes(e.getAttribute('role'))) ? 0
    : (e.tagName === 'A' ? 1 : 2);
  els.sort((a, b) => exact(a) - exact(b) || rank(a) - rank(b)
    || (a.innerText || '').trim().length - (b.innerText || '').trim().length);
  const e = els[0];
  e.scrollIntoView({block: 'center'});
  e.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, button: 0}));
  e.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, button: 0}));
  e.click();
  return (e.innerText || '').trim().slice(0, 80);
})(%s)"""

SHOWS_JS = "(document.body ? document.body.innerText : '').includes(%s)"
TEXT_JS = "(document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').trim().slice(0, 400000)"


async def _shown_within(browser: Browser, text: str, limit: float, shown: bool = True) -> Optional[float]:
    """Seconds until the page shows TEXT (or, with SHOWN false, no longer shows it); None past LIMIT."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit:
        if bool(await browser.evaluate(SHOWS_JS % json.dumps(text))) is shown:
            return round(time.monotonic() - t0, 2)
        await asyncio.sleep(0.1)
    return None


async def _run_step(browser: Browser, step: Step) -> tuple[bool, Optional[float], str]:
    if step.kind is StepKind.wait:
        await asyncio.sleep(step.limit)
        return True, None, ""
    if step.kind is StepKind.until:
        shown = await _shown_within(browser, step.arg, step.limit)
        return shown is not None, shown, "" if shown is not None else f"not shown in {step.limit:g} s"
    if step.kind is StepKind.gone:
        gone = await _shown_within(browser, step.arg, step.limit, shown=False)
        return gone is not None, gone, "" if gone is not None else f"still shown after {step.limit:g} s"
    t0 = time.monotonic()
    hit = await browser.evaluate(CLICK_JS % json.dumps(step.arg))
    if hit is None:
        return False, None, "no visible element shows that text"
    return True, round(time.monotonic() - t0, 2), f"clicked {hit!r}"


async def drive(url: str, ready: str, steps: list[Step], workdir: Path, shot: Optional[Path] = None,
                ready_timeout: float = 120.0, settle: float = 3.0, boot_timeout: float = 30.0,
                max_ping: Optional[float] = None) -> BenchResult:
    """Open URL, wait for READY, run each step; refuse to report anything once the page never loaded."""
    ping_url = ping_url_for(url)

    def refused(reason: str, ready_after: Optional[float] = None, text: str = "",
                saved: Optional[str] = None) -> BenchResult:
        return BenchResult(url=url, verdict=Verdict.not_assessed, reason=reason, ready_after=ready_after,
                           steps=[], page_text=text, screenshot=saved)

    if not wait_for_ping(ping_url, boot_timeout):
        return refused(f"the server never answered {ping_url} in {boot_timeout:g} s")
    static = prerendered_text(url)
    if static is not None and " ".join(ready.split()) in static:
        return refused(f"{ready!r} is in the page's HTML before any script runs, so it shows on a dead app too: "
                       "give --ready text the app's state writes (a sample's status, a count)")
    pinger = Pinger(ping_url)
    results: list[StepResult] = []
    ready_after: Optional[float] = None
    text = ""
    saved: Optional[str] = None
    try:
        async with Browser(workdir) as browser:
            pinger.start()
            await browser.navigate(url)
            ready_after = await _shown_within(browser, ready, ready_timeout)
            text = str(await browser.evaluate(TEXT_JS) or "")
            if shot is not None:
                await browser.screenshot(shot)
                saved = str(shot)
            if ready_after is None:
                return refused(f"the page never showed {ready!r} in {ready_timeout:g} s", None, text, saved)
            for step in steps:
                t0 = time.monotonic()
                ok, shown, note = await _run_step(browser, step)
                await asyncio.sleep(settle)
                t1 = time.monotonic()
                await pinger.settled(t1)
                worst, unanswered = pinger.window(t0, t1)
                if unanswered:
                    note = (note + "; " if note else "") + f"{unanswered} ping(s) unanswered in {PING_TIMEOUT_SEC:g} s"
                late = max_ping is not None and worst is not None and worst > max_ping
                if late:
                    note = (note + "; " if note else "") + f"a ping took {worst:.1f} s, over {max_ping:g} s"
                results.append(StepResult(step=f"{step.kind.value}:{step.arg}", ok=ok and not unanswered and not late,
                                          shown_after=shown, worst_ping=None if worst is None else round(worst, 2),
                                          unanswered_pings=unanswered, note=note))
            text = str(await browser.evaluate(TEXT_JS) or "")
            if shot is not None:
                await browser.screenshot(shot)
    except BrowserUnavailable as e:
        return refused(str(e))
    finally:
        pinger.stop()
    failed = [r.step for r in results if not r.ok]
    verdict = Verdict.failed if failed else Verdict.passed
    reason = ", ".join(failed) if failed else f"{len(results)} step(s) done"
    return BenchResult(url=url, verdict=verdict, reason=reason, ready_after=ready_after, steps=results,
                       page_text=text, screenshot=saved)


def bench_workdir(name: str) -> Path:
    """`<cache>/ui-bench/<name>`: off /tmp (often RAM) and out of the checkout."""
    load_env()
    cache = os.environ.get("JUST_DNA_PIPELINES_CACHE_DIR")
    base = Path(cache).expanduser() if cache else Path.home() / ".cache" / "just-dna-pipelines"
    path = base / "ui-bench" / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def serve_env(port: int, workdir: Path, data: Optional[Path] = None,
              dagster_home: Optional[Path] = None) -> dict[str, str]:
    """The environment `serve` runs in: its own port, Dagster home, Dagster UI and MCP ports (never 3005 or 3006,
    which the person's own app may hold), and DATA (default `<workdir>/data`, empty), never the checkout's own data folders,
    which may hold a private genome the page and its screenshot would show."""
    dagster_home = (dagster_home or workdir / "dagster").resolve()
    dagster_home.mkdir(parents=True, exist_ok=True)
    data = (data or workdir / "data").resolve()
    for sub in ("output", "input/users", "interim"):
        (data / sub).mkdir(parents=True, exist_ok=True)
    return dict(os.environ, APP_PORT=str(port), DAGSTER_HOME=str(dagster_home), DAGSTER_PORT=str(free_port()),
                JUST_DNA_MCP_PORT=str(free_port()),
                PYTHONUNBUFFERED="1", DAGSTER_DISABLE_TELEMETRY="1",
                JUST_DNA_PIPELINES_OUTPUT_DIR=str(data / "output"),
                JUST_DNA_PIPELINES_INPUT_DIR=str(data / "input" / "users"),
                JUST_DNA_PIPELINES_INTERIM_DIR=str(data / "interim"))


def serve_tree(tree: Path, port: int, workdir: Path, log: Path, data: Optional[Path] = None,
               cpus: Optional[int] = None, dagster_home: Optional[Path] = None,
               immutable: bool = False) -> subprocess.Popen[bytes]:
    """Start `serve` from TREE's own venv in a process group of its own (environment: `serve_env`), with IMMUTABLE as
    the public demo runs."""
    tree = tree.resolve()
    if (tree / ".git").is_dir():
        raise typer.BadParameter(f"{tree} is a main checkout, where the app may be running. "
                                 "Give a worktree (git worktree add).")
    python = tree / ".venv" / "bin" / "python"
    if not python.exists():
        raise typer.BadParameter(f"{python} is missing: run `uv sync` in {tree} first")
    env = serve_env(port, workdir, data, dagster_home)
    with log.open("ab") as out:
        proc = subprocess.Popen([str(python), "-c", "from just_dna_lite.cli import _serve_cli; _serve_cli()",
                                 *(["--immutable"] if immutable else [])], cwd=tree, env=env,
                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    if cpus is not None and hasattr(os, "sched_setaffinity"):
        # The first cores this process may use: a cluster job is seldom given core 0.
        os.sched_setaffinity(proc.pid, set(sorted(os.sched_getaffinity(0))[:cpus]))
    return proc


def stop_group(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    os.killpg(proc.pid, signal.SIGTERM)
    try:
        proc.wait(timeout=STOP_GRACE_SEC)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=STOP_GRACE_SEC)


def report(result: BenchResult, json_out: Optional[Path]) -> None:
    print(f"{result.verdict.value}: {result.reason}")
    if result.ready_after is not None:
        print(f"  ready after {result.ready_after} s")
    for r in result.steps:
        shown = "-" if r.shown_after is None else f"{r.shown_after} s"
        worst = "-" if r.worst_ping is None else f"{r.worst_ping} s"
        print(f"  {'ok ' if r.ok else 'BAD'} {r.step:40} shown {shown:>8}  worst ping {worst:>8}  {r.note}")
    print(f"  page: {result.page_text[:300]}")
    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(result.model_dump_json(indent=2), encoding="utf-8")


app = typer.Typer(add_completion=False, help="The page bench: drive a page of the web UI in headless Chromium.")

READY_HELP = "Text the page shows once it has loaded; until then nothing is measured"
MAX_PING_HELP = "Fail a step whose slowest /api/status answer took longer than this many seconds"
STEP_HELP = "click:TEXT, until:TEXT[:S] or wait:S, in order"


@app.command("drive")
def drive_command(url: str, ready: str = typer.Option(..., help=READY_HELP),
                  step: list[str] = typer.Option([], help=STEP_HELP),
                  shot: Optional[Path] = typer.Option(None, help="Screenshot at the end"),
                  json_out: Optional[Path] = typer.Option(None, "--json", help="The result as JSON"),
                  ready_timeout: float = 120.0, settle: float = 3.0, boot_timeout: float = 30.0,
                  max_ping: Optional[float] = typer.Option(None, help=MAX_PING_HELP),
                  name: str = typer.Option("drive", help="Work folder name under <cache>/ui-bench")) -> None:
    """Measure a server already running at URL."""
    steps = [Step.parse(s) for s in step]
    result = asyncio.run(drive(url, ready, steps, bench_workdir(name), shot, ready_timeout, settle, boot_timeout,
                               max_ping))
    report(result, json_out)
    raise typer.Exit(EXIT_CODES[result.verdict])


@app.command("run")
def run_command(tree: Path, ready: str = typer.Option(..., help=READY_HELP),
                step: list[str] = typer.Option([], help=STEP_HELP),
                name: str = typer.Option("run", help="Work folder name under <cache>/ui-bench"),
                data: Optional[Path] = typer.Option(None, help="Data folder (output/, input/users/, interim/); "
                                                    "default <work folder>/data, empty"),
                dagster_home: Optional[Path] = typer.Option(None, help="Dagster home that goes with --data "
                                                            "(its runs say which samples are ready); "
                                                            "default <work folder>/dagster"),
                cpus: Optional[int] = typer.Option(None, help="Pin the server to its first N cores"),
                port: Optional[int] = None, path: str = "/",
                shot: Optional[Path] = None, json_out: Optional[Path] = typer.Option(None, "--json"),
                boot_timeout: float = typer.Option(900.0, help="Seconds for the first build and start"),
                ready_timeout: float = 120.0, settle: float = 3.0,
                max_ping: Optional[float] = typer.Option(None, help=MAX_PING_HELP)) -> None:
    """Start `serve` from TREE, measure it, stop it."""
    steps = [Step.parse(s) for s in step]
    workdir = bench_workdir(name)
    port = port or free_port()
    log = workdir / "serve.log"
    proc = serve_tree(tree, port, workdir, log, data, cpus, dagster_home)
    print(f"serve from {tree} on port {port}, pid {proc.pid}, log {log}", flush=True)
    try:
        url = f"http://127.0.0.1:{port}{path}"
        if not wait_for_ping(ping_url_for(url), boot_timeout, alive=proc):
            gone = proc.poll()
            why = f"serve exited with {gone}" if gone is not None else f"no /api/status answer in {boot_timeout:g} s"
            result = BenchResult(url=url, verdict=Verdict.not_assessed, reason=f"{why}; see {log}",
                                 ready_after=None, steps=[], page_text="", screenshot=None)
        else:
            result = asyncio.run(drive(url, ready, steps, workdir, shot, ready_timeout, settle, max_ping=max_ping))
    finally:
        stop_group(proc)
    report(result, json_out)
    raise typer.Exit(EXIT_CODES[result.verdict])


if __name__ == "__main__":
    sys.exit(app())
