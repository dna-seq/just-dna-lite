"""The check before a commit is named for the public demo (desk #881): does it still show everything the site holds,
let a visitor change nothing, and stay quick while a visitor goes through it?

    uv run python scripts/ui_bench/live_check.py TREE --site DIR [--cpus 4] [--max-ping 8] [--json FILE]

TREE is a worktree of the commit to name, with its own `.venv`. DIR is a copy of the site's data: `output/public/`
(each genome's folder, the saved scores and reports in it), `output/registered_modules/`, `input/users/public/` (or `input/public/`), and `interim/`
and `dagster/` where the site's are at hand. The check works on a copy of DIR's public folders alone, so neither DIR nor
anybody else's genome in it is touched or shown. It starts `serve --immutable` from TREE on the first `--cpus` cores and
asks:

1. **What the site holds is still there.** Every genome whose file is in the folder is listed; every report on disk is
   listed and opens; every saved score that may be shown (`prs_files.readable_rows`) is served with the percentile the
   file holds; every comparison on disk is listed and opens. An upgrade once hid 354 saved scores for 20 minutes.
2. **A visitor changes nothing.** Every route that writes, read from the server's own description of itself, answers 403.
3. **The page.** In headless Chromium: each genome and its scores, then the example cohort's reports, while the demo
   prepares itself on the same cores. A step whose slowest `/api/status` answer took over `--max-ping` fails.
4. **The demo's own work.** It compares the example cohort at its start, since no visitor may: the comparison is waited
   for, then opened on the page.

Exit 0: all of it passed; 1: one failed; 4: not assessed (no Chromium, the server never started, or DIR holds nothing to
compare, such as no saved scores). Only a 0 clears a commit for the site.
"""

import asyncio
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional
from urllib.parse import quote

import psutil
import typer
from just_dna_pipelines.prs_files import PRS_CHECKPOINT_FILENAME, readable_rows
from pydantic import BaseModel

from bench import (EXIT_CODES, BenchResult, Step, StepKind, Verdict, bench_workdir, drive, free_port, ping_url_for,
                   report as report_page, serve_tree, stop_group, wait_for_ping)

PUBLIC = "public"
MODULES = "registered_modules"
#: Good builds of the old page read 0.5 to 2.7 s on 4 cores, the one that froze the demo 25 to 85 s (2026-12-20).
DEFAULT_MAX_PING_SEC = 8.0
#: Two percentiles are the same when they agree to what the page shows.
SAME_PERCENTILE = 0.05
WRITES = ("post", "put", "patch", "delete")


class Check(BaseModel):
    name: str
    verdict: Verdict
    detail: str


class LiveCheckResult(BaseModel):
    verdict: Verdict
    checks: list[Check]
    pages: list[BenchResult] = []


class Held(BaseModel):
    """What the site's folder holds for one genome."""

    sample: str
    reports: list[str]
    saved: dict[str, Optional[float]]
    left_out: int


def ask(url: str, method: str = "GET", timeout: float = 120.0) -> tuple[int, bytes]:
    """The status and body; an answer of 400 or more is an answer, and no answer is status 0 with the reason."""
    # The API serves a comparison's address as its file is named, spaces included; a browser escapes them by itself.
    request = urllib.request.Request(quote(url, safe=":/?&=%"), method=method.upper(), data=None if method.upper() == "GET" else b"{}",
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            return answer.status, answer.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
        return 0, str(error).encode()


def percentile_of(row: dict[str, Any]) -> Optional[float]:
    """A saved row's percentile: the old interface saved it as text, empty for none."""
    try:
        return float(row.get("percentile"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def held_by(folder: Path) -> Held:
    path = folder / PRS_CHECKPOINT_FILENAME
    # A row naming a `sample` is of somebody it was compared with then, never this genome's own.
    rows = [r for r in json.loads(path.read_text(encoding="utf-8")) if not str(r.get("sample") or "")] if path.is_file() else []
    shown = readable_rows(rows)
    return Held(sample=folder.name, reports=sorted(p.name for p in (folder / "reports").glob("*.html")),
                saved={str(r["pgs_id"]).strip().upper(): percentile_of(r) for r in shown}, left_out=len(rows) - len(shown))


def copy_site(site: Path, workdir: Path) -> tuple[Path, Path]:
    """A fresh copy of the site's public folders under WORKDIR: (data folder, Dagster home). Genome files are linked,
    since the app only reads them; everything beside a parquet is copied, since the app writes there."""
    outputs = site / "output" / PUBLIC
    inputs = next((d for d in (site / "input" / "users" / PUBLIC, site / "input" / PUBLIC) if d.is_dir()), None)
    if not outputs.is_dir() or inputs is None:
        raise typer.BadParameter(f"{site} holds no output/{PUBLIC} or no input/users/{PUBLIC}")
    data, dagster = workdir / "data", workdir / "dagster"
    for old in (data, dagster):
        if old.exists():
            shutil.rmtree(old)
    shutil.copytree(outputs, data / "output" / PUBLIC)
    if (site / "output" / MODULES).is_dir():
        shutil.copytree(site / "output" / MODULES, data / "output" / MODULES)
    target = data / "input" / "users" / PUBLIC
    target.mkdir(parents=True)
    for path in (p for p in inputs.iterdir() if p.is_file()):
        try:
            os.link(path.resolve(), target / path.name)
        except OSError:
            shutil.copy2(path, target / path.name)
    if (site / "interim").is_dir():
        shutil.copytree(site / "interim", data / "interim", ignore=shutil.ignore_patterns("dagster", "table_sort_cache"))
    if (site / "dagster").is_dir():
        shutil.copytree(site / "dagster", dagster)
    return data, dagster


def judged(name: str, problems: list[str], good: str, asked: int) -> Check:
    if problems:
        more = f" and {len(problems) - 5} more" if len(problems) > 5 else ""
        return Check(name=name, verdict=Verdict.failed, detail="; ".join(problems[:5]) + more)
    if not asked:
        return Check(name=name, verdict=Verdict.not_assessed, detail="the folder holds none, so nothing was compared")
    return Check(name=name, verdict=Verdict.passed, detail=good)


def check_genomes(base: str, inputs: Path) -> tuple[Check, list[str]]:
    status, body = ask(f"{base}/api/samples")
    listed = {s["sample_id"]: s for s in json.loads(body)["samples"]} if status == 200 else {}
    files = [p.name for p in inputs.iterdir() if p.name.endswith((".vcf", ".vcf.gz"))]
    wanted = [f"{PUBLIC}/{name.removesuffix('.gz').removesuffix('.vcf')}" for name in files]
    problems = [f"/api/samples answered {status}"] if status != 200 else [f"{s} is not listed" for s in wanted if s not in listed]
    problems += [f"{s} is listed and is nobody's public genome" for s in listed if not s.startswith(f"{PUBLIC}/")]
    problems += [f"{s} reads as not prepared" for s in wanted if s in listed and not listed[s].get("normalized")]
    return judged("genomes", problems, f"{len(wanted)} listed and prepared", len(wanted)), [s for s in wanted if s in listed]


def check_reports(base: str, held: list[Held]) -> Check:
    problems: list[str] = []
    for genome in held:
        status, body = ask(f"{base}/api/samples/{PUBLIC}/{quote(genome.sample)}/reports")
        listed = {r["name"]: r["url"] for r in json.loads(body)} if status == 200 else {}
        for name in genome.reports:
            if name not in listed:
                problems.append(f"{genome.sample}: {name} is not listed")
                continue
            status, page = ask(base + listed[name])
            if status != 200 or b"</html>" not in page[-200:]:
                problems.append(f"{genome.sample}: {name} answered {status}, {len(page)} bytes")
    count = sum(len(g.reports) for g in held)
    return judged("reports", problems, f"all {count} listed and open", count)


def check_saved_scores(base: str, held: list[Held]) -> Check:
    problems: list[str] = []
    for genome in (g for g in held if g.saved):
        sample = f"{PUBLIC}/{genome.sample}"
        status, body = ask(f"{base}/api/samples/{PUBLIC}/{quote(genome.sample)}/prs")
        if status != 200:
            problems.append(f"{genome.sample}: the scores answered {status}")
            continue
        served = {s["pgs_id"]: s["results"].get(sample) for s in json.loads(body)["scores"]}
        lost = [pgs for pgs in genome.saved if not served.get(pgs)]
        if lost:
            problems.append(f"{genome.sample}: {len(lost)} of {len(genome.saved)} saved scores are not shown ({', '.join(lost[:3])})")
        for pgs, was in genome.saved.items():
            cell = served.get(pgs)
            # A score computed again by a job is that job's; only the saved one has to read as it was saved.
            if not cell or cell["source"] != "prs_tab":
                continue
            now = cell["percentile"]
            if (was is None) != (now is None) or (was is not None and abs(was - now) > SAME_PERCENTILE):
                problems.append(f"{genome.sample}: {pgs} was saved at percentile {was} and is served at {now}")
    count, left_out = sum(len(g.saved) for g in held), sum(g.left_out for g in held)
    aside = f"; {left_out} an older just-prs computed wrongly are left out" if left_out else ""
    return judged("saved scores", problems, f"all {count} shown with their percentiles{aside}", count)


def check_comparisons(base: str, folder: Path) -> Check:
    wanted = sorted(p.name for p in folder.glob("*.html"))
    status, body = ask(f"{base}/api/users/{PUBLIC}/comparisons")
    listed = {c["name"]: c["url"] for c in json.loads(body)} if status == 200 else {}
    problems = [f"{name} is not listed" for name in wanted if name not in listed]
    for name in (n for n in wanted if n in listed):
        status, page = ask(base + listed[name])
        if status != 200 or b"</html>" not in page[-200:]:
            problems.append(f"{name} answered {status}, {len(page)} bytes")
    # A site that never wrote one has nothing to lose; the page's steps open the example cohort all the same.
    good = f"all {len(wanted)} listed and open" if wanted else "the site holds none yet"
    return judged("comparisons", problems, good, len(wanted) or 1)


def check_nothing_can_be_changed(base: str, read_only: frozenset[str]) -> Check:
    """Every writing route of the server's own OpenAPI answers 403 to an empty request. READ_ONLY are the operations
    that change nothing though they are posted to."""
    status, body = ask(f"{base}/openapi.json")
    paths = json.loads(body)["paths"] if status == 200 else {}
    problems, asked = [], 0
    for path, methods in paths.items():
        for method in (m for m in methods if m in WRITES):
            if methods[method].get("operationId") in read_only:
                continue
            asked += 1
            url = path.replace("{user}", PUBLIC)
            while "{" in url:
                url = url[:url.index("{")] + "none" + url[url.index("}") + 1:]
            answered, _ = ask(base + url, method)
            if answered != 403:
                problems.append(f"{method.upper()} {path} answered {answered}")
    return judged("a visitor changes nothing", problems, f"{asked} writing routes refuse", asked)


def check_cores(pid: int, cpus: int) -> Check:
    """The launcher and everything it started (each in a process group of its own) run on CPUS cores: a run on more
    says nothing about the site."""
    launcher = psutil.Process(pid)
    cores: set[int] = set()
    count = 0
    for process in (launcher, *launcher.children(recursive=True)):
        try:
            cores |= set(process.cpu_affinity())
            count += 1
        except psutil.Error:
            continue
    held = count > 1 and len(cores) <= cpus
    return Check(name="cores", verdict=Verdict.passed if held else Verdict.not_assessed,
                 detail=f"{count} processes of the server on {len(cores)} cores, asked for {cpus}")


def first_trait(base: str, sample_id: str) -> str:
    """A trait the genome's scores are served under: text its Polygenic scores tab shows only once it has them."""
    status, body = ask(f"{base}/api/samples/{quote(sample_id)}/prs")
    traits = json.loads(body)["traits"] if status == 200 else []
    return str(traits[0]["label"]) if traits else ""


def visitor_steps(genomes: list[tuple[str, str]], cohort: str) -> list[Step]:
    """Each genome (its name, a trait it has scores for), then the example cohort's tabs."""
    steps: list[Step] = []
    for name, trait in genomes:
        steps += [Step.parse("click:Sample editor"), Step.parse(f"until:{name}:60"), Step.parse(f"click:{name}"),
                  Step.parse("until:Analysis runs:60"), Step.parse("click:Polygenic scores"),
                  Step(kind=StepKind.until, arg=trait or "By trait", limit=120)]
    if cohort:
        steps += [Step.parse(f"click:{cohort}"), Step.parse("until:About cohort:60"), Step.parse("click:Reports"),
                  Step.parse("until:Individual reports:60")]
    return steps


def comparison_steps(cohort: str) -> list[Step]:
    return [Step.parse(f"click:{cohort}"), Step.parse("click:Reports"), Step.parse("until:Open comparison:60"),
            Step.parse("click:Open comparison"), Step.parse("until:All reports:60")]


def check_prepares_itself(base: str, interim: Path, wanted: set[str], limit: float) -> Check:
    """The demo compares the example cohort by itself at its start (`api.demo`), since no visitor may: wait until the
    comparison is listed and opens, or until its job ended without one."""
    name, start = "the demo prepares its comparison", time.monotonic()
    said = "no job was started"
    while time.monotonic() - start < limit:
        status, body = ask(f"{base}/api/users/{PUBLIC}/comparisons")
        found = [c for c in json.loads(body) if set(c["samples"]) == wanted] if status == 200 else []
        if found:
            status, page = ask(base + found[0]["url"])
            opens = status == 200 and b"</html>" in page[-200:]
            return Check(name=name, verdict=Verdict.passed if opens else Verdict.failed,
                         detail=f"{found[0]['name']} answered {status}, {len(page)} bytes, "
                                f"{time.monotonic() - start:.0f} s after the first look")
        for path in (interim / "lite_mcp" / "jobs").glob("*/job.json"):
            job = json.loads(path.read_text(encoding="utf-8"))
            if job.get("kind") != "comparison" or {s["sample_id"] for s in job["samples"]} != wanted:
                continue
            said = f"its job is {job['status']}" + (f": {job['error']}" if job.get("error") else "")
            if job["status"] in ("failed", "canceled"):
                return Check(name=name, verdict=Verdict.failed, detail=said)
        time.sleep(5)
    return Check(name=name, verdict=Verdict.failed, detail=f"nothing in {limit:g} s; {said}")


def combine(verdicts: list[Verdict]) -> Verdict:
    for worst in (Verdict.failed, Verdict.not_assessed):
        if worst in verdicts:
            return worst
    return Verdict.passed


def server_checks(base: str, data: Path) -> list[Check]:
    genomes, listed = check_genomes(base, data / "input" / "users" / PUBLIC)
    held = [held_by(data / "output" / PUBLIC / s.split("/", 1)[1]) for s in listed]
    return [genomes, check_reports(base, held), check_saved_scores(base, held),
            check_comparisons(base, data / "output" / PUBLIC / "comparisons"), check_nothing_can_be_changed(base, READ_ONLY)]


#: Posted to and changing nothing.
READ_ONLY: frozenset[str] = frozenset()

app = typer.Typer(add_completion=False, help="Check a commit on a copy of the public demo's data before naming it.")


@app.command()
def main(tree: Path = typer.Argument(..., help="Worktree of the commit to name, with its own .venv"),
         site: Path = typer.Option(..., help="A copy of the site's data: output/public, input/users/public, interim, dagster"),
         cpus: int = typer.Option(4, help="Pin the server to its first N cores, as the site has"),
         max_ping: float = typer.Option(DEFAULT_MAX_PING_SEC, help="Fail a step whose slowest /api/status took longer"),
         name: str = typer.Option("live-check", help="Work folder under <cache>/ui-bench"),
         boot_timeout: float = typer.Option(900.0, help="Seconds for the first build and start"),
         prepare_timeout: float = typer.Option(3600.0, help="Seconds for the demo to compare its example cohort by itself"),
         json_out: Optional[Path] = typer.Option(None, "--json", help="The result as JSON")) -> None:
    """Check TREE on a copy of the site's data before it is named for the site."""
    workdir = bench_workdir(name)
    data, dagster = copy_site(site.resolve(), workdir)
    port, log = free_port(), workdir / "serve.log"
    base = f"http://127.0.0.1:{port}"
    proc = serve_tree(tree, port, workdir, log, data, cpus, dagster, immutable=True)
    print(f"serve --immutable from {tree} on port {port}, pid {proc.pid}, {cpus} cores, log {log}", flush=True)
    pages: list[BenchResult] = []
    try:
        if not wait_for_ping(ping_url_for(base), boot_timeout, alive=proc):
            gone = proc.poll()
            why = f"serve exited with {gone}" if gone is not None else f"no /api/status answer in {boot_timeout:g} s"
            checks = [Check(name="start", verdict=Verdict.not_assessed, detail=f"{why}; see {log}")]
        else:
            checks = [check_cores(proc.pid, cpus), *server_checks(base, data)]
            samples = json.loads(ask(f"{base}/api/samples")[1])["samples"]
            examples = json.loads(ask(f"{base}/api/users/{PUBLIC}/example-cohorts")[1])
            cohort = examples[0]["name"] if examples else ""
            named = [(x.get("label") or x["sample"], first_trait(base, x["sample_id"])) for x in samples]
            ready = f"{len(samples)} sample"
            pages.append(asyncio.run(drive(f"{base}/", ready, visitor_steps(named, cohort), workdir, workdir / "page.png",
                                           ready_timeout=180.0, max_ping=max_ping)))
            checks.append(Check(name="page", verdict=pages[-1].verdict, detail=pages[-1].reason))
            wanted = {m["sample_id"] for m in examples[0]["members"] if m["on_this_machine"]} if examples else set()
            if len(wanted) > 1:
                checks.append(check_prepares_itself(base, data / "interim", wanted, prepare_timeout))
                if checks[-1].verdict is Verdict.passed:
                    pages.append(asyncio.run(drive(f"{base}/", ready, comparison_steps(cohort), workdir,
                                                   workdir / "comparison.png", ready_timeout=180.0, max_ping=max_ping)))
                    checks.append(Check(name="comparison on the page", verdict=pages[-1].verdict, detail=pages[-1].reason))
    finally:
        stop_group(proc)
    result = LiveCheckResult(verdict=combine([c.verdict for c in checks]), checks=checks, pages=pages)
    print(result.verdict.value)
    for check in checks:
        print(f"  {check.verdict.value:12} {check.name}: {check.detail}")
    for page in pages:
        report_page(page, None)
    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    raise typer.Exit(EXIT_CODES[result.verdict])


if __name__ == "__main__":
    sys.exit(app())
