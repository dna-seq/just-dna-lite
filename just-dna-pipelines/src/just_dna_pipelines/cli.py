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
from just_dna_pipelines.build_check_cli import app as build_check_app
from just_dna_pipelines.kinship_cli import app as kinship_app
from just_dna_pipelines.predictions.cli import app as predict_app
from just_dna_enricher.cli import app as enricher_app
from just_dna_pipelines.runtime import environ_guard, load_env
from just_dna_pipelines.lite_mcp.cohort_prs import cannot_run_reason
from just_dna_pipelines.lite_mcp.samples import sample_id_of
from just_dna_pipelines.module_store import install_default_modules
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.compare_report import write_comparison
from just_dna_pipelines.annotation.run_progress import listen_to_progress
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
# A file's human reference build told from its rows: `pipelines build-check build-table`, `... count FILE`.
app.add_typer(build_check_app, name="build-check")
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
    beta in FinnGen R12, in three rows (source studies without FinnGen data, with it, and not settled), and in Pan-UKB
    (overlapping the source studies), a fourth."""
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


@app.command("validate-phenotypes")
def validate_phenotypes_command(
    data_dir: Optional[Path] = typer.Option(None, "--data-dir", help="The cohort's folder; the survey, the samples table and the VCF folder are looked for under it at the cohort's usual names (pgp_hms: catalog/traits.tsv, cohort43.tsv, cohort43/) unless the three options below say otherwise."),
    cohort: str = typer.Option("pgp_hms", "--cohort", help="Which cohort's survey and files to read: pgp_hms (Harvard Personal Genome Project), giab (HG002 to HG007, with their Harvard survey rows), pgp_uk (the UK project's listing), genom_austria (the page's heading lines). One run reads one cohort; cohorts are never pooled."),
    work_dir: Path = typer.Option(..., "--work-dir", help="Where the private instance, the run records and the logs go; a second run with the same folder skips people already annotated."),
    survey: Optional[Path] = typer.Option(None, "--survey", help="The survey source, in the cohort's own form (pgp_hms, giab: the Harvard trait table; pgp_uk: the listing, one JSON object per line; genom_austria: the page as text)."),
    samples: Optional[Path] = typer.Option(None, "--samples", help="Participant to file (tab-separated: `participant_id` and `file`, or for pgp_hms `keepweb_url`). Without one, giab, pgp_uk and genom_austria take the VCF named after the participant (never a g.VCF)."),
    vcf_dir: Optional[Path] = typer.Option(None, "--vcf-dir", help="The folder of VCFs."),
    traits: Optional[str] = typer.Option(None, "--traits", help="Comma-separated trait ids to compare; default: every trait of the mapping file."),
    traits_file: Optional[Path] = typer.Option(None, "--traits-file", help="Another mapping file than the shipped validation/phenotype_traits.yaml."),
    modules_from: Optional[Path] = typer.Option(None, "--modules-from", help="A folder of installed modules to copy into the instance; default: install the default modules from the module store."),
    limit: Optional[int] = typer.Option(None, "--limit", help="Only the first N people (by participant code)."),
    shard: Optional[str] = typer.Option(None, "--shard", help="K/N: annotate every N-th person starting at the K-th, for N jobs side by side on one work folder. Run once with --prepare first."),
    prepare: bool = typer.Option(False, "--prepare", help="Install the instance's modules and stop."),
    no_run: bool = typer.Option(False, "--no-run", help="Annotate nobody; compare the people already annotated."),
    rerun: bool = typer.Option(False, "--rerun", help="Annotate again people already annotated."),
    json_out: Optional[Path] = typer.Option(None, "--json", help="Write every result here (each person's row only with --with-people)."),
    md_out: Optional[Path] = typer.Option(None, "--md", help="Write the tables as Markdown here."),
    with_people: bool = typer.Option(False, "--with-people", help="Write each person's row (participant code, survey answer, genotype at the trait's position, outcome) into the JSON and the disagreement table. Off by default: without it the JSON holds counts and reasons, and a disagreement is listed without its participant code. Only for data whose terms allow republishing it."),
) -> None:
    """V8 (RM17): compare what a report shows with what people say about themselves, on a cohort with a survey.

    Each person's file is annotated through the app's own path in a private instance under --work-dir, and each trait
    of the mapping file is read from the run and compared with the person's answer: agrees, disagrees, or not
    assessed with the reason. Per trait it prints how many people answered, how many of them got a result, and how
    many of those matched, with a Wilson 95% interval; results the app inferred are counted apart, and a sensitivity
    analysis (absent positions read as reference) is reported in its own table. Self-report, small n, simple traits.
    """
    from just_dna_pipelines.lite_mcp.sample_qc import sample_qc
    from just_dna_pipelines.validation import cohorts
    from just_dna_pipelines.validation import phenotype_concordance as v8
    from just_dna_pipelines.validation.instance import Instance, write_json

    table = v8.load_traits(traits_file)
    instance = Instance(work_dir=work_dir.resolve(), tag=(shard or "main").replace("/", "-of-"))
    installed = instance.install_modules(modules_from)
    missing = sorted(set(table.modules()) - set(installed))
    if missing:
        console.print(f"[yellow]Not installed in the instance, so their traits are not assessed:[/yellow] {', '.join(missing)}")
    if prepare:
        console.print(f"Instance ready at {instance.root}: {len(installed)} modules.")
        raise typer.Exit(0)
    described, people = cohorts.load(cohort, data_dir, survey, samples, vcf_dir)
    people = people[:limit] if limit else people
    if not no_run:
        v8.run_cohort(v8.shard_of(people, shard), instance, [m for m in table.modules() if m in installed], rerun=rerun)
    results = v8.compare_cohort(table, people, instance, [t.strip() for t in traits.split(",")] if traits else None,
                                described.survey_key, sample_qc)
    unasked = v8.not_asked(table, described.survey_key)
    out = Table("trait", "answered", "got a result", "read: agree / n", "Wilson 95%", "inferred: agree / n",
                "if absent = reference: agree / n", "not assessed")
    for r in results:
        low, high = r["wilson_95"]
        s = r["sensitivity"]
        out.add_row(r["module"], str(r["asked"]), str(r["with_result"]), f"{r['agreeing']} / {r['n']}",
                    "–" if low is None else f"{low:.3f}–{high:.3f}", f"{r['inferred']['agreeing']} / {r['inferred']['n']}",
                    f"{s['agreeing']} / {s['n']}", str(r["unknown"]))
    console.print(out)
    files = v8.facet_summary(people, instance)
    if not with_people:
        results = v8.without_people(results)
    if json_out is not None:
        write_json(json_out, {"check": v8.CHECK, "cohort": described.model_dump(exclude={"survey_default", "vcf_default", "samples_default"}),
                              "people": len(people), "people_with_file": sum(p.vcf is not None for p in people),
                              "files": files, "results": results, "not_asked": unasked,
                              "not_testable": [n.model_dump() for n in table.not_testable]})
    if md_out is not None:
        header = (f"# {v8.CHECK}: {described.title}\n\n{len(people)} people in the cohort, "
                  f"{sum(p.vcf is not None for p in people)} with a file; {len(results)} traits. Self-reported "
                  f"answers; small numbers; simple traits only. Cohorts are reported apart and never pooled.\n\n"
                  f"- Survey: {described.source}\n- Files: {described.files}\n- Terms: {described.terms}")
        md_out.parent.mkdir(parents=True, exist_ok=True)
        md_out.write_text(v8.markdown(results, table, header, files, unasked), encoding="utf-8")
    raise typer.Exit(0)


@app.command("validate-file-types")
def validate_file_types_command(
    truth_dir: Path = typer.Option(..., "--truth-dir", help="A folder of truth sets on GRCh38: per person NAME_*.vcf.gz and its confident-regions NAME_*.bed (Genome in a Bottle's benchmark files)."),
    capture_bed: Path = typer.Option(..., "--capture-bed", help="An exome capture kit's regions on GRCh38 (BED)."),
    chip_export: Path = typer.Option(..., "--chip-export", help="A real 23andMe-style export; only its positions are read, as the chip's site list."),
    work_dir: Path = typer.Option(..., "--work-dir", help="Where the three files per person, the private instance, the run records and the logs go; a second run skips what is done."),
    exome_dir: Optional[Path] = typer.Option(None, "--exome-dir", help="Real exomes of the same people (NAME.*.vcf.gz), compared with the synthetic ones."),
    people: Optional[str] = typer.Option(None, "--people", help="Comma-separated names; default: everyone in --truth-dir."),
    pgs: Optional[str] = typer.Option(None, "--pgs", help="Comma-separated PGS Catalog ids, or `none`; default: the fixed list of twenty."),
    modules_from: Optional[Path] = typer.Option(None, "--modules-from", help="A folder of installed modules to copy into the instance; default: install the default modules from the module store."),
    fasta: Optional[Path] = typer.Option(None, "--fasta", help="GRCh38 FASTA with its .fai; default: the app's reference FASTA."),
    chain: Optional[Path] = typer.Option(None, "--chain", help="GRCh37 to GRCh38 chain; default: the one `pipelines prepare-liftover` fetched."),
    shard: Optional[str] = typer.Option(None, "--shard", help="K/N: every N-th person starting at the K-th, for N jobs side by side. Run once with --prepare first."),
    prepare: bool = typer.Option(False, "--prepare", help="Install the instance's modules and stop."),
    no_run: bool = typer.Option(False, "--no-run", help="Make and annotate nothing; compare what is there."),
    rerun: bool = typer.Option(False, "--rerun", help="Annotate again files already annotated."),
    json_out: Optional[Path] = typer.Option(None, "--json", help="Write every comparison here."),
    md_out: Optional[Path] = typer.Option(None, "--md", help="Write the tables as Markdown here."),
) -> None:
    """V9 (RM17): the same person as a genome, an exome and a chip, each annotated through the app's own path.

    The exome is the truth set's calls inside the capture regions; the chip is a 23andMe-style export at the chip's
    positions (reference genotypes only inside the confident regions), handed to the app as an all-sites VCF. Per
    module it counts the positions each file's run read and, for each pair of files, the positions both read whose
    genotype differs (it must be none); per polygenic score, the match rate and whether a percentile is shown. Exit
    1 when two files of one person state another genotype at a position.
    """
    load_env()
    from just_dna_pipelines.annotation.liftover import default_liftover_inputs
    from just_dna_pipelines.predictions.reference import resolve_reference_fasta
    from just_dna_pipelines.validation import file_types as v9
    from just_dna_pipelines.validation import phenotype_concordance as v8
    from just_dna_pipelines.validation.instance import Instance, write_json

    instance = Instance(work_dir=work_dir.resolve(), tag=(shard or "main").replace("/", "-of-"))
    installed = instance.install_modules(modules_from)
    if prepare:
        console.print(f"Instance ready at {instance.root}: {len(installed)} modules.")
        raise typer.Exit(0)
    cohort = v9.discover_people(truth_dir, exome_dir)
    if people:
        wanted = {p.strip() for p in people.split(",")}
        cohort = [p for p in cohort if p.name in wanted]
    pgs_ids = [] if (pgs or "").strip().lower() == "none" else [p.strip() for p in pgs.split(",")] if pgs else list(v9.DEFAULT_PGS)
    forms_dir = work_dir.resolve() / "forms"
    if not no_run:
        chosen = {p.participant for p in v8.shard_of([v8.Person(p.name, {}) for p in cohort], shard)}
        for person in cohort:
            if person.name in chosen:
                v9.build_forms(person, forms_dir, capture_bed, chip_export, chain or default_liftover_inputs().chain,
                               fasta or resolve_reference_fasta())
                v9.run_forms(person, forms_dir, instance, pgs_ids, rerun=rerun)
    compared = [v9.compare_person(p.name, instance, installed) for p in cohort]
    builds = {p.name: json.loads((forms_dir / f"{p.name}.counts.json").read_text(encoding="utf-8"))
              for p in cohort if (forms_dir / f"{p.name}.counts.json").exists()}
    out = Table("person", "file", "analysed", "positions read", "pairs differing")
    differing = 0
    for c in compared:
        person_differs = sum(pair["disagreeing"] for m in c["modules"] for pair in m["pairs"])
        differing += person_differs
        for form in v9.FORMS:
            run = c["runs"][form]
            out.add_row(c["person"], form, "yes" if run["analysed"] else "no", str((run.get("coverage") or {}).get("read", "")),
                        str(person_differs) if form == v9.FORMS[0] else "")
    console.print(out)
    if json_out is not None:
        write_json(json_out, {"check": v9.CHECK, "pgs_ids": pgs_ids, "builds": builds, "people": compared})
    if md_out is not None:
        header = (f"# {v9.CHECK}\n\n{len(compared)} people, each as three files made from one truth set; "
                  f"{len(installed)} modules, {len(pgs_ids)} requested polygenic scores.")
        md_out.parent.mkdir(parents=True, exist_ok=True)
        md_out.write_text(v9.markdown(compared, builds, header), encoding="utf-8")
    raise typer.Exit(1 if differing else 0)


@app.command("install-defaults")
def install_defaults_command(
    url: Optional[str] = typer.Option(None, "--url", help="Module store to install from; default: the production store."),
) -> None:
    """Install the default modules (modules.yaml `default_modules`) not yet present, from the module store (RM21).

    An installed module is never replaced, and a default the user removed is never brought back.
    """
    report = install_default_modules(url=url)
    for kind in ("installed", "present", "declined", "failed", "behind"):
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
    with listen_to_progress(lambda done, total, unit, doing=None: console.print(f"{done} of {total} {unit} read, now {doing}")):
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
