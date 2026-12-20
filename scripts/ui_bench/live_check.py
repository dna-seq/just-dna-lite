"""The check before a commit is named for the live demo site (desk #881): will it still show the site's saved
polygenic scores, and does the PRS page stay responsive while it builds them?

    uv run python scripts/ui_bench/live_check.py TREE --running COMMIT --scores FILE [--stored-tag TAG]
        --base DIR --sample USER/SAMPLE --open TEXT [--cpus 4] [--max-ping 3] [--gates-only]

TREE is a worktree of the commit to name, with its own `.venv` (`uv sync --extra compat`). COMMIT is the one the site
runs now. FILE is the site's saved `prs_results.json` for one sample, and TAG the `format_version` its newest
`prs_results` event carries on the site (both read there; without TAG the tag the running commit writes is assumed,
and the gates count as not assessed, since rows written before that commit may carry another).

Two halves, both run unless `--gates-only`:

1. **Gates.** In TREE's own interpreter: is TAG in its `READABLE_FORMATS`, and are its installed prs-ui and just-prs a
   pair someone compared with stored rows (`REVIEWED_LIBRARIES`)? A tag it does not read hides every saved score as
   "from an older version" (the demo, 2026-12-16: 354 scores for 20 minutes).
2. **The page.** A fresh copy of a data folder (BASE: `output/USER/SAMPLE/` with its normalized parquet, `input/users/`,
   and its Dagster home, default `BASE/dagster`), FILE put beside the sample's parquet and indexed by a `prs_results`
   event carrying TAG, written and read back by TREE's own code. Then `serve` from TREE pinned to its first `--cpus`
   cores, and the page bench: open the sample (`--open`, the text to click), its Polygenic Risk Scores tab, wait for
   "Restored N PRS result(s)", watch 60 s more. A step fails when its slowest `/ping` answer took longer than
   `--max-ping` (f3d8eed, named for the site on unit tests alone, paused the page 39 s and more).

Exit 0 both halves passed; 1 either failed; 4 not assessed (a half could not run, or `--gates-only`). Only a 0
clears a commit for the site. The load average is printed beside the page's readings, never used to decide.
"""

import ast
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Optional

import typer
from just_dna_pipelines.prs_files import PRS_CHECKPOINT_FILENAME
from pydantic import BaseModel

from bench import (EXIT_CODES, BenchResult, Step, Verdict, bench_workdir, drive, free_port, ping_url_for,
                   report as report_page, serve_tree, stop_group, wait_for_ping)

CHECKPOINT_SOURCE = "webui/src/webui/prs_checkpoint.py"
PAGE_WATCH_SEC = 60
DEFAULT_MAX_PING_SEC = 3.0  # good builds 0.5-0.6 s on 4 cores; the bad one 25-85 s (critic pass, 2026-12-20)

NEW_SIDE_PROBE = """
import json
from webui import prs_checkpoint as c
print(json.dumps({"row_format": c.PRS_ROW_FORMAT, "readable": sorted(c.READABLE_FORMATS),
                  "reviewed": sorted(list(p) for p in c.REVIEWED_LIBRARIES),
                  "installed": list(c.installed_prs_libraries())}))
"""

SEED_PROBE = """
import json, sys
from dagster import AssetMaterialization, MetadataValue
from webui import prs_checkpoint as c
from webui.dagster_env import get_dagster_instance
a = json.loads(sys.argv[1])
instance = get_dagster_instance()
key = c._prs_partition_key(a["parquet"])
instance.report_runless_asset_event(AssetMaterialization(
    asset_key=c.PRS_RESULTS_ASSET_KEY, partition=key,
    metadata={"path": MetadataValue.path(a["rows"]), "row_count": MetadataValue.int(a["row_count"]),
              "format_version": MetadataValue.text(a["tag"]), "sample_type": MetadataValue.text("")}))
got = c.restore_prs_checkpoint(instance, key)
print(json.dumps({"partition": key, "status": got.status, "rows": len(got.rows)}))
"""


class NewSide(BaseModel):
    """What the commit to name reads and was reviewed for, as its own code says."""

    row_format: str
    readable: list[str]
    reviewed: list[tuple[str, str]]
    installed: tuple[str, str]


class GateResult(BaseModel):
    verdict: Verdict
    reason: str
    tags: list[str]
    tags_assumed: bool
    hidden: list[str]
    new: Optional[NewSide]
    running_libraries: Optional[tuple[str, str]]


class SeedResult(BaseModel):
    partition: str
    status: str
    rows: int


class LiveCheckResult(BaseModel):
    verdict: Verdict
    reason: str
    scores_file: str
    scores_rows: int
    gates: GateResult
    seed: Optional[SeedResult] = None
    page: Optional[BenchResult] = None
    load_before: Optional[tuple[float, float, float]] = None
    load_after: Optional[tuple[float, float, float]] = None


def tree_python(tree: Path) -> Path:
    python = tree.resolve() / ".venv" / "bin" / "python"
    if not python.exists():
        raise typer.BadParameter(f"{python} is missing: run `uv sync --extra compat` in {tree} first")
    return python


def run_probe(python: Path, cwd: Path, code: str, *args: str, env: Optional[dict[str, str]] = None) -> dict:
    """Run CODE in another interpreter; its last line of output is a JSON object."""
    done = subprocess.run([str(python), "-c", code, *args], cwd=cwd, env=env, capture_output=True, text=True,
                          timeout=600)
    lines = done.stdout.strip().splitlines()
    if done.returncode != 0 or not lines:
        raise RuntimeError(f"probe failed with {done.returncode}: {done.stderr.strip()[-800:]}")
    return json.loads(lines[-1])


def new_side(python: Path, tree: Path) -> NewSide:
    return NewSide.model_validate(run_probe(python, tree, NEW_SIDE_PROBE))


def git_show(repo: Path, commit: str, path: str) -> Optional[str]:
    done = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def locked_libraries(repo: Path, commit: str) -> Optional[tuple[str, str]]:
    """(prs-ui, just-prs) as COMMIT's uv.lock pins them."""
    lock = git_show(repo, commit, "uv.lock")
    if lock is None:
        return None
    versions = {p["name"]: p.get("version", "") for p in tomllib.loads(lock).get("package", [])}
    if "prs-ui" not in versions or "just-prs" not in versions:
        return None
    return versions["prs-ui"], versions["just-prs"]


def written_tag(repo: Path, commit: str) -> Optional[str]:
    """The `format_version` COMMIT's code writes on a checkpoint: its `PRS_ROW_FORMAT`, or, before that existed, the
    prs-ui and just-prs versions its lock pins (`_prs_results_version`). None when neither is there to read."""
    source = git_show(repo, commit, CHECKPOINT_SOURCE)
    if source is None:
        return None
    module = ast.parse(source)
    for node in module.body:
        if (isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
                and any(isinstance(t, ast.Name) and t.id == "PRS_ROW_FORMAT" for t in node.targets)):
            return node.value.value
    if any(isinstance(node, ast.FunctionDef) and node.name == "_prs_results_version" for node in module.body):
        pair = locked_libraries(repo, commit)
        return None if pair is None else f"prs-ui={pair[0]};just-prs={pair[1]}"
    return None


def judge_gates(new: NewSide, tags: list[str], assumed: bool, rows: int,
                running_libraries: Optional[tuple[str, str]]) -> GateResult:
    """Would NEW show rows tagged TAGS, and were its libraries reviewed against stored rows?"""
    hidden = [t for t in tags if t not in new.readable]
    problems = []
    if hidden:
        problems.append(f"it reads {', '.join(repr(t) for t in hidden)} as stale: the site's {rows} saved scores "
                        "would show as 'from an older version'")
    if tuple(new.installed) not in {tuple(p) for p in new.reviewed}:
        problems.append(f"its prs-ui {new.installed[0]} / just-prs {new.installed[1]} were never compared with "
                        "stored rows (REVIEWED_LIBRARIES; `python -m webui.prs_review`)")
    if problems:
        verdict, reason = Verdict.failed, "; ".join(problems)
    elif not tags:
        verdict, reason = Verdict.not_assessed, ("no --stored-tag given, and the running commit's own tag could not "
                                                 "be read")
    elif assumed:
        verdict, reason = Verdict.not_assessed, (f"it reads {tags[0]!r}, the tag the running commit writes; the "
                                                 "site's own tag was not given (--stored-tag), and rows written "
                                                 "before the running commit may carry another")
    else:
        verdict, reason = Verdict.passed, f"it reads {', '.join(repr(t) for t in tags)} and its libraries were reviewed"
    return GateResult(verdict=verdict, reason=reason, tags=tags, tags_assumed=assumed, hidden=hidden, new=new,
                      running_libraries=running_libraries)


def shown_rows(scores: Path) -> int:
    """Rows the restore path shows from FILE: a comparison sample's rows (`sample` set) are left out."""
    rows = json.loads(scores.read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise typer.BadParameter(f"{scores} is not a list of rows")
    return sum(1 for row in rows if isinstance(row, dict) and not str(row.get("sample") or ""))


def _link_or_copy(src: str, dst: str) -> None:
    """Hard links for the input files the app only reads (a VCF is hundreds of MB), a copy across filesystems."""
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def prepare_data(base: Path, base_dagster: Path, sample: str, scores: Path, workdir: Path) -> tuple[Path, Path, Path]:
    """A fresh data folder and Dagster home under WORKDIR, with FILE as the sample's saved scores.

    The sample's own folder is copied, never linked: the app writes beside its parquet."""
    user, _, name = sample.partition("/")
    if not user or not name or "/" in name:
        raise typer.BadParameter(f"--sample is USER/SAMPLE, got {sample!r}")
    source = base / "output" / user / name
    if not (source / "user_vcf_normalized.parquet").is_file():
        raise typer.BadParameter(f"{source} holds no user_vcf_normalized.parquet")
    if not base_dagster.is_dir():
        raise typer.BadParameter(f"{base_dagster} is not a Dagster home")
    data, dagster_home = workdir / "data", workdir / "dagster"
    for old in (data, dagster_home):
        if old.exists():
            shutil.rmtree(old)
    sample_dir = data / "output" / user / name
    shutil.copytree(source, sample_dir)
    users = base / "input" / "users"
    if users.is_dir():
        shutil.copytree(users, data / "input" / "users", copy_function=_link_or_copy)
    (data / "interim").mkdir(parents=True, exist_ok=True)
    shutil.copytree(base_dagster, dagster_home)
    for old in sample_dir.glob("prs_results*.json"):
        old.unlink()
    shutil.copy2(scores, sample_dir / PRS_CHECKPOINT_FILENAME)
    return data, dagster_home, sample_dir / "user_vcf_normalized.parquet"


def seed(python: Path, tree: Path, dagster_home: Path, parquet: Path, tag: str, rows: int) -> SeedResult:
    """Index the saved scores as the site does, with TREE's code, and read them back as the page will."""
    env = dict(os.environ, DAGSTER_HOME=str(dagster_home), DAGSTER_DISABLE_TELEMETRY="1")
    args = json.dumps({"parquet": str(parquet), "rows": str(parquet.parent / PRS_CHECKPOINT_FILENAME),
                       "tag": tag, "row_count": rows})
    return SeedResult.model_validate(run_probe(python, tree, SEED_PROBE, args, env=env))


def page_steps(open_text: str, rows: int) -> list[Step]:
    return [Step.parse(f"click:{open_text}"), Step.parse("until:Normalized VCF Preview:120"),
            Step.parse("click:Polygenic Risk Scores"), Step.parse(f"until:Restored {rows} PRS result:120"),
            Step.parse(f"wait:{PAGE_WATCH_SEC}")]


def run_page(tree: Path, workdir: Path, data: Path, dagster_home: Path, steps: list[Step], cpus: int,
             max_ping: float, boot_timeout: float, shot: Path) -> BenchResult:
    port = free_port()
    log = workdir / "serve.log"
    proc = serve_tree(tree, port, workdir, log, data, cpus, dagster_home)
    print(f"serve from {tree} on port {port}, pid {proc.pid}, cores 0-{cpus - 1}, log {log}", flush=True)
    url = f"http://127.0.0.1:{port}/"
    try:
        if not wait_for_ping(ping_url_for(url), boot_timeout, alive=proc):
            gone = proc.poll()
            why = f"serve exited with {gone}" if gone is not None else f"no /ping answer in {boot_timeout:g} s"
            return BenchResult(url=url, verdict=Verdict.not_assessed, reason=f"{why}; see {log}", ready_after=None,
                               steps=[], page_text="", screenshot=None)
        return asyncio.run(drive(url, "completed", steps, workdir, shot, ready_timeout=180.0, settle=3.0,
                                 max_ping=max_ping))
    finally:
        stop_group(proc)


def combine(*verdicts: Verdict) -> Verdict:
    if Verdict.failed in verdicts:
        return Verdict.failed
    if Verdict.not_assessed in verdicts:
        return Verdict.not_assessed
    return Verdict.passed


app = typer.Typer(add_completion=False, help="Check a commit against the live site's saved scores before naming it.")


@app.command()
def main(tree: Path = typer.Argument(..., help="Worktree of the commit to name, with its own .venv"),
         running: str = typer.Option(..., help="The commit the site runs now"),
         scores: Path = typer.Option(..., help="The site's saved prs_results.json for the sample"),
         stored_tag: Optional[str] = typer.Option(None, help="format_version of the sample's newest prs_results "
                                                  "event on the site; default: what --running writes (not assessed)"),
         base: Optional[Path] = typer.Option(None, help="Data folder holding output/USER/SAMPLE and input/users"),
         base_dagster: Optional[Path] = typer.Option(None, help="Dagster home that goes with --base; default "
                                                     "BASE/dagster"),
         sample: str = typer.Option("", help="USER/SAMPLE under BASE/output"),
         open_text: str = typer.Option("", "--open", help="Text to click to open the sample (its row in Samples)"),
         gates_only: bool = typer.Option(False, help="Check the gates only (exit 4 at best: the page is not checked)"),
         cpus: int = typer.Option(4, help="Pin the server to its first N cores, as the site has"),
         max_ping: float = typer.Option(DEFAULT_MAX_PING_SEC, help="Fail a step whose slowest /ping took longer"),
         name: str = typer.Option("live-check", help="Work folder under <cache>/ui-bench"),
         boot_timeout: float = typer.Option(900.0, help="Seconds for the first build and start"),
         json_out: Optional[Path] = typer.Option(None, "--json", help="The result as JSON")) -> None:
    """Check TREE against the site's saved scores before it is named for the site."""
    repo = Path(__file__).resolve().parents[2]
    tree = tree.resolve()
    python = tree_python(tree)
    if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{running}^{{commit}}"]).returncode != 0:
        raise typer.BadParameter(f"{running} is not a commit of {repo}")
    if not gates_only and not (base and sample and open_text):
        raise typer.BadParameter("the page half needs --base, --sample and --open (or give --gates-only)")
    rows = shown_rows(scores)
    running_tag = written_tag(repo, running)
    tags = [stored_tag] if stored_tag else ([running_tag] if running_tag else [])
    gates = judge_gates(new_side(python, tree), tags, assumed=not stored_tag, rows=rows,
                        running_libraries=locked_libraries(repo, running))
    result = LiveCheckResult(verdict=gates.verdict, reason="", scores_file=str(scores), scores_rows=rows, gates=gates)
    if gates_only:
        result.verdict = combine(gates.verdict, Verdict.not_assessed)
        result.reason = "gates only: the page was not checked"
    elif not tags:
        result.verdict = Verdict.not_assessed
        result.reason = "no tag to index the saved scores with, so the page was not checked"
    elif base is not None:
        workdir = bench_workdir(name)
        data, dagster_home, parquet = prepare_data(base, base_dagster or base / "dagster", sample, scores, workdir)
        seeded = seed(python, tree, dagster_home, parquet, tags[0], rows)
        result.load_before = os.getloadavg()
        page = run_page(tree, workdir, data, dagster_home, page_steps(open_text, rows), cpus, max_ping,
                        boot_timeout, workdir / "page.png")
        result.load_after = os.getloadavg()
        read_back = Verdict.passed if (seeded.status == "restored" and seeded.rows == rows) else Verdict.failed
        result.seed, result.page = seeded, page
        result.verdict = combine(gates.verdict, read_back, page.verdict)
        result.reason = "; ".join((f"gates {gates.verdict.value}",
                                   f"saved scores read back {seeded.status} ({seeded.rows} of {rows})",
                                   f"page {page.verdict.value}: {page.reason}"))
    show(result)
    if json_out is not None:
        json_out.parent.mkdir(parents=True, exist_ok=True)
        json_out.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    raise typer.Exit(EXIT_CODES[result.verdict])


def show(result: LiveCheckResult) -> None:
    gates = result.gates
    print(f"{result.verdict.value}: {result.reason or gates.reason}")
    print(f"  saved scores: {result.scores_file}, {result.scores_rows} rows shown")
    print(f"  gates {gates.verdict.value}: {gates.reason}")
    if gates.new is not None:
        running = "unknown" if gates.running_libraries is None else " / ".join(gates.running_libraries)
        print(f"    tag{' (assumed)' if gates.tags_assumed else ''}: {', '.join(gates.tags) or 'none'}; "
              f"new row format {gates.new.row_format!r}; libraries {running} -> {' / '.join(gates.new.installed)}")
    if result.seed is not None:
        print(f"  saved scores read back by the new code: {result.seed.status}, {result.seed.rows} rows "
              f"(partition {result.seed.partition})")
    if result.page is not None:
        print(f"  load average before {result.load_before}, after {result.load_after}")
        print("  page ", end="")
        report_page(result.page, None)


if __name__ == "__main__":
    sys.exit(app())
