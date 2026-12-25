"""
CLI for just-dna-pipelines.

Provides command-line interface for running annotation pipelines.
"""

import json
from pathlib import Path
from typing import Dict, Optional

import typer
from dagster import DagsterInstance
from rich.console import Console
from rich.table import Table

from just_dna_pipelines.annotation.module_cache import (
    clear_hf_module_cache,
    get_app_version,
)
from just_dna_pipelines.module_compiler.cli import app as module_app
from just_dna_pipelines.agents.cli import app as agent_app
from just_dna_pipelines.v1_port.cli import app as v1_port_app
from just_dna_pipelines.ancestry.cli import app as ancestry_app
from just_dna_pipelines.kinship_cli import app as kinship_app
from just_dna_pipelines.predictions.cli import app as predict_app
from just_dna_enricher.cli import app as enricher_app
from just_dna_pipelines.runtime import environ_guard, load_env
from just_dna_pipelines.lite_mcp.cohort_prs import cannot_run_reason
from just_dna_pipelines.lite_mcp.samples import sample_id_of
from just_dna_pipelines.module_store import install_default_modules
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.compare_report import write_comparison
from just_dna_pipelines.annotation.compare_update import has_results, plan_updates
from just_dna_pipelines.annotation.hf_modules import MODULE_INFOS
from just_dna_pipelines.prs_files import normalize_pgs_ids
from just_dna_pipelines.annotation.report_check import check_report as run_report_check, exit_code as report_check_exit

# just-dna-registry calls a bare load_dotenv() at import, which climbs above this checkout; import it
# once under environ_guard so only our own load_env() decides the configuration.
with environ_guard():
    from just_dna_registry.client_cli import app as registry_client_app

app = typer.Typer(
    name="pipelines",
    help="Genomic annotation pipelines for VCF files.",
    no_args_is_help=True,
)
app.add_typer(module_app, name="module")
app.add_typer(agent_app, name="agent")
app.add_typer(v1_port_app, name="v1-port")
app.add_typer(predict_app, name="predict")
# Ancestry models: `pipelines ancestry run SAMPLE_DIR` (nearest populations, gnomAD mixture; RM23).
app.add_typer(ancestry_app, name="ancestry")
# Relatedness: `pipelines kinship pairs SAMPLE_DIR SAMPLE_DIR...`, `pipelines kinship import-pedigree FILE -u U`.
app.add_typer(kinship_app, name="kinship")
# The enricher's own Typer app, mounted whole rather than re-declared: it is the
# authoring tier that produces `resolution.csv` and the 0.5 fact sidecars which
# `pipelines module compile` then consumes with no reference and no network.
# Mounting it means new enricher commands appear here without further wiring; the Ensembl
# snapshot is its `cache pull --only ensembl` / `cache status`.
app.add_typer(enricher_app, name="enrich")
app.add_typer(registry_client_app, name="registry")

console = Console()


@app.command("validate-module")
def validate_module_command(
    module_dirs: list[Path] = typer.Argument(..., help="Compiled module directories (a verified registry download or a local compile)."),
    checks: str = typer.Option("v7,v6,v5", "--checks", help="Comma-separated checks to run: v7 (known-answer genomes), v6 (direction against PGS Catalog weights), v5 (direction replicated in FinnGen R12 and Pan-UKB; reads them over the network, minutes per module)."),
    json_out: Optional[Path] = typer.Option(None, "--json", help="Write every result, with its disagreements, here."),
) -> None:
    """Validate published modules for the paper (RM17). Prints per module and check n, agreeing, disagreeing,
    unknown and the 95% Wilson interval; exit 1 when any check disagrees.

    V7: every authored genotype, written into synthetic callsets and run through the real annotation engine, must
    come back matched to its own row. V6: each effect's sign against the weight of the same variant in the PGS
    Catalog scores for the same trait (EFO id), from our processed catalog, each score oriented by just-prs's curated
    direction; clumped and genome-wide scores are counted apart. V5: each effect's sign against the same allele's
    beta in FinnGen R12 (independent) and Pan-UKB (overlapping the source studies), reported as two rows. V8 follows."""
    load_env()
    wanted = [c.strip().lower() for c in checks.split(",") if c.strip()]
    unknown = sorted(set(wanted) - {"v5", "v6", "v7"})
    if unknown:
        raise typer.BadParameter(f"unknown check(s): {', '.join(unknown)}; known: v5, v6, v7", param_hint="--checks")
    # Imported here, as `list-modules` imports discovery: the engine runs module discovery on import (V7), and V6
    # loads just-prs, which every other `pipelines` command would otherwise pay for.
    from just_dna_pipelines.validation.known_answer import known_answer_check
    from just_dna_pipelines.validation.pgs_direction import pgs_direction_check, score_table
    from just_dna_pipelines.validation.replication import replication_check

    scores = score_table() if "v6" in wanted else None
    results = []
    for d in module_dirs:
        if "v7" in wanted:
            results.append(known_answer_check(d).as_dict())
        if "v6" in wanted:
            results.append(pgs_direction_check(d, scores=scores).as_dict())
        if "v5" in wanted:
            results.extend(r.as_dict() for r in replication_check(d))
    table = Table("module", "check", "n", "agreeing", "disagreeing", "unknown", "Wilson 95%", "note")
    for r in results:
        low, high = r["wilson_95"]
        note = ""
        if "by_score_size" in r:
            c, g = r["by_score_size"]["clumped"], r["by_score_size"]["genome-wide"]
            note = f"clumped {c['agreeing']}/{c['n']}, genome-wide {g['agreeing']}/{g['n']}"
        elif "by_trait" in r:
            note = ", ".join(f"{x['trait']} {x['same_direction']}/{x['found']}" for x in r["by_trait"])
        check = r["check"].split(" ")[0] + (" (" + r["check"].split("(")[1] if "(" in r["check"] else "")
        table.add_row(r["module"], check, str(r["n"]), str(r["agreeing"]), str(r["disagreeing"]),
                      str(r["unknown"]), "–" if low is None else f"{low:.3f}–{high:.3f}", note)
    console.print(table)
    if json_out is not None:
        json_out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    raise typer.Exit(1 if any(r["disagreeing"] for r in results) else 0)


@app.command("install-defaults")
def install_defaults_command(
    url: Optional[str] = typer.Option(None, "--url", help="Module store to install from; default: the production store."),
) -> None:
    """Install the default modules (modules.yaml `default_modules`) not yet present, from the module store (RM21).

    An installed module is never replaced, and a default the user removed is never brought back.
    """
    report = install_default_modules(url=url)
    for kind in ("installed", "present", "declined", "failed"):
        if report[kind]:
            console.print(f"[bold]{kind}[/bold] ({len(report[kind])}): " + ", ".join(report[kind]))
    raise typer.Exit(1 if report["failed"] and not (report["installed"] or report["present"]) else 0)


def _settle_versions(samples: list[Path], labels: list[str]) -> None:
    """Bring the samples to the same module versions, saying what is done; exits when an annotation fails."""
    if not plan_updates(samples, MODULE_INFOS):
        return
    # Building the Dagster definitions costs seconds, which no other command should pay (as `annotate` does).
    from just_dna_pipelines.lite_mcp.version_settling import Settled, settle_versions

    folders = [s.resolve() for s in samples]
    ids = [sample_id_of(folder) for folder in folders]

    def say(i: int, entry: Settled) -> None:
        if entry.error:
            console.print(f"[red]{labels[i]} could not be annotated:[/red] {entry.error}")
        else:
            console.print(f"[bold]{labels[i]}[/bold]: {entry.note}")

    ensure_dagster_home()
    settled = settle_versions(ids, folders, "local", DagsterInstance.get(), say)
    if any(entry.error for entry in settled.values()):
        raise typer.Exit(1)


@app.command("compare-report")
def compare_report_command(
    samples: list[Path] = typer.Argument(..., help="Two or more sample folders (each holding modules/ from a run)."),
    label: list[str] = typer.Option(None, "--label", "-l", help="A name per sample, in order; default: folder names."),
    out_dir: Optional[Path] = typer.Option(None, "--out-dir", help="Where to write; default: <user>/comparisons beside the samples."),
    allow_mismatch: bool = typer.Option(False, "--allow-mismatch", help="Compare the annotations as they are, even where module versions differ; the report says where."),
    pgs: list[str] = typer.Option(None, "--pgs", help="PGS Catalog score id to compute for everyone (repeatable); shown in the polygenic scores section. About a minute per score and person the first time."),
) -> None:
    """One report for several people (RM20): each person's rows of every shared module, joined by position.

    A sample nothing was run on yet is annotated first. Where a module's version differs between them, the outdated samples are annotated again with the installed modules
    first (each a Dagster run, minutes a genome), unless --allow-mismatch.
    """
    labels = list(label) if label else [s.name.split(".")[0] for s in samples]
    target = out_dir or samples[0].parent / "comparisons"
    # A person without results gave a nearly empty page with exit 0 (2026-12-25). One of this app's samples is annotated
    # first; for a folder elsewhere there is no genome file to do it from.
    without = [str(s) for s in samples if not has_results(s)
               and (allow_mismatch or sample_id_of(s) is None or cannot_run_reason(sample_id_of(s)) is not None)]
    if without:
        console.print(f"[red]No annotation results in:[/red] {', '.join(without)}, and no genome file on this machine to "
                      "annotate them from." if not allow_mismatch else
                      f"[red]No annotation results in:[/red] {', '.join(without)}. Without --allow-mismatch they are annotated first.")
        raise typer.Exit(1)
    try:
        pgs_ids = normalize_pgs_ids(pgs or [])
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--pgs") from exc
    if not allow_mismatch:
        _settle_versions(samples, labels)
    path = write_comparison(samples, labels, target, pgs_ids=pgs_ids)
    console.print(f"[green]Comparison written:[/green] {path}")


@app.command("check-report")
def check_report_command(
    reports: list[Path] = typer.Argument(..., help="Rendered report HTML files; each needs its .manifest.json beside it."),
    no_layout: bool = typer.Option(False, "--no-layout", help="Skip the headless-Chromium width check."),
    show_passed: bool = typer.Option(False, "--show-passed", help="List passed checks too, not only their count."),
) -> None:
    """Check rendered reports against their run manifests (RM18): Evidence counts and population, shared
    columns, bars only on per-copy rows with both ends labelled, ancestry marks, and table widths.

    Exit 0 when everything passed, 1 on a failure, 4 when nothing failed but something was not assessed.
    """
    worst = 0
    for report in reports:
        findings = run_report_check(report, layout=not no_layout)
        console.print(f"[bold]{report}[/bold]")
        for f in findings:
            if f.outcome != "passed" or show_passed:
                colour = {"failed": "red", "not_assessed": "yellow", "passed": "green"}[f.outcome]
                console.print(f"  [{colour}]{f.outcome}[/{colour}] {f.check} · {f.where} · {f.detail}")
        counts = {o: sum(1 for f in findings if f.outcome == o) for o in ("passed", "failed", "not_assessed")}
        console.print(f"  {counts['passed']} passed, {counts['failed']} failed, {counts['not_assessed']} not assessed")
        code = report_check_exit(findings)
        worst = 1 if 1 in (worst, code) else max(worst, code)
    raise typer.Exit(worst)


@app.command()
def clear_module_cache() -> None:
    """Delete the locally cached HuggingFace annotator-module data.

    Forces the next run to re-download the currently published module versions.
    Use after republishing a module in place (same version); version bumps are
    invalidated automatically on startup.
    """
    removed = clear_hf_module_cache()
    if removed:
        console.print(f"[green]Cleared HF module cache for:[/green] {', '.join(removed)}")
    else:
        console.print("[yellow]No cached HF module repos found — nothing to clear.[/yellow]")
    console.print(f"[dim]Current app version: {get_app_version()}[/dim]")


@app.command()
def list_modules() -> None:
    """
    List all available annotation modules (auto-discovered from configured sources).
    """
    from just_dna_pipelines.annotation.hf_modules import DISCOVERED_MODULES, MODULE_INFOS
    from just_dna_pipelines.module_config import get_module_meta, MODULES_CONFIG

    table = Table(title="Available Annotation Modules")
    table.add_column("Module", style="cyan")
    table.add_column("Description", style="green")
    table.add_column("Source", style="dim")

    for module in DISCOVERED_MODULES:
        meta = get_module_meta(module)
        info = MODULE_INFOS.get(module)
        source = info.source_url if info else ""
        table.add_row(module, meta.description or "", source)

    console.print(table)
    console.print(f"\n[dim]Sources: {', '.join(s.url for s in MODULES_CONFIG.sources)}[/dim]")
    console.print("[dim]Select modules with: uv run annotate genome.vcf -m <name> [-m <name> ...][/dim]")


@app.command()
def show_manifest(
    manifest_path: str = typer.Argument(
        ...,
        help="Path to manifest.json file",
    ),
) -> None:
    """
    Display the contents of an annotation manifest file.
    """
    import json

    path = Path(manifest_path)
    if not path.exists():
        console.print(f"[red]Error: Manifest not found: {path}[/red]")
        raise typer.Exit(1)

    with open(path) as f:
        manifest = json.load(f)

    console.print(f"\n[bold]Annotation Manifest[/bold]")
    console.print(f"  User: {manifest['user_name']}")
    console.print(f"  Sample: {manifest['sample_name']}")
    console.print(f"  Source VCF: {manifest['source_vcf']}")
    console.print(f"  Total variants: {manifest['total_variants_annotated']}")

    table = Table(title="Output Files")
    table.add_column("Module", style="cyan")
    table.add_column("Lead table", style="magenta")
    table.add_column("Weights File", style="green")

    for m in manifest["modules"]:
        table.add_row(m["module"], m.get("lead_table", "weights"), m.get("weights_path", "N/A"))

    console.print(table)

    for name, reason in manifest.get("skipped_modules", {}).items():
        console.print(f"[yellow]Skipped[/yellow] {name}: {reason}")
    for name, reason in manifest.get("failed_modules", {}).items():
        console.print(f"[red]Failed[/red] {name}: {reason}")


def main() -> None:
    """Entry point for CLI."""
    app()


if __name__ == "__main__":
    main()
