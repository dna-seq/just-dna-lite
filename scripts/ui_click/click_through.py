# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright", "httpx"]
# ///
"""Click through the new just-dna-lite UI against its real API, with real writes, as a person would.

    uv run --script scripts/ui_click/click_through.py --base http://127.0.0.1:PORT --data DIR --vcf FILE --shots DIR

`--base` is a running API that serves the built UI; `--data` is that installation's root (its `input/`, `output/`
and `interim/` folders), read to check that what the page says happened is on disk. `scripts/ui_click/run.py` makes
such an installation, starts the server and calls this script.

Each step drives the page by its visible labels and then checks three things: what the page shows, what the API
answers, and what is on disk. Through every step an uncaught page error, a console error or an `/api/` answer of
500 or more fails the step it happened in. One line is printed per step, one screenshot is written per step.

Exit 0: every step passed. Exit 1: a step failed (the line names the step, what was expected and what was seen).
Exit 4: not assessed (no Chromium, or the server never answered `/api/status`).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from playwright.sync_api import (
    BrowserContext,
    ConsoleMessage,
    Dialog,
    Error as PlaywrightError,
    FrameLocator,
    Locator,
    Page,
    Response,
    Route,
    TimeoutError as PlaywrightTimeout,
    WebError,
    sync_playwright,
)

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_NOT_ASSESSED = 4

# Fomantic UI's teal (its `.ui.teal.button` background): seen on New cohort only when the CDN stylesheet applied.
FOMANTIC_TEAL = "rgb(0, 181, 173)"
# Fomantic's icon font, which its stylesheet brings: an icon drawn in another family is an empty box.
ICON_FONT = "Icons"
FINISHED = ("succeeded", "partial", "failed", "canceled")
SEE_TIMEOUT_MS = 20_000
SETTLE_MS = 1_200
# The Analysis runs tab reads the jobs every 3 s while one is active: a run just started must show well within this.
RUN_CARD_TIMEOUT_MS = 20_000
# The module store is another server: the page waits on it, so the Catalog step allows it a minute.
STORE_TIMEOUT_MS = 60_000

# Console errors that are not the app's fault, each with its reason. Anything else fails the step.
ALLOWED_CONSOLE: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"^Failed to load resource: the server responded with a status of 404"),
        "judged with the address beside it (_on_console): only the browser's own request for /favicon.ico, made for a "
        "report, which is a standalone file that names no icon; the app's pages name theirs",
    ),
)
FAVICON_PATH = "/favicon.ico"
STORE_LOGO_SUFFIX = "/files/logo.png"

# Controls of the Module Catalog that write (install, update or remove a module): never clicked by the crawl.
WRITE_CONTROL = re.compile(r"^(install|remove|update to\b)", re.I)


class StepFailed(Exception):
    """A step did not hold: what was expected, and what was seen instead."""

    def __init__(self, expected: str, seen: str) -> None:
        super().__init__(f"expected {expected}; seen {seen}")
        self.expected = expected
        self.seen = seen


def check(condition: bool, expected: str, seen: object) -> None:
    if not condition:
        raise StepFailed(expected, str(seen))


def open_page(page: Page, url: str) -> None:
    """Load *url* and give its requests ten seconds to settle. Each step then checks the content it needs: a logo or a
    library that hangs on the internet is no fault of the page (one stalled request failed the Catalog's step, 2026-12-30)."""
    page.goto(url, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=10_000)
    except PlaywrightTimeout:
        pass


def short(text: str, limit: int = 300) -> str:
    flat = re.sub(r"\s+", " ", text).strip()
    return flat if len(flat) <= limit else flat[:limit] + "…"


@dataclass
class Settings:
    base: str
    data: Path
    vcf: Path
    shots: Path
    user: str
    module: str
    other_module: str | None
    run_timeout: float


@dataclass
class Walk:
    """The browser page, the API as the script itself asks it, the installation's folders, and what went wrong."""

    settings: Settings
    context: BrowserContext
    page: Page
    api: httpx.Client
    problems: list[str] = field(default_factory=list)
    dialogs: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    store_unreachable: bool = False
    jobs_reads: list[float] = field(default_factory=list)
    job_started: dict[str, float] = field(default_factory=dict)
    logos_failed: list[str] = field(default_factory=list)

    # ---- watching the page -------------------------------------------------------------------------------------

    def watch(self) -> None:
        self.context.on("console", self._on_console)
        self.context.on("weberror", self._on_web_error)
        self.context.on("response", self._on_response)
        self.context.on("dialog", self._on_dialog)

    def _on_console(self, message: ConsoleMessage) -> None:
        if message.type != "error":
            return
        text = message.text
        if self.store_unreachable and "502" in text:
            return  # the browser's own line for the store's documented 502, noted by _on_response
        where = message.location.get("url", "") if message.location else ""
        if not where.startswith(self.settings.base) and urlparse(where).path.endswith(STORE_LOGO_SUFFIX):
            # The module store's own server failed to serve a module's picture (seen: a 500 for one of sixteen asked
            # at once, a 200 when asked again). It is not this app's answer; the page must show the icon instead,
            # which step 7 checks (no broken picture on a card).
            self.logos_failed.append(where)
            return
        if urlparse(where).path == FAVICON_PATH and any(pattern.search(text) for pattern, _reason in ALLOWED_CONSOLE):
            return
        self.problems.append(f"console error: {short(text, 200)} ({where})")

    def _on_web_error(self, error: WebError) -> None:
        self.problems.append(f"uncaught page error: {short(str(error.error), 300)}")

    def _on_response(self, response: Response) -> None:
        path = urlparse(response.url).path
        if not response.url.startswith(self.settings.base) or not path.startswith("/api/"):
            return
        if path == "/api/jobs" and response.request.method == "GET":
            self.jobs_reads.append(time.monotonic())
        if response.status < 500:
            return
        if response.status == 502 and path.startswith("/api/store/"):
            # Documented: "A store that cannot be reached is a 502 naming it". The page must then say so (step 7).
            self.store_unreachable = True
            return
        self.problems.append(f"{response.status} from {response.request.method} {path}")

    def _on_dialog(self, dialog: Dialog) -> None:
        self.dialogs.append(dialog.message)
        dialog.accept()

    def raise_problems(self) -> None:
        if self.problems:
            seen = "; ".join(self.problems)
            self.problems.clear()
            raise StepFailed("no page error, console error or /api/ answer of 500 or more", seen)

    def finding(self, expected: str, seen: str) -> None:
        """A defect the step can walk past (by a control the page itself offers): the step still fails, naming it,
        but goes on, so what lies behind the defect is exercised too."""
        self.findings.append(f"expected {expected}; seen {seen}")

    # ---- small tools -------------------------------------------------------------------------------------------

    def see(self, locator: Locator, what: str, timeout_ms: int = SEE_TIMEOUT_MS) -> Locator:
        """Wait until *locator* is visible, or fail saying what was looked for and what the page shows instead."""
        try:
            locator.first.wait_for(state="visible", timeout=timeout_ms)
        except PlaywrightTimeout:
            raise StepFailed(f"{what} visible within {timeout_ms // 1000} s", f"page text: {short(self.body_text(), 500)}") from None
        return locator.first

    def gone(self, locator: Locator, what: str, timeout_ms: int = SEE_TIMEOUT_MS) -> None:
        try:
            locator.first.wait_for(state="hidden", timeout=timeout_ms)
        except PlaywrightTimeout:
            raise StepFailed(f"{what} gone within {timeout_ms // 1000} s", "it is still shown") from None

    def address_has(self, part: str, what: str) -> None:
        try:
            self.page.wait_for_url(lambda url: part in url, timeout=SEE_TIMEOUT_MS)
        except PlaywrightTimeout:
            raise StepFailed(what, self.page.url) from None

    def body_text(self) -> str:
        return str(self.page.evaluate("document.body ? document.body.innerText : ''"))

    def get(self, path: str) -> Any:
        response = self.api.get(path)
        check(response.status_code == 200, f"GET {path} to answer 200", f"{response.status_code} {short(response.text)}")
        return response.json()

    def answered(self, response: Response, expected_status: int, what: str) -> Any:
        """The JSON of a response the page's click caused, after checking its status."""
        body = response.text() if response.status != 204 else ""
        check(response.status == expected_status, f"{what}: {response.request.method} {urlparse(response.url).path} to answer {expected_status}",
              f"{response.status} {short(body)}")
        return json.loads(body) if body else None

    def click_for_response(self, control: Locator, method: str, path_pattern: str, expected_status: int, what: str) -> Any:
        """Click *control* and return the JSON the matching request was answered with; fail when no such request
        leaves the page (a button that does nothing) or its status is another."""
        matches = re.compile(path_pattern)
        try:
            with self.page.expect_response(
                lambda r: r.request.method == method and matches.search(urlparse(r.url).path) is not None, timeout=SEE_TIMEOUT_MS
            ) as caught:
                control.click()
        except PlaywrightTimeout:
            raise StepFailed(f"{what}: a {method} request matching {path_pattern} after the click", "no such request left the page") from None
        answer = self.answered(caught.value, expected_status, what)
        if isinstance(answer, dict) and "job_id" in answer:
            self.job_started[str(answer["job_id"])] = time.monotonic()
        return answer

    def open_app(self, query: str = "") -> None:
        """The app's main page for the run's folder; a fresh installation's own folder (`local`) needs no address."""
        user = "" if self.settings.user == "local" else f"user={quote(self.settings.user)}"
        parts = [part for part in (user, query) if part]
        open_page(self.page, f"{self.settings.base}/{'?' + '&'.join(parts) if parts else ''}")

    def tab(self, name: str) -> Locator:
        return self.page.get_by_role("tab", name=re.compile(rf"^\s*{re.escape(name)}"))

    def open_tab(self, name: str) -> None:
        tab = self.see(self.tab(name), f"the {name} tab")
        tab.click()
        check(tab.get_attribute("aria-selected") == "true", f"the {name} tab selected after a click", tab.get_attribute("aria-selected"))

    def new_analysis(self, item: str) -> Locator:
        """Press New analysis in the banner, which opens the Analysis runs tab, and return the choice of that title on
        top of the runs."""
        self.see(self.page.locator(".banner").get_by_role("button", name=re.compile("New analysis")), "the New analysis button").click()
        check(self.tab("Analysis runs").get_attribute("aria-selected") == "true", "New analysis to open the Analysis runs tab", "another tab")
        return self.see(self.page.locator("button.new-analysis-item", has_text=item), f"the choice “{item}”")

    def input_dir(self) -> Path:
        return self.settings.data / "input" / self.settings.user

    def output_dir(self) -> Path:
        return self.settings.data / "output" / self.settings.user

    def cohorts_on_disk(self) -> list[dict[str, Any]]:
        path = self.output_dir() / "cohorts.json"
        check(path.is_file(), f"the cohorts file {path}", "no such file")
        return list(json.loads(path.read_text(encoding="utf-8"))["cohorts"])

    def sample_id(self, sample: str) -> str:
        return f"{self.settings.user}/{sample}"

    def module_title(self, name: str) -> str:
        modules = {m["name"]: m for m in self.get("/api/modules")}
        check(name in modules, f"module {name} among the modules the API discovers", sorted(modules))
        return str(modules[name]["title"] or name)

    # ---- running a job from the picker ---------------------------------------------------------------------------

    def pick_and_run(self, who: str) -> dict[str, Any]:
        """In the open module picker: untick everything, tick the run's module, start, and return the started job."""
        picker = self.see(self.page.get_by_role("group", name="Choose annotation modules"), "the module picker")
        title = self.module_title(self.settings.module)
        total = len(self.get("/api/modules"))
        self.see(picker.get_by_text(f"{total} of {total} modules chosen"), f"the picker opening with all {total} modules ticked")
        picker.get_by_role("button", name="None", exact=True).click()
        self.see(picker.get_by_text(f"0 of {total} modules chosen"), "“None” to untick every module")
        check(picker.get_by_role("button", name=re.compile("^Run 0 modules")).is_disabled(), "Run disabled with no module ticked", "enabled")
        picker.locator("label.module-choice", has_text=title).get_by_role("checkbox").check()
        self.see(picker.get_by_text(f"1 of {total} modules chosen"), f"a tick on “{title}” to count one module")
        run = self.see(picker.get_by_role("button", name=f"Run 1 module on {who}"), f"the button “Run 1 module on {who}”")
        job = self.click_for_response(run, "POST", r"^/api/annotations$", 202, "starting the annotation")
        check(job.get("modules") == [self.settings.module], f"the job to run {[self.settings.module]} only", job.get("modules"))
        return dict(job)

    def jobs_reads_since(self, job_id: str) -> int:
        """How many times the page asked for the job list after the POST that started *job_id* was answered."""
        return sum(1 for at in self.jobs_reads if at > self.job_started.get(job_id, 0.0))

    def follow_job(self, job_id: str, kind_words: str) -> dict[str, Any]:
        """Wait for the job to end (asking the API), then hold the Analysis runs tab to the same end."""
        selected = self.tab("Analysis runs").get_attribute("aria-selected")
        check(selected == "true", "the Analysis runs tab opened by the start of a run", f"aria-selected={selected}")
        card = self.page.locator("li.run-card", has_text=job_id)
        try:
            card.first.wait_for(state="visible", timeout=RUN_CARD_TIMEOUT_MS)
        except PlaywrightTimeout:
            self.finding(
                f"the run just started ({job_id}) on the Analysis runs tab within {RUN_CARD_TIMEOUT_MS // 1000} s, without a click",
                f"“{short(self.page.locator('.runs').first.inner_text(), 160)}”; the page read /api/jobs "
                f"{self.jobs_reads_since(job_id)} times after the start",
            )
            self.page.locator(".runs").get_by_role("button", name="Refresh").click()
            self.see(card, f"a run card for job {job_id} after a click on Refresh")
        self.see(card.get_by_text(kind_words, exact=True), f"the run card to say “{kind_words}”")
        deadline = time.monotonic() + self.settings.run_timeout
        job = self.get(f"/api/jobs/{job_id}")
        while job["status"] not in FINISHED and time.monotonic() < deadline:
            self.page.wait_for_timeout(3_000)
            job = self.get(f"/api/jobs/{job_id}")
        check(job["status"] in FINISHED, f"job {job_id} to end within {self.settings.run_timeout:.0f} s", f"still {job['status']}")
        check(job["status"] == "succeeded", f"job {job_id} to succeed",
              f"{job['status']}: {job.get('error')}; log: {' | '.join((job.get('log_tail') or [])[-6:])}")
        # The tab reads the jobs again every 3 s while one is active.
        self.see(card.locator(".ui.label", has_text="succeeded"), f"the run card of {job_id} to read “succeeded”", 30_000)
        self.gone(card.locator(".ui.label .loading.icon"), "the run card's spinner")
        # Every analysis is a Dagster run a person can open (Anton, 2026-12-25): each sample's, or the job's own.
        run_ids = [r for r in [*(s["run_id"] for s in job["samples"]), job["run_id"]] if r]
        check(bool(run_ids), f"the job {job_id} to have a Dagster run", "none on the job or its samples")
        # What it did stands on the card, so that nobody has to open Dagster for it (Anton, 2026-12-26).
        facts = self.see(card.locator(".run-done"), "what the run did, on its card").inner_text()
        check("GB of memory" in facts, "the card to say how much memory the run took", facts)
        if job["kind"] == "annotation":
            check(re.search(r"\d+ of \d+ modules read", facts) is not None and "variants matched" in facts,
                  "the card to say how many modules were read and what matched", facts)
        links = [str(a.get_attribute("href")) for a in card.get_by_role("link", name=re.compile("in Dagster$")).all()]
        check(links == [f"{job['dagster_ui']}/runs/{r}" for r in run_ids], "the run card to link each of its Dagster runs", links)
        return dict(job)


# ---- the steps ---------------------------------------------------------------------------------------------------


def step_start_page(walk: Walk) -> str:
    page = walk.page
    walk.open_app()
    walk.see(page.get_by_role("heading", name="Just-DNA-Lite"), "the start page's heading")
    new_cohort = walk.see(page.get_by_role("button", name="New cohort"), "the New cohort button")
    colour = new_cohort.evaluate("e => getComputedStyle(e).backgroundColor")
    check(colour == FOMANTIC_TEAL, f"New cohort drawn in Fomantic's teal {FOMANTIC_TEAL} (the CDN stylesheet applied)", colour)
    icon_font = page.locator("header.topbar nav i.icon").first.evaluate("e => getComputedStyle(e).fontFamily")
    check(ICON_FONT.lower() in icon_font.lower(), f"the top bar's icons drawn in the “{ICON_FONT}” font", icon_font)
    check(bool(page.evaluate("document.fonts.check('16px Icons')")), "the icon font loaded", "document.fonts.check is false")
    layout = page.locator(".app-shell").evaluate("e => getComputedStyle(e).display")
    check(layout in ("flex", "grid"), "the app's own stylesheet applied (sidebar beside the main area)", f"display: {layout}")
    side = page.locator("aside.sidebar").bounding_box()
    main = page.locator(".main-area").bounding_box()
    check(side is not None and main is not None and side["x"] + side["width"] <= main["x"] + 1,
          "the sidebar left of the main area", f"sidebar {side}, main {main}")

    opened: list[str] = []
    nav = page.get_by_role("navigation", name="Pages")
    for label, path, landmark in (
        ("Module Catalog", "/catalog/", page.locator(".banner", has_text="Module Catalog")),
        ("FAQ", "/faq/", page.get_by_role("heading", name="Frequently Asked Questions")),
        ("Genomic analysis", "/", page.get_by_role("heading", name="Just-DNA-Lite")),
    ):
        link = walk.see(nav.get_by_role("link", name=label), f"the top bar link “{label}”")
        link.click()
        page.wait_for_load_state("networkidle")
        check(urlparse(page.url).path == path, f"“{label}” to open {path}", page.url)
        walk.see(landmark, f"the page “{label}” opens")
        current = nav.get_by_role("link", name=label).get_attribute("aria-current")
        check(current == "page", f"“{label}” marked as the current page", f"aria-current={current}")
        opened.append(path)
    open_page(page, f"{walk.settings.base}/faq/")
    page.locator("a.topbar-home").click()
    page.wait_for_load_state("networkidle")
    check(urlparse(page.url).path == "/", "the logo to lead home", page.url)
    walk.see(page.get_by_role("heading", name="Just-DNA-Lite"), "the start page after a click on the logo")

    walk.open_app()
    pill = walk.see(page.locator("[data-go='editor']"), "the start page's upload pill")
    pill.click()
    walk.see(page.locator(".banner", has_text="Samples on this machine"), "the Sample editor after a click on the upload pill")
    walk.address_has("page=samples", "the address to name the Sample editor")
    return f"styled ({colour}, icon font loaded); top bar opened {', '.join(opened)} and home; the upload pill opens the editor"


def upload(walk: Walk, name: str) -> None:
    """Upload the run's VCF under *name* through the Sample editor's own file input, and check page, API and disk."""
    page = walk.page
    settings = walk.settings
    sample = name.removesuffix(".gz").removesuffix(".vcf")
    content = settings.vcf.read_bytes()
    chooser = page.get_by_label("Upload files")
    check(chooser.count() == 1, "one file input labelled “Upload files”", f"{chooser.count()} found")
    try:
        with page.expect_response(
            lambda r: r.request.method == "POST" and urlparse(r.url).path == f"/api/users/{quote(settings.user)}/samples", timeout=60_000
        ) as caught:
            chooser.set_input_files({"name": name, "mimeType": "text/vcf", "buffer": content})
    except PlaywrightTimeout:
        raise StepFailed(f"choosing {name} to send POST /api/users/{settings.user}/samples", "no such request left the page") from None
    placed = walk.answered(caught.value, 201, f"uploading {name}")
    check(placed["sample_id"] == walk.sample_id(sample), f"the upload to answer sample {walk.sample_id(sample)}", placed["sample_id"])
    walk.see(page.locator(".ui.positive.message", has_text=f"Added {sample} to {settings.user}"), f"the note “Added {sample} to {settings.user}”")
    walk.see(page.locator("button.sample-select", has_text=sample), f"{sample} listed in the Sample editor")
    on_disk = walk.input_dir() / name
    check(on_disk.is_file(), f"the uploaded file at {on_disk}", "no such file")
    check(hashlib.sha256(on_disk.read_bytes()).hexdigest() == hashlib.sha256(content).hexdigest(),
          f"{on_disk} to hold the bytes sent", f"{on_disk.stat().st_size} bytes, another digest")
    leftovers = [p.name for p in walk.input_dir().iterdir() if p.name.startswith(".")]
    check(not leftovers, "no hidden temporary file left beside the upload", leftovers)
    listed = [s["sample_id"] for s in walk.get("/api/samples")["samples"]]
    check(walk.sample_id(sample) in listed, f"{walk.sample_id(sample)} in GET /api/samples", listed)


def step_upload(walk: Walk) -> str:
    page = walk.page
    walk.open_app()
    before = [s["sample_id"] for s in walk.get("/api/samples")["samples"] if s["user"] == walk.settings.user]
    check(before == [], f"folder {walk.settings.user} to start without samples", before)
    walk.see(page.get_by_role("button", name="Sample editor"), "the Sample editor button").click()
    walk.see(page.locator(".banner", has_text="Samples on this machine"), "the Sample editor")
    upload(walk, "antku_small.vcf")
    upload(walk, "antku_twin.vcf")
    # Nobody has to start anything: each file is read by itself, and the page says so wherever the person is
    # (Anton, 2026-12-26: "I uploaded several other samples and I do not see anything happening").
    activity = walk.see(page.locator("button.activity-button", has_text=re.compile("running|waiting")), "the top bar to say that work is going on")
    said = activity.inner_text().strip()
    activity.click()
    panel = walk.see(page.locator(".activity-panel"), "the panel of what is going on")
    walk.see(panel.get_by_text("Normalization", exact=True).first, "the panel to name the normalization")
    page.screenshot(path=str(walk.settings.shots / "02a-activity.png"))
    page.keyboard.press("Escape")
    walk.gone(panel, "the panel after Escape")
    for sample in ("antku_small", "antku_twin"):
        row = page.locator("li.sample-card", has_text=sample)
        walk.see(row.locator(".ui.blue.label", has_text="normalized"), f"{sample}'s status to become “normalized” without a reload", 180_000)
    readings = [j for j in walk.get("/api/jobs") if j["kind"] == "normalize"]
    check([j["status"] for j in readings] == ["succeeded"] * 2 and all(s["run_id"] for j in readings for s in j["samples"]),
          "a normalization for each file, each a Dagster run", readings)
    count = walk.see(page.locator("aside.sidebar .side-editor small"), "the sidebar's sample count").inner_text()
    total = len(walk.get("/api/samples")["samples"])
    check(count.strip().startswith(f"{total} sample"), f"the sidebar to count {total} samples on this machine", count)
    return f"antku_small.vcf and antku_twin.vcf uploaded to {walk.settings.user}/, on disk byte for byte, and normalized by themselves; the top bar said “{said}”"


def quality_cell(walk: Walk, sample: str) -> Locator:
    """The *Normalized* cell of *sample*'s column in the table of samples."""
    heads = [str(h.get_attribute("data-sample")) for h in walk.page.locator(".sample-quality thead th[data-sample]").all()]
    check(walk.sample_id(sample) in heads, f"a column for {sample} in the table of samples", heads)
    return walk.page.locator(".sample-quality tbody tr").first.locator("td").nth(heads.index(walk.sample_id(sample)) + 1)


def step_new_files(walk: Walk) -> str:
    """A file copied into the folder is normalized without a click, and can be paused and resumed; one that cannot be
    normalized says why in its column and in the top bar's panel; what the file shows fills the fields nobody filled in,
    and an edit made in the table is kept."""
    page = walk.page
    before, broken = "antku_before", "antku_old"
    (walk.input_dir() / f"{before}.vcf").write_bytes(walk.settings.vcf.read_bytes())
    walk.open_app(f"sample={quote(walk.sample_id(before), safe='')}")
    walk.open_tab("Files")
    walk.see(quality_cell(walk, before).locator(".normalizing"), "the normalization to start by itself, with its progress in the column")
    page.screenshot(path=str(walk.settings.shots / "02c-normalizing.png"))
    stopped = walk.click_for_response(page.get_by_role("button", name=f"Pause {before}"), "POST", r"/cancel$", 200, "Pause")
    check(stopped["status"] == "canceled", "the normalization stopped by Pause", stopped["status"])
    walk.see(quality_cell(walk, before).get_by_text("Paused"), "the column to say it is paused")
    page.screenshot(path=str(walk.settings.shots / "02c-paused.png"))
    page.reload(wait_until="networkidle")
    walk.open_tab("Files")
    page.wait_for_timeout(4_000)            # long enough for the page to ask for the files nothing has tried
    walk.see(quality_cell(walk, before).get_by_text("Paused"), "a paused file to stay paused after a reload")
    walk.click_for_response(page.get_by_role("button", name=f"Resume {before}"), "POST", r"/readings$", 202, "Resume")
    walk.see(quality_cell(walk, before).locator(".normalizing"), "the progress again after Resume")
    walk.see(quality_cell(walk, before).get_by_text("Yes", exact=True), "the column to say it is normalized, without a reload", 180_000)
    species = walk.see(page.get_by_label(f"Species of {before}"), "the species field of the column")
    walk.see(page.locator(".sample-quality .field-row small", has_text="from the file"), "the species read from the file, and said to be")
    check(species.locator("option:checked").inner_text() == "Homo sapiens" and species.input_value() == "",
          "the species filled in and not saved", (species.locator("option:checked").inner_text(), species.input_value()))
    details = f"/api/samples/{quote(walk.settings.user)}/{before}/details"
    check(walk.get(details)["species"] == "", "nothing saved in the details by it", walk.get(details)["species"])
    # The first save is held until the next field is being typed: its answer must not empty what is typed there.
    held: list[Route] = []
    page.route(re.compile(r"/details$"), lambda route: held.append(route) if route.request.method == "PATCH" else route.continue_())
    page.get_by_label(f"Sex of {before}").select_option("Female")
    notes = page.get_by_label(f"Notes of {before}")
    notes.fill("Grüße")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    check(len(held) == 1, "the first edit sent and not answered yet while the next is typed", len(held))
    held[0].continue_()
    walk.see(page.locator(".field-saved").first, "the first edit to be saved")
    page.unroute(re.compile(r"/details$"))
    check(notes.input_value() == "Grüße", "the text being typed to stay when another field was saved", notes.input_value())
    notes.press("Tab")
    page.wait_for_function("document.querySelectorAll('.field-saved').length === 2", timeout=SEE_TIMEOUT_MS)
    saved = walk.get(details)
    check((saved["sex"], saved["notes"]) == ("Female", "Grüße"), "both edits saved", {k: saved[k] for k in ("sex", "notes")})
    page.screenshot(path=str(walk.settings.shots / "02d-edited.png"))

    walk.open_app("page=samples")
    old = b"\n".join([b"##fileformat=VCFv4.2", b"##contig=<ID=chr1,length=247249719>", b"##contig=<ID=chr2,length=242951149>",
                      b"##contig=<ID=chr3,length=199501827>", b'##FORMAT=<ID=GT,Number=1,Type=String,Description="Genotype">',
                      b"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS1", b"chr1\t100\trs1\tA\tG\t50\tPASS\t.\tGT\t0/1", b""])
    page.get_by_label("Upload files").set_input_files({"name": f"{broken}.vcf", "mimeType": "text/vcf", "buffer": old})
    row = page.locator("li.sample-card", has_text=broken)
    walk.see(row.locator(".ui.red.label", has_text="could not be normalized"), "the status of a file that cannot be normalized", 180_000)
    open_page(page, f"{walk.settings.base}/catalog/")
    walk.see(page.locator("button.activity-button"), "the top bar's button on another page").click()
    reason = walk.see(page.locator(".activity-panel .activity-error").first, "the reason in its panel").inner_text()
    check("GRCh36" in reason and "Error" not in reason, "the reason to name the build it cannot read, in a sentence", reason)
    page.screenshot(path=str(walk.settings.shots / "02e-could-not-be-normalized.png"))
    page.locator(".activity-panel").get_by_role("link", name=broken).first.click()
    walk.see(page.locator(".banner", has_text=broken), "the sample's own page, from the panel")
    walk.open_tab("Files")
    walk.see(quality_cell(walk, broken).get_by_text(re.compile("Could not be normalized: .*GRCh36")), "the reason in its column")
    walk.click_for_response(page.get_by_role("button", name=f"Try again {broken}"), "POST", r"/readings$", 202, "trying again")
    walk.see(quality_cell(walk, broken).locator(".normalizing"), "the progress of the second try")
    walk.see(quality_cell(walk, broken).get_by_text(re.compile("Could not be normalized")), "the same answer for the same file", 180_000)
    for sample in (before, broken):
        gone = walk.api.delete(f"/api/samples/{quote(walk.settings.user)}/{sample}")
        check(gone.status_code == 204, f"{sample} removed", gone.status_code)
    return (f"{before} normalized without a click, paused, still paused after a reload and resumed, its species read from the file, two fields edited there and kept; "
            f"{broken} refused with the reason in the list, in its column and in the top bar's panel")


def step_conversion_data(walk: Walk) -> str:
    """A genotyping-chip file waits for the conversion data (issue 75): the page asks once with the size, says a refusal,
    and shows the download going with Stop. The download itself, 1.8 GB from Ensembl, is never started here: the page's
    request is answered by this script (`tests/test_conversion_data.py` runs the real one from a small server)."""
    page, chip = walk.page, "my_chip"
    state = walk.get("/api/conversion-data")
    check(state["ready"] is False and state["waiting"] == [], "an installation without the conversion data, and nobody waiting", state)
    walk.open_app("page=samples")
    notice = page.locator(".conversion-data")
    check(notice.count() == 0, "nothing asked while no file needs it", notice.count())
    rows = "".join(f"rs{i}\t1\t{1_000_000 + 1000 * i}\tAG\n" for i in range(1, 60))
    text = ("# This data file generated by 23andMe at: Mon Jan 01 00:00:00 2024\n#\n# We are using reference human assembly build 37 "
            "(also known as Annotation Release 104).\n# rsid\tchromosome\tposition\tgenotype\n" + rows)
    page.get_by_label("Upload files").set_input_files({"name": f"{chip}.txt", "mimeType": "text/plain", "buffer": text.encode()})
    walk.see(notice.get_by_text("1 file cannot be read yet: my_chip."), "the page to say which file waits, without a reload", 180_000)
    said = notice.inner_text()
    check(f"{state['download_bytes'] / 1e9:.1f} GB" in said and "2.2 GB" in said and "uv run" not in said, "the download's size and its place on disk, and no command", said)
    page.screenshot(path=str(walk.settings.shots / "02f-conversion-data-asked.png"))

    card = page.locator("li.sample-card", has_text=chip)
    walk.see(card.locator(".ui.orange.label", has_text="waits for conversion data"), "the file's card to say that it waits, not that it failed")
    walk.see(page.locator("button.activity-button"), "the top bar's button").click()
    panel = walk.see(page.locator(".activity-panel"), "its panel")
    walk.see(panel.get_by_text("waits for the conversion data"), "the panel to say the same")
    check("uv run" not in panel.inner_text(), "no terminal command in the panel", panel.inner_text())
    page.keyboard.press("Escape")

    asked: list[str] = []
    def refuse(route: Route) -> None:
        if route.request.method != "POST":
            return route.continue_()
        asked.append(route.request.url)
        route.fulfill(status=400, json={"detail": "This disk is too full for it."})
    page.route(re.compile(r"/api/conversion-data$"), refuse)
    notice.get_by_role("button", name="Download the conversion data").click()
    walk.see(notice.get_by_text("This disk is too full for it."), "a refusal in the notice, in the server's words")
    check(len(asked) == 1, "one request for the download", asked)
    # The browser logs the refusal this script sent; that one line is expected, and nothing else is.
    refusals = [p for p in walk.problems if "status of 400" in p and "/api/conversion-data" in p]
    check(len(refusals) == 1, "the refusal alone in the browser's console", walk.problems)
    walk.problems.remove(refusals[0])
    page.unroute(re.compile(r"/api/conversion-data$"))

    def with_download(route: Route) -> None:
        answer = route.fetch()
        job = {"job_id": "a-download", "kind": "conversion_data", "status": "running", "created_at": "2027-01-01T12:00:00+00:00",
               "step": "Downloading the older human genome map (GRCh37)", "modules": [],
               "samples": [{"requested": "conversion data", "status": "running", "progress": {"done": 412, "total": 1752, "unit": "MB"}}]}
        route.fulfill(response=answer, json=[job, *answer.json()])
    page.route(re.compile(r"/api/jobs(\?.*)?$"), with_download)
    page.reload(wait_until="networkidle")
    walk.see(notice.get_by_text("412 of 1752 MB"), "how far the download has come")
    width = notice.locator(".progress .bar").evaluate("bar => bar.getBoundingClientRect().width / bar.parentElement.getBoundingClientRect().width")
    check(0.2 < width < 0.27, "the bar at 412 of 1752", width)
    stop: list[str] = []
    page.route(re.compile(r"/api/jobs/a-download/cancel$"), lambda route: (stop.append("stop"), route.fulfill(status=200, json={}))[-1])
    notice.get_by_role("button", name="Stop").click()
    page.wait_for_timeout(500)
    check(stop == ["stop"], "Stop to stop that download", stop)
    page.screenshot(path=str(walk.settings.shots / "02f-conversion-data-going.png"))
    page.unroute_all()

    page.set_viewport_size({"width": 390, "height": 844})
    walk.open_app(f"sample={quote(walk.sample_id(chip), safe='')}")
    walk.see(notice, "the notice on a phone")
    check(page.evaluate("document.documentElement.scrollWidth") <= 390, "nothing wider than the phone", page.evaluate("document.documentElement.scrollWidth"))
    page.screenshot(path=str(walk.settings.shots / "02f-conversion-data-phone.png"))
    page.set_viewport_size({"width": 1500, "height": 900})
    walk.open_tab("Files")
    walk.see(quality_cell(walk, chip).get_by_text("Waits for the conversion data"), "the file's own column to say what it waits for")
    gone = walk.api.delete(f"/api/samples/{quote(walk.settings.user)}/{chip}")
    check(gone.status_code == 204, f"{chip} removed", gone.status_code)
    walk.open_app("page=samples")
    page.wait_for_timeout(1500)
    check(notice.count() == 0, "nothing asked once the file is gone", notice.count())
    return f"{chip}.txt waits, the page names it with both sizes, shows a refusal and a download going with Stop, and asks nothing once the file is gone"


def step_annotate_sample(walk: Walk) -> str:
    page = walk.page
    settings = walk.settings
    sample = "antku_small"
    walk.open_app("page=samples")
    walk.see(page.locator("button.sample-select", has_text=sample), f"{sample} in the Sample editor").click()
    walk.see(page.locator(".banner", has_text=f"Results for {sample}"), f"the view of {sample}")
    walk.address_has(f"sample={quote(walk.sample_id(sample), safe='')}", "the address to name the sample")
    walk.see(page.get_by_text("No report yet").first, "“No report yet” before any run")

    walk.new_analysis("Choose annotation modules").click()
    started = time.monotonic()
    job = walk.pick_and_run(sample)
    walk.follow_job(job["job_id"], "Annotation")
    took = time.monotonic() - started

    reports_dir = walk.output_dir() / sample / "reports"
    on_disk = sorted(p.name for p in reports_dir.glob("*.html"))
    check(len(on_disk) == 1, f"one report file in {reports_dir}", on_disk)
    listed = walk.get(f"/api/samples/{quote(settings.user)}/{sample}/reports")
    check([r["name"] for r in listed] == on_disk, "GET .../reports to list the file on disk", [r["name"] for r in listed])
    info = next(s for s in walk.get("/api/samples")["samples"] if s["sample_id"] == walk.sample_id(sample))
    check(info["annotated_modules"] == [settings.module] and info["normalized"] is True,
          f"the sample listed as read and annotated by {[settings.module]}", {k: info[k] for k in ("annotated_modules", "normalized")})

    walk.open_tab("Reports")
    badge = walk.see(walk.tab("Reports").locator(".ui.circular.label"), "the Reports tab's count").inner_text().strip()
    check(badge == "1", "the Reports tab to count 1 report once the run ended", badge)
    link = walk.see(page.locator(f"a.report-item[href$='/{quote(on_disk[0])}']"), f"a link to {on_disk[0]} on the Reports tab")
    check(link.get_attribute("title") == on_disk[0], "the report link to carry its file name", link.get_attribute("title"))
    with walk.context.expect_page() as opened:
        link.click()
    report = opened.value
    report.wait_for_load_state("load")
    check(urlparse(report.url).path == f"/api/reports/{quote(settings.user)}/{sample}/{quote(on_disk[0])}", "the report's address", report.url)
    section = report.locator(f"#module-{settings.module}")
    try:
        section.first.wait_for(state="attached", timeout=SEE_TIMEOUT_MS)
    except PlaywrightTimeout:
        raise StepFailed(f"the report to hold the section #module-{settings.module}",
                         short(str(report.evaluate("[...document.querySelectorAll('section[id]')].map(s => s.id).join(', ')")))) from None
    heading = short(section.first.locator("h2, h3").first.inner_text())
    check(heading != "", f"a heading in the section #module-{settings.module}", "an empty heading")
    manifest = json.loads((reports_dir / on_disk[0]).with_suffix(".manifest.json").read_text(encoding="utf-8"))
    ran = sorted(m["name"] for m in manifest["modules"])
    check(ran == [settings.module], f"the report's run manifest to name {[settings.module]} only", ran)
    if settings.other_module:
        check(report.locator(f"#module-{settings.other_module}").count() == 0,
              f"no section of the unticked module {settings.other_module}", "its section is in the report")
    report.screenshot(path=str(settings.shots / "03b-report.png"))
    report.close()
    return f"job {job['job_id']} succeeded in {took:.0f} s; {on_disk[0]} written, listed and opened with section #module-{settings.module} (“{heading}”)"


def step_stop_and_run_again(walk: Walk) -> str:
    """On the Analysis runs tab: start the ended annotation again from the file, stop that run, start it once more."""
    page = walk.page
    settings = walk.settings
    sample = "antku_small"
    walk.open_app(f"sample={quote(walk.sample_id(sample), safe='')}")
    walk.open_tab("Analysis runs")
    ended = walk.see(page.locator("li.run-card", has_text="succeeded").first, "the run card of the annotation that ended")
    check(ended.get_by_role("button", name="Stop").count() == 0, "no Stop button on a run that ended", "a Stop button")
    slow = walk.click_for_response(ended.get_by_role("button", name="Run again from the file"), "POST", r"^/api/jobs/[^/]+/again$", 202,
                                   "starting the run again from the file")
    check(slow.get("modules") == [settings.module], f"the new run to take the old run's modules {[settings.module]}", slow.get("modules"))
    check([s["requested"] for s in slow["samples"]] == [walk.sample_id(sample)], "the new run to take the old run's sample",
          [s["requested"] for s in slow["samples"]])
    card = walk.see(page.locator("li.run-card", has_text=slow["job_id"]), f"a run card for the new run {slow['job_id']}", RUN_CARD_TIMEOUT_MS)
    check(card.get_by_role("button", name="Run again", exact=True).count() == 0, "no Run again on a run still going", "a Run again button")
    card.get_by_role("button", name="Stop", exact=True).click()
    walk.see(card.get_by_text("Stop this run?"), "the question before a run is stopped")
    card.get_by_role("button", name="Keep running").click()
    walk.gone(card.get_by_text("Stop this run?"), "the question after “Keep running”")
    check(walk.get(f"/api/jobs/{slow['job_id']}")["status"] in ("queued", "running"), "the run still going after “Keep running”",
          walk.get(f"/api/jobs/{slow['job_id']}")["status"])
    card.get_by_role("button", name="Stop", exact=True).click()
    page.screenshot(path=str(settings.shots / "03c-stop-asked.png"))
    stopped = walk.click_for_response(card.get_by_role("button", name="Yes, stop it"), "POST", rf"^/api/jobs/{slow['job_id']}/cancel$", 200,
                                      "stopping the run")
    check(stopped["status"] == "canceled", "the stopped run to be canceled", stopped["status"])
    walk.see(card.locator(".ui.label", has_text="canceled"), "the run card to read “canceled”", 30_000)
    walk.gone(card.get_by_role("button", name="Stop", exact=True), "the Stop button of a stopped run")
    page.screenshot(path=str(settings.shots / "03d-stopped.png"))
    again = walk.click_for_response(card.get_by_role("button", name="Run again", exact=True), "POST", rf"^/api/jobs/{slow['job_id']}/again$", 202,
                                    "running the stopped run again")
    check(again["job_id"] != slow["job_id"], "a new job for the run started again", again["job_id"])
    walk.follow_job(again["job_id"], "Annotation")
    info = next(s for s in walk.get("/api/samples")["samples"] if s["sample_id"] == walk.sample_id(sample))
    check(info["annotated_modules"] == [settings.module] and info["normalized"] is True,
          "the sample read and annotated after the stopped run was started again", {k: info[k] for k in ("annotated_modules", "normalized")})
    return f"run {slow['job_id']} started from the ended one, kept, then stopped (canceled); {again['job_id']} started from it and succeeded"


def step_export_vcf(walk: Walk) -> str:
    """Files, "Export to VCF, one per module": the files are written and the export is a run in Dagster."""
    page = walk.page
    sample = "antku_small"
    walk.open_app(f"sample={quote(walk.sample_id(sample), safe='')}")
    walk.open_tab("Files")
    button = walk.see(page.get_by_role("button", name="Export to VCF, one per module"), "the button that exports a VCF per module")
    job = walk.click_for_response(button, "POST", r"^/api/samples/[^/]+/[^/]+/vcf-exports$", 202, "exporting to VCF")
    check(job["kind"] == "vcf_export", "a job of kind vcf_export", job["kind"])
    walk.see(page.get_by_text("The VCF export is written."), "the note that the export is written", int(walk.settings.run_timeout * 1000))
    written = sorted(p.name for p in (walk.output_dir() / sample / "vcf_exports").iterdir())
    check(written == [f"{walk.settings.module}_annotated.vcf.gz"], "one VCF for the one module, and no combined file", written)
    walk.open_tab("Analysis runs")
    walk.follow_job(job["job_id"], "Export to VCF")
    return f"{written[0]} written by job {job['job_id']}, whose run card links its run in Dagster"


def step_cohort(walk: Walk) -> str:
    page = walk.page
    settings = walk.settings
    name = "Twins of one file"
    about = "Two uploads of the same small VCF, compared by the click-through test. Ünïcode stays."
    walk.open_app()
    walk.see(page.get_by_text("No cohort yet."), "“No cohort yet” before the first cohort")
    made = walk.click_for_response(page.get_by_role("button", name="New cohort"), "POST", rf"^/api/users/{re.escape(quote(settings.user))}/cohorts$", 201, "New cohort")
    cohort_id = str(made["cohort_id"])
    walk.see(page.locator(".banner", has_text="Cohort"), "the new cohort's view")
    walk.address_has(f"cohort={cohort_id}", f"the address to name cohort {cohort_id}")

    field_name = walk.see(page.get_by_label("Cohort name"), "the cohort's name field")
    field_name.fill(name)
    field_name.press("Enter")
    walk.see(page.locator(".field-with-note", has=page.get_by_label("Cohort name")).locator(".save-note.saved"), "“Saved” beside the name")
    walk.see(page.locator("button.cohort-card", has_text=name), "the sidebar card to take the new name")

    adder = walk.see(page.locator(".add-samples"), "an empty cohort to open on the ways to add samples")
    twin = "antku_from_cohort"
    page.get_by_label("Upload files").set_input_files(
        {"name": f"{twin}.vcf", "mimeType": "text/vcf", "buffer": settings.vcf.read_bytes()})
    walk.see(page.locator("table.members-table tr", has_text=twin), "a file uploaded in the cohort's window among its members")
    walk.see(page.locator(".add-samples .ui.positive.message", has_text=f"Added {twin} to {name}"), "the note that it joined the cohort")
    held = walk.get(f"/api/users/{quote(settings.user)}/cohorts")["cohorts"]
    members = next(c["members"] for c in held if c["cohort_id"] == cohort_id)
    check(members == [walk.sample_id(twin)], "the cohort to hold the uploaded sample", members)
    # Its column is there at once, with the progress in it, and fills by itself (Anton, 2026-12-26: "it should start
    # normalizing to show what is there with some progress indication").
    walk.see(quality_cell(walk, twin).get_by_text(re.compile("Waiting its turn|Step|Yes")), "its column in the table of samples at once")
    page.screenshot(path=str(settings.shots / "04-new-column.png"))
    walk.see(quality_cell(walk, twin).get_by_text("Yes", exact=True), "its column to say it is normalized, without a reload", 180_000)
    walk.see(page.locator(".sample-quality tbody tr", has_text="Variants read").locator("td").nth(1).get_by_text(re.compile(r"^\d")), "its values in the column")
    walk.see(page.locator("table.members-table tr", has_text=twin).get_by_role("button", name=re.compile("Remove")), "its Remove button").click()
    walk.gone(page.locator("table.members-table tr", has_text=twin), "the uploaded sample in the members table after Remove")
    for sample in ("antku_small", "antku_twin"):
        # A cohort may take samples of any folder, so the row is the one of this name in the run's own folder.
        row = adder.locator("li", has_text=sample).filter(has=page.locator(".ui.label", has_text=re.compile(rf"^\s*{re.escape(settings.user)}\s*$")))
        changed = walk.click_for_response(row.get_by_role("button", name="Add", exact=True), "PATCH",
                                          rf"/cohorts/{cohort_id}$", 200, f"adding {sample}")
        check(walk.sample_id(sample) in changed["members"], f"{sample} among the members the API answers", changed["members"])
        walk.see(page.locator("table.members-table tr", has_text=sample), f"{sample} in the members table")
    adder.get_by_role("button", name="Done").click()
    walk.gone(page.locator(".add-samples"), "the list of samples to add")

    field_about = page.get_by_label("About the cohort")
    field_about.fill(about)
    field_about.blur()
    walk.see(page.locator(".field-with-note", has=page.get_by_label("About the cohort")).locator(".save-note.saved"), "“Saved” beside the About text")

    page.reload(wait_until="networkidle")
    walk.see(page.locator(".banner", has_text=name), "the cohort's view after a reload")
    seen_name = walk.see(page.get_by_label("Cohort name"), "the name field after a reload").input_value()
    check(seen_name == name, "the name to survive a reload", seen_name)
    seen_about = page.get_by_label("About the cohort").input_value()
    check(seen_about == about, "the About text to survive a reload", seen_about)
    members = [walk.sample_id("antku_small"), walk.sample_id("antku_twin")]
    for sample in ("antku_small", "antku_twin"):
        walk.see(page.locator("table.members-table tr", has_text=sample), f"{sample} in the members table after a reload")
    rows = page.locator("table.members-table tbody tr").count()
    check(rows == 2, "two rows in the members table", rows)
    walk.see(page.locator("button.cohort-card", has_text=name).get_by_text("2 samples"), "the sidebar card to count 2 samples")

    saved = [c for c in walk.cohorts_on_disk() if c["cohort_id"] == cohort_id]
    check(len(saved) == 1, f"cohort {cohort_id} once in cohorts.json", saved)
    wanted = {"name": name, "description": about, "members": members}
    check({k: saved[0][k] for k in wanted} == wanted, "cohorts.json to hold the name, text and members", saved[0])
    served = walk.get(f"/api/users/{quote(settings.user)}/cohorts/{cohort_id}")
    check({k: served[k] for k in wanted} == wanted and served["missing"] == [] and served["not_downloaded"] == [],
          "the API to serve the same cohort, nobody missing", served)
    walk.notes.append(cohort_id)
    return f"cohort {cohort_id} made, named, given two members and an About text; all four survive a reload and are in cohorts.json"


def say_what_a_run_is_doing(walk: Walk, ended: dict[str, Any], shot: Path) -> None:
    """The words and the bar of a run's card while it goes, on this comparison's own answer held in progress.

    Not looked for in the run itself: on the small file the whole comparison took 1.7 s on the test server, and the page
    reads the runs every 3 s. That a real job writes these fields is `tests/test_comparison_versions.py`'s."""
    sample = {**ended["samples"][1], "status": "running", "step_running": "user_hf_module_annotations", "steps": [],
              "progress": {"done": 7, "total": 19, "unit": "modules", "doing": "Longevity genetics"}}
    going = {**ended, "status": "running", "finished_at": None, "output_path": None, "steps": [],
             "step": "Annotating antku_twin first", "samples": [{**ended["samples"][0], "status": "queued"}, sample]}
    runs = [going if job["job_id"] == ended["job_id"] else job for job in walk.get("/api/jobs?limit=100")]
    listing = re.compile(r"/api/jobs(\?|$)")
    refresh = walk.page.locator(".runs").get_by_role("button", name="Refresh")
    walk.page.route(listing, lambda route: route.fulfill(json=runs))
    refresh.click()
    card = walk.page.locator("li.run-card", has_text=ended["job_id"])
    walk.see(card.get_by_text("Annotating antku_twin first: 7 of 19 modules, now Longevity genetics"), "the run to say what it is doing")
    walk.see(card.locator(".progress .bar"), "the run's progress bar")
    walk.page.screenshot(path=str(shot))
    walk.page.unroute(listing)
    refresh.click()
    walk.see(card.get_by_role("link", name="Comparison in Dagster"), "the ended run's card again")


def step_compare(walk: Walk) -> str:
    page = walk.page
    settings = walk.settings
    cohort_id = walk.notes[-1]
    members = [walk.sample_id("antku_small"), walk.sample_id("antku_twin")]
    walk.open_app(f"cohort={cohort_id}")
    walk.see(page.locator(".banner", has_text="Cohort"), "the cohort's view")

    # Normalizing starts with the upload, so the menu holds only what a person has to start (Anton, 2026-12-26: "why do i
    # have selections like normalize files ... if normalization is done on upload?").
    walk.new_analysis("Compare everyone")
    offered = page.locator(".new-analysis-item b").all_inner_texts()
    check(offered == ["Choose annotation modules", "Polygenic scores for everyone", "Compare everyone"],
          "New analysis to offer the analyses alone, in the order they are worked in", offered)

    # Files that were here before are normalized by themselves, a run each, one after the other.
    left = ("antku_left_a", "antku_left_b")
    for sample in left:
        (walk.input_dir() / f"{sample}.vcf").write_bytes(settings.vcf.read_bytes())
    made = walk.api.post(f"/api/users/{quote(settings.user)}/cohorts", json={"name": "Left over", "members": [walk.sample_id(s) for s in left]})
    check(made.status_code == 201, "a cohort of two files nothing has normalized", made.text)
    walk.open_app(f"cohort={made.json()['cohort_id']}")
    for sample in left:
        walk.see(quality_cell(walk, sample).locator(".normalizing"), f"the progress of {sample} in the table, without a click")
    page.screenshot(path=str(settings.shots / "05-normalizing.png"))
    for sample in left:
        walk.see(quality_cell(walk, sample).get_by_text("Yes", exact=True), f"{sample}'s column to say it is normalized", 180_000)
    walk.open_tab("Analysis runs")
    walk.see(page.get_by_text("No run yet for these samples."), "no normalization among the analysis runs")
    check(page.locator("li.run-card").count() == 0, "no run card for a normalization", page.locator("li.run-card").count())
    check(not list((walk.output_dir() / "comparisons").glob("*.html")), "nobody compared by a normalization", "a comparison was written")
    for path in (f"/api/users/{quote(settings.user)}/cohorts/{made.json()['cohort_id']}", *(f"/api/samples/{quote(settings.user)}/{s}" for s in left)):
        gone = walk.api.delete(path)
        check(gone.status_code == 204, f"{path} removed", gone.status_code)
    walk.open_app(f"cohort={cohort_id}")

    # antku_twin has no results yet: the comparison runs what is missing itself (Anton, 2026-12-26).
    compare = walk.new_analysis("Compare everyone")
    check(compare.is_enabled(), "“Compare everyone” on although one member has no results", "disabled")
    walk.see(compare.get_by_text("antku_twin: no results yet"), "the menu item to say who is annotated first")
    started = time.monotonic()
    comparison = walk.click_for_response(compare, "POST", rf"^/api/users/{re.escape(quote(settings.user))}/comparisons$", 202, "Compare everyone")
    check(comparison["kind"] == "comparison", "a job of kind comparison", comparison["kind"])
    walk.see(page.locator("button.cohort-card .card-busy"), "the cohort's card in the sidebar to say a run is going on")
    done = walk.follow_job(comparison["job_id"], "Comparison report")
    say_what_a_run_is_doing(walk, done, settings.shots / "05-comparing.png")
    notes = {s["sample_id"]: s["note"] for s in done["samples"]}
    check(notes[members[0]] is None and "annotated first" in str(notes[members[1]]), "only antku_twin annotated first", notes)
    for sample_id in members:
        info = next(s for s in walk.get("/api/samples")["samples"] if s["sample_id"] == sample_id)
        check(info["annotated_modules"] == [settings.module], f"{sample_id} annotated by {settings.module} alone", info["annotated_modules"])
    compared = time.monotonic() - started
    # The run card opens this comparison's own Dagster run, never Dagster's front page (Anton, 2026-12-25).
    check(bool(done["run_id"]), "the comparison to be a Dagster run", done["run_id"])
    card = page.locator("li.run-card", has_text=comparison["job_id"])
    link = walk.see(card.get_by_role("link", name="Comparison in Dagster"), "the comparison's link to Dagster")
    check(str(link.get_attribute("href")).endswith(f"/runs/{done['run_id']}"), "the link to open that run", link.get_attribute("href"))
    page.screenshot(path=str(settings.shots / "05a-comparison-run.png"))

    folder = walk.output_dir() / "comparisons"
    on_disk = sorted(p.name for p in folder.glob("*.html"))
    check(len(on_disk) == 1, f"one comparison in {folder}", on_disk)
    check(Path(str(done["output_path"])).name == on_disk[0], "the job's output_path to be that file", done["output_path"])
    listed = walk.get(f"/api/users/{quote(settings.user)}/comparisons")
    check([c["name"] for c in listed] == on_disk and sorted(listed[0]["samples"]) == sorted(members),
          "GET .../comparisons to list it with both samples", listed)
    check(listed[0]["modules"] == [settings.module], f"the comparison to merge {[settings.module]}", listed[0]["modules"])

    walk.open_tab("Reports")
    walk.see(page.locator(".comparison-ready", has_text="is ready"), "the note that the comparison is ready")
    item = walk.see(page.locator(f"a.report-item[href$='/{quote(on_disk[0])}']"), "the comparison listed under Comparison reports")
    walk.see(item.get_by_text("antku_small and antku_twin"), "the comparison's entry to name both people")
    walk.see(item.get_by_text("Latest", exact=True), "the comparison marked Latest")
    walk.see(page.get_by_text(re.compile(r"1 comparison · \d+ individual reports?")), "the summary line “1 comparison · N individual reports”")
    item.click()
    frame_element = walk.see(page.locator("iframe.report-frame"), "the comparison opened inside the view")
    check(str(frame_element.get_attribute("src")).endswith("/" + quote(on_disk[0])), "the frame to show that file", frame_element.get_attribute("src"))
    frame: FrameLocator = page.frame_locator("iframe.report-frame")
    try:
        frame.locator(f"#module-{settings.module}").first.wait_for(state="attached", timeout=60_000)
    except PlaywrightTimeout:
        raise StepFailed(f"the comparison to hold the section #module-{settings.module}", "no such section in the frame") from None
    frame_text = frame.locator("body").inner_text()
    for person in ("antku_small", "antku_twin"):
        check(person in frame_text, f"the comparison to name {person}", short(frame_text, 200))
    page.screenshot(path=str(settings.shots / "05b-comparison-open.png"))
    full_screen = page.get_by_role("link", name="Full screen")
    check(str(full_screen.get_attribute("href")).endswith("/" + quote(on_disk[0])), "Full screen to link the same file", full_screen.get_attribute("href"))
    page.get_by_role("button", name="All reports").click()
    walk.gone(page.locator("iframe.report-frame"), "the comparison's frame after “All reports”")
    walk.see(page.get_by_text("Cohort reports: everyone side by side", exact=True), "the report lists again")

    # The cohort's own picker runs the chosen module on everyone.
    walk.new_analysis("Choose annotation modules").click()
    picked = walk.pick_and_run("2 samples")
    requested = sorted(s["sample_id"] or s["requested"] for s in picked["samples"])
    check(requested == sorted(members), "the cohort's run to take both members", requested)
    walk.follow_job(picked["job_id"], "Annotation")
    return (f"antku_twin annotated by the comparison itself; comparison {on_disk[0]} written in {compared:.0f} s, "
            "listed and opened in the view")


def step_family(walk: Walk) -> str:
    """The Family tab: relatedness estimated on a click, everyone against everyone in a map, a cell opening its pair.
    A VCF of a few hundred variants settles nothing, so the map must say "no answer" and why, never a number."""
    page = walk.page
    walk.open_app(f"cohort={walk.notes[-1]}")
    walk.open_tab("Family")
    cells = page.locator(".kinship-map .kinship-cell")
    walk.see(cells.first, "the map of everyone against everyone")
    check(cells.count() == 2 and page.locator(".kinship-map td.self").count() == 2, "a cell for each pair, both ways, and none for a person alone",
          (cells.count(), page.locator(".kinship-map td.self").count()))
    check([short(c.inner_text()) for c in cells.all()] == ["– not yet"] * 2, "both cells to say nothing is estimated yet",
          [short(c.inner_text()) for c in cells.all()])
    job = walk.click_for_response(page.get_by_role("button", name="Estimate the 1 pair not estimated yet"), "POST", r"/kinship$", 202, "estimating")
    check(job["kind"] == "kinship", "a job of kind kinship", job["kind"])
    walk.see(cells.filter(has_text="no answer").first, "the map to be filled without a reload", 180_000)
    cells.first.click()
    detail = walk.see(page.locator(".kinship-detail"), "the pair opened by a click on its cell")
    pair = walk.get(f"/api/users/{quote(walk.settings.user)}/cohorts/{walk.notes[-1]}/kinship")["pairs"][0]
    check(pair["status"] == "not_assessed" and pair["reason"] in detail.inner_text(), "the reason no estimate was given", detail.inner_text())
    page.screenshot(path=str(walk.settings.shots / "05c-family.png"))
    page.get_by_text("Every pair as a list").click()
    walk.see(page.locator(".kinship-table tbody tr"), "the same pair in the list")
    walk.open_tab("Analysis runs")
    walk.see(page.locator("li.run-card", has_text=job["job_id"]), "the estimate among the analysis runs")
    return "relatedness estimated for the one pair, shown in the map with its reason and in the list"


def step_remove(walk: Walk) -> str:
    page = walk.page
    settings = walk.settings
    cohort_id = walk.notes[-1]
    walk.open_app(f"cohort={cohort_id}")
    row = walk.see(page.locator("table.members-table tr", has_text="antku_twin"), "antku_twin's row in the members table")
    changed = walk.click_for_response(row.get_by_role("button", name="Remove from cohort"), "PATCH", rf"/cohorts/{cohort_id}$", 200,
                                      "Remove from cohort")
    check(changed["members"] == [walk.sample_id("antku_small")], "the API to answer one member left", changed["members"])
    walk.see(page.locator(".undo-strip", has_text="Removed antku_twin from the cohort."), "the note that antku_twin was removed, with Undo")
    walk.gone(page.locator("table.members-table tr", has_text="antku_twin"), "antku_twin's row")
    on_disk = next(c for c in walk.cohorts_on_disk() if c["cohort_id"] == cohort_id)
    check(on_disk["members"] == [walk.sample_id("antku_small")], "cohorts.json to hold one member", on_disk["members"])

    asked = len(walk.dialogs)
    walk.click_for_response(page.get_by_role("button", name="Delete cohort"), "DELETE", rf"/cohorts/{cohort_id}$", 204, "Delete cohort")
    check(len(walk.dialogs) == asked + 1 and "Delete this cohort?" in walk.dialogs[-1], "Delete cohort to ask first", walk.dialogs[asked:])
    walk.see(page.get_by_text("No cohort yet."), "“No cohort yet” after the delete")
    walk.see(page.get_by_role("heading", name="Just-DNA-Lite"), "the start page once the open cohort is deleted")
    check("cohort=" not in page.url, "the address to drop the deleted cohort", page.url)
    left = [c["cohort_id"] for c in walk.cohorts_on_disk()]
    check(cohort_id not in left, f"cohort {cohort_id} gone from cohorts.json", left)
    gone = walk.api.get(f"/api/users/{quote(settings.user)}/cohorts/{cohort_id}")
    check(gone.status_code == 404, "the API to answer 404 for the deleted cohort", gone.status_code)
    comparisons = sorted(p.name for p in (walk.output_dir() / "comparisons").glob("*.html"))
    check(len(comparisons) == 1, "the comparison report to stay, as the dialog says", comparisons)

    page.get_by_role("button", name="Sample editor").click()
    walk.see(page.locator("button.sample-select", has_text="antku_twin"), "antku_twin in the Sample editor")
    asked = len(walk.dialogs)
    walk.click_for_response(page.get_by_role("button", name="Remove antku_twin from this machine"), "DELETE",
                            rf"^/api/samples/{re.escape(quote(settings.user))}/antku_twin$", 204, "removing the sample")
    check(len(walk.dialogs) == asked + 1 and "Remove antku_twin" in walk.dialogs[-1], "the removal to ask first", walk.dialogs[asked:])
    walk.see(page.locator(".ui.positive.message", has_text=f"Removed antku_twin from {settings.user}"), "the note that antku_twin was removed")
    walk.gone(page.locator("button.sample-select", has_text="antku_twin"), "antku_twin's row in the Sample editor")
    check(not (walk.input_dir() / "antku_twin.vcf").exists(), "antku_twin.vcf gone from the input folder", "it is still there")
    check((walk.input_dir() / "antku_small.vcf").is_file(), "antku_small.vcf untouched", "it is gone")
    kept = sorted(p.name for p in (walk.output_dir() / "antku_twin" / "reports").glob("*.html"))
    check(len(kept) >= 1, "antku_twin's reports to stay, as the dialog says", kept)
    listed = [s["sample_id"] for s in walk.get("/api/samples")["samples"]]
    check(walk.sample_id("antku_twin") not in listed and walk.sample_id("antku_small") in listed, "the API to list antku_small only", listed)
    return "a member removed, the cohort deleted and a sample removed, each after its dialog, each on disk"


# ---- the crawl of the read-only pages ----------------------------------------------------------------------------

CONTROLS_JS = """() => {
  const seen = new Set();
  const out = [];
  for (const e of document.querySelectorAll('a[href], button, summary, select, input:not([type=hidden])')) {
    const box = e.getBoundingClientRect();
    if (e.offsetParent === null || box.width === 0 || box.height === 0) continue;
    const text = (e.innerText || e.getAttribute('aria-label') || e.getAttribute('title') || e.getAttribute('placeholder') || '')
      .trim().replace(/\\s+/g, ' ').slice(0, 80);
    const c = {tag: e.tagName, text, href: e.getAttribute('href'), type: e.getAttribute('type'), disabled: !!e.disabled,
               options: e.tagName === 'SELECT' ? [...e.options].map(o => o.value) : null, value: e.value ?? null};
    const key = JSON.stringify([c.tag, c.text, c.href]);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(c);
  }
  return out;
}"""

MARK_JS = """(c) => {
  for (const e of document.querySelectorAll(c.tag.toLowerCase())) {
    const text = (e.innerText || e.getAttribute('aria-label') || e.getAttribute('title') || e.getAttribute('placeholder') || '')
      .trim().replace(/\\s+/g, ' ').slice(0, 80);
    if (text === c.text && e.getAttribute('href') === c.href && e.offsetParent !== null) {
      e.setAttribute('data-click-through', 'target');
      return true;
    }
  }
  return false;
}"""

STATE_JS = """() => JSON.stringify([location.href, document.body.innerText, document.querySelectorAll('*').length,
  [...document.querySelectorAll('details')].map(d => d.open), Math.round(window.scrollY),
  [...document.querySelectorAll('input, select, textarea')].map(e => e.value), document.activeElement?.tagName])"""


def crawl(walk: Walk, path: str, ready: Locator, ready_words: str) -> tuple[int, list[str], list[str]]:
    """Click every visible control of the page at *path* that does not write, each from a fresh load, and return how
    many did something, which did nothing, and which were left alone with the reason."""
    page = walk.page
    base = walk.settings.base

    def load() -> None:
        open_page(page, f"{base}{path}")
        walk.see(ready, ready_words)

    load()
    controls: list[dict[str, Any]] = list(page.evaluate(CONTROLS_JS))
    check(len(controls) > 0, f"controls on {path}", "none")
    worked = 0
    dead: list[str] = []
    left: list[str] = []
    for control in controls:
        label = f"{control['tag'].lower()} “{control['text'] or control['href'] or control['type']}”"
        href = control["href"] or ""
        if control["disabled"]:
            left.append(f"{label}: disabled")
            continue
        if control["tag"] == "BUTTON" and WRITE_CONTROL.search(control["text"]):
            left.append(f"{label}: a write")
            continue
        if re.match(r"^(https?:)?//", href) and not href.startswith(base):
            check(urlparse(href).netloc != "", f"{label} to be a whole outside address", href)
            left.append(f"{label}: an outside link, not followed ({href})")
            continue
        load()
        check(bool(page.evaluate(MARK_JS, control)), f"{label} on {path} again after a reload", "not found")
        target = page.locator("[data-click-through='target']")
        requests: list[str] = []

        def note(request: Any, into: list[str] = requests) -> None:
            into.append(request.url)

        before = page.evaluate(STATE_JS)
        pages_before = len(walk.context.pages)
        walk.context.on("request", note)
        if control["tag"] == "SELECT":
            others = [value for value in control["options"] if value != control["value"]]
            if not others:
                walk.context.remove_listener("request", note)
                left.append(f"{label}: one choice only")
                continue
            target.select_option(others[0])
        elif control["tag"] == "INPUT" and control["type"] not in ("checkbox", "radio", "submit", "button", "file"):
            target.fill("celiac")
        else:
            target.click()
        page.wait_for_timeout(SETTLE_MS)
        walk.context.remove_listener("request", note)
        extra = walk.context.pages[pages_before:]
        after = page.evaluate(STATE_JS) if not page.is_closed() else ""
        for opened in extra:
            opened.close()
        if after != before or requests or extra:
            worked += 1
        else:
            dead.append(label)
    return worked, dead, left


def step_other_species(walk: Walk) -> str:
    """A sample said to be a dog loses what the app cannot do for a dog, and gets it back as a human."""
    page = walk.page
    sample = "antku_small"
    details = rf"/api/samples/{quote(walk.settings.user)}/{sample}/details$"

    def set_species(text: str) -> dict:
        walk.open_app("page=samples")
        row = walk.see(page.locator("li.sample-card", has_text=sample).first, f"{sample} in the Sample editor")
        row.get_by_role("button", name="Details").click()
        # Exact: the species icon in the row's head has a label of its own that holds the word.
        field = walk.see(row.get_by_label("Species", exact=True), "the Species field")
        offered = row.locator("datalist[id$='species-options'] option").evaluate_all("o => o.map(x => x.value)")
        known = [s["scientific_name"] for s in walk.get("/api/species")]
        check(offered == [*known, "Other"], "the Species field to offer the server's species and Other", offered)
        field.fill(text)
        return walk.click_for_response(row.get_by_role("button", name="Save details"), "PATCH", details, 200, "Save details")

    saved = set_species("Canis lupus familiaris")
    check(saved["species"] == "Canis lupus familiaris", "the saved species to be the dog", saved.get("species"))
    listed = next(s for s in walk.get("/api/samples")["samples"] if s["sample_id"] == walk.sample_id(sample))
    check(listed["species_status"] == "recognised" and not listed["capabilities"]["prs"], "the API to list a dog without scores", listed)
    walk.see(page.locator(".species-note", has_text="no analysis exists for dog genomes yet"), "the note under Species")
    walk.open_app(f"sample={quote(walk.sample_id(sample), safe='')}")
    walk.see(page.locator(".banner", has_text=f"Results for {sample}"), f"the view of {sample}")
    walk.see(page.get_by_text("No analysis for Canis lupus familiaris yet"), "the notice that a dog has no analysis")
    walk.gone(page.get_by_role("tab", name="Polygenic scores"), "the Polygenic scores tab")
    walk.gone(page.get_by_role("button", name="New analysis"), "the New analysis button")
    for name in ("Files", "Analysis runs", "Reports"):
        walk.see(page.get_by_role("tab", name=name), f"the {name} tab").click()
    page.screenshot(path=str(walk.settings.shots / "06c-dog-sample.png"))

    # A cohort of the dog alone: every New analysis item stays, turned off, saying it is the species.
    made = walk.api.post(f"/api/users/{quote(walk.settings.user)}/cohorts",
                         json={"name": "Dog alone", "members": [walk.sample_id(sample)]})
    check(made.status_code == 201, "POST .../cohorts to answer 201 for the dog's cohort", f"{made.status_code} {short(made.text)}")
    cohort_id = made.json()["cohort_id"]
    walk.open_app(f"cohort={cohort_id}")
    for item in ("Polygenic scores for everyone", "Choose annotation modules"):
        entry = walk.new_analysis(item)
        check(entry.is_disabled(), f"“{item}” turned off for a cohort of a dog", "it can be clicked")
        check("species of" in entry.inner_text() and "Canis lupus familiaris" in entry.inner_text(),
              f"“{item}” to name the species as the reason", short(entry.inner_text()))
        page.keyboard.press("Escape")
        walk.open_app(f"cohort={cohort_id}")
    page.screenshot(path=str(walk.settings.shots / "06c-dog-cohort.png"))
    gone = walk.api.delete(f"/api/users/{quote(walk.settings.user)}/cohorts/{cohort_id}")
    check(gone.status_code == 204, "the dog's cohort deleted", gone.status_code)

    saved = set_species("Homo sapiens")
    check(saved["species"] == "Homo sapiens", "the saved species to be human again", saved.get("species"))
    walk.open_app(f"sample={quote(walk.sample_id(sample), safe='')}")
    walk.see(page.get_by_role("tab", name="Polygenic scores"), "the Polygenic scores tab, back").click()
    walk.see(page.get_by_role("button", name="New analysis"), "the New analysis button, back")

    open_page(page, f"{walk.settings.base}/catalog/?species=canis_lupus_familiaris")
    walk.see(page.get_by_text("No module on this machine is for dog genomes."), "no module on this machine for a dog")
    choice = walk.see(page.get_by_label("Species the modules are for"), "the species choice of the Catalog")
    check(choice.input_value() == "canis_lupus_familiaris", "the address to choose the dog", choice.input_value())
    genome = walk.see(page.get_by_label("Reference genome of the modules"), "the reference genome choice of the Catalog")
    offered = genome.locator("option").all_inner_texts()
    dog = next(s for s in walk.get("/api/species") if s["id"] == "canis_lupus_familiaris")
    check(offered == ["every one", *dog["assemblies"]], "the dog's reference genomes offered", offered)
    genome.select_option("CanFam3.1")
    check("assembly=CanFam3.1" in page.url, "the address to follow the reference genome", page.url)
    choice.select_option("homo_sapiens")
    walk.see(page.locator(".installed-list li .module-for", has_text="Human · GRCh38").first, "this machine's modules for human")
    check("species=" not in page.url and "assembly=" not in page.url, "human, the default, to need no address", page.url)
    open_page(page, f"{walk.settings.base}/catalog/")
    check(choice.input_value() == "homo_sapiens", "the Catalog to open on human", choice.input_value())
    return "a dog sample shows no scores tab and no New analysis, a human one both; the Catalog opens on human and narrows by species and reference genome"


def step_catalog(walk: Walk) -> str:
    page = walk.page
    open_page(page, f"{walk.settings.base}/catalog/")
    banner = page.locator(".banner", has_text="Module Catalog")
    walk.see(banner, "the Module Catalog's banner")
    on_machine = walk.get("/api/modules")
    walk.see(page.locator("ul.installed-list li"), "the modules on this machine in the left panel")
    shown = page.locator("ul.installed-list li .installed-name").all_inner_texts()
    check(sorted(shown) == sorted(m["title"] or m["name"] for m in on_machine), "the left panel to list the modules the API discovers", shown)
    count = page.locator(".list-heading", has_text="On this machine").locator(".label").inner_text().strip()
    check(count == str(len(on_machine)), f"the panel's count to be {len(on_machine)}", count)

    page.wait_for_function("() => !document.body.innerText.includes('Reading the store')", timeout=60_000)
    # What the store answered this page is read from the page, never from an earlier visit: `store_unreachable`
    # stays set after one 502 (the start page's visit to the Catalog), while the store may answer this time. That
    # failed the step once on GitHub (the lead, 2026-12-23). The store's own timing decides only which branch runs.
    refused = page.locator(".ui.negative.message", has_text="The store could not be read")
    cards = page.locator(".store-card")
    try:
        refused.or_(cards).first.wait_for(state="visible", timeout=STORE_TIMEOUT_MS)
    except PlaywrightTimeout:
        raise StepFailed(f"the store's cards, or the page saying the store could not be read, within {STORE_TIMEOUT_MS // 1000} s",
                         short(page.locator(".main-area").first.inner_text(), 200)) from None
    if refused.is_visible():
        check(walk.store_unreachable, "a 502 from /api/store/ behind the page's “The store could not be read”", "no such answer was seen")
        store_words = "the store was unreachable (502), which the page said"
    else:
        # The page opens on the modules for people (`?species=all` shows every one), so it is held to those alone. Asked for
        # every module, this step failed on the day the store got its first cat module.
        store = walk.get("/api/store/modules?q=&page=1&per_page=50&species=homo_sapiens")
        check(cards.count() == len(store["items"]), f"a card for each of the store's {len(store['items'])} human modules on the page", cards.count())
        total = banner.locator("strong").inner_text().strip()
        check(total == str(store["total"]), f"the banner to count the store's {store['total']} human modules", total)
        search = page.get_by_label("Search the store")
        search.fill("zzzz-no-such-module")
        # The search waits on the store's own answer, as long as the first listing may take, and the page is then held to
        # what that answer says. The empty state is found by its opening words and the query, never by its whole
        # sentence: the Show, Namespace and Order choices (899c17a) reworded it, and the old sentence failed the step
        # whenever the store answered (the lead, 2026-12-24, on 41688ae).
        with page.expect_response(lambda r: "/api/store/modules" in r.url and "zzzz-no-such-module" in r.url, timeout=STORE_TIMEOUT_MS) as caught:
            page.get_by_role("button", name="Search").click()
        check(caught.value.status == 200, "the store search to answer 200", caught.value.status)
        answer = caught.value.json()
        check(answer["items"] == [], "the store to find no module for “zzzz-no-such-module”", [m.get("name") for m in answer["items"]])
        empty = page.locator(".catalog-body p.muted", has_text="No module in this store").filter(has_text="“zzzz-no-such-module”")
        walk.see(empty, "the empty search result, naming the search")
        check(cards.count() == 0, "no store card under an empty search result", cards.count())
        store_words = f"{store['total']} store modules shown as cards; a search with no match says so"
        open_page(page, f"{walk.settings.base}/catalog/")
        walk.see(cards, "the store's cards")
        page.wait_for_timeout(SETTLE_MS)
        broken = page.evaluate("[...document.querySelectorAll('.store-card img')].filter(i => i.complete && i.naturalWidth === 0).map(i => i.src)")
        check(broken == [], "no broken picture on a store card (a picture that fails gives way to the module's icon)", broken)
        if walk.logos_failed:
            store_words += f"; the store's server failed {len(walk.logos_failed)} logo requests, each card then showing its icon"

    worked, dead, left = crawl(walk, "/catalog/", banner, "the Module Catalog's banner")
    check(not dead, "every control of the Module Catalog that is not a write to do something", f"nothing happened on: {'; '.join(dead)}")
    kinds = sorted({entry.rsplit(": ", 1)[1].split(" (")[0].split(",")[0] for entry in left})
    return f"{store_words}; {worked} controls clicked, each did something; {len(left)} left alone ({', '.join(kinds)})"


def step_faq(walk: Walk) -> str:
    page = walk.page
    open_page(page, f"{walk.settings.base}/faq/")
    heading = page.get_by_role("heading", name="Frequently Asked Questions")
    walk.see(heading, "the FAQ's heading")
    contents = page.get_by_role("navigation", name="Contents").get_by_role("link")
    check(contents.count() >= 3, "a contents list of at least three sections", contents.count())
    for href in [str(link.get_attribute("href")) for link in contents.all()]:
        check(href.startswith("#") and page.locator(f"[id='{href[1:]}']").count() == 1, f"the contents link {href} to point at one heading", "no such id")
    check(len(page.locator("article.faq-body").inner_text()) > 2_000, "the FAQ's text on the page", "under 2,000 characters")
    local_md = page.locator("article.faq-body a[href$='.md']:not([href^='http'])").count()
    check(local_md == 0, "no link to a .md file this page has no copy of (the page rewrites them to GitHub)", local_md)

    worked, dead, left = crawl(walk, "/faq/", heading, "the FAQ's heading")
    check(not dead, "every control of the FAQ to do something", f"nothing happened on: {'; '.join(dead)}")
    return f"{contents.count()} contents links each point at a heading; {worked} controls clicked, each did something; {len(left)} outside links not followed"


STEPS: tuple[tuple[str, Callable[[Walk], str], tuple[str, ...]], ...] = (
    ("01-start-page", step_start_page, ()),
    ("02-upload", step_upload, ()),
    ("02b-new-files", step_new_files, ("02-upload",)),
    ("02f-conversion-data", step_conversion_data, ("02-upload",)),
    ("03-annotate-sample", step_annotate_sample, ("02-upload",)),
    ("03e-stop-and-run-again", step_stop_and_run_again, ("03-annotate-sample",)),
    ("03f-export-vcf", step_export_vcf, ("03-annotate-sample",)),
    ("04-cohort", step_cohort, ("02-upload",)),
    ("05-compare", step_compare, ("03-annotate-sample", "04-cohort")),
    ("05c-family", step_family, ("04-cohort",)),
    ("06-remove", step_remove, ("05-compare",)),
    ("06c-other-species", step_other_species, ("02-upload",)),
    ("07a-module-catalog", step_catalog, ()),
    ("07b-faq", step_faq, ()),
)


def server_answers(base: str) -> bool:
    try:
        return httpx.get(f"{base}/api/status", timeout=10, trust_env=False).status_code == 200
    except httpx.HTTPError:
        return False


def run_steps(walk: Walk, only: list[str]) -> int:
    failed: set[str] = set()
    defective = False
    for name, step, needs in STEPS:
        if only and name not in only:
            continue
        blocked = [need for need in needs if need in failed]
        if blocked:
            failed.add(name)
            print(f"FAIL {name}: not run, it needs {', '.join(blocked)}", flush=True)
            continue
        started = time.monotonic()
        try:
            words = step(walk)
            walk.page.wait_for_timeout(300)
            walk.raise_problems()
            walk.page.screenshot(path=str(walk.settings.shots / f"{name}.png"), full_page=True)
            if walk.findings:
                # The step reached its end past each defect, so the steps that need it still run.
                defective = True
                print(f"FAIL {name} ({time.monotonic() - started:.0f} s): {' ;; '.join(walk.findings)} [the step went on: {words}]", flush=True)
                walk.findings.clear()
            else:
                print(f"PASS {name} ({time.monotonic() - started:.0f} s): {words}", flush=True)
        except (StepFailed, PlaywrightError) as problem:
            failed.add(name)
            trouble = "; ".join(walk.problems)
            walk.problems.clear()
            said = f"expected {problem.expected}; seen {problem.seen}" if isinstance(problem, StepFailed) else f"the browser raised {short(str(problem), 600)}"
            earlier = "".join(f" ;; {finding}" for finding in walk.findings)
            walk.findings.clear()
            print(f"FAIL {name} ({time.monotonic() - started:.0f} s): {said}{earlier}{'; also: ' + trouble if trouble else ''}", flush=True)
            walk.page.screenshot(path=str(walk.settings.shots / f"{name}-FAILED.png"), full_page=True)
    return EXIT_FAILED if failed or defective else EXIT_OK


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", required=True, help="a running API serving the UI, e.g. http://127.0.0.1:3007")
    parser.add_argument("--data", required=True, type=Path, help="the installation's root (input/, output/, interim/)")
    parser.add_argument("--vcf", required=True, type=Path, help="the VCF to upload")
    parser.add_argument("--shots", required=True, type=Path, help="where one PNG per step is written")
    parser.add_argument("--chromium", type=Path, default=None, help="a Chromium to drive (default: Playwright's own)")
    parser.add_argument("--proxy", default=None, help="a proxy for the CDN (127.0.0.1 and localhost bypass it)")
    parser.add_argument("--module", required=True, help="the module the run ticks in the picker")
    parser.add_argument("--other-module", default=None, help="a module left unticked, which the report must not show")
    parser.add_argument("--user", default="local", help="the folder the run works in (a fresh installation's is local)")
    parser.add_argument("--run-timeout", type=float, default=900.0, help="seconds one analysis run may take")
    parser.add_argument("--only", action="append", default=[], help="run this step only (repeatable)")
    args = parser.parse_args()

    settings = Settings(base=args.base.rstrip("/"), data=args.data.resolve(), vcf=args.vcf.resolve(), shots=args.shots.resolve(),
                        user=args.user, module=args.module, other_module=args.other_module, run_timeout=args.run_timeout)
    if not server_answers(settings.base):
        print(f"NOT ASSESSED: {settings.base}/api/status did not answer 200.", flush=True)
        return EXIT_NOT_ASSESSED
    if args.chromium is not None and not args.chromium.is_file():
        print(f"NOT ASSESSED: no Chromium at {args.chromium}.", flush=True)
        return EXIT_NOT_ASSESSED
    settings.shots.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        launch: dict[str, Any] = {"args": ["--no-sandbox"]}
        if args.chromium is not None:
            launch["executable_path"] = str(args.chromium)
        if args.proxy:
            launch["proxy"] = {"server": args.proxy, "bypass": "127.0.0.1,localhost"}
        try:
            browser = playwright.chromium.launch(**launch)
        except PlaywrightError as problem:
            print(f"NOT ASSESSED: Chromium did not start: {short(str(problem), 300)}", flush=True)
            return EXIT_NOT_ASSESSED
        context = browser.new_context(viewport={"width": 1600, "height": 1000})
        with httpx.Client(base_url=settings.base, timeout=60, trust_env=False) as api:
            walk = Walk(settings=settings, context=context, page=context.new_page(), api=api)
            walk.watch()
            code = run_steps(walk, args.only)
        browser.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
