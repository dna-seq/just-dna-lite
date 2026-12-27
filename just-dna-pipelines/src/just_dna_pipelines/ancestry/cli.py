"""``pipelines ancestry``: the ancestry models from the command line (roadmap RM23)."""

import json
from pathlib import Path
from typing import Annotated, Optional

import polars as pl
import typer
from rich.console import Console
from rich.table import Table

from just_dna_pipelines.ancestry import ancient_panel, european, european_build, fine, mixture, neanderthal
from just_dna_pipelines.ancestry.artefacts import (
    ArtefactMismatch,
    FetchFailed,
    artefact_path,
    fetch,
    install_artefact,
    is_downloadable,
    is_installed,
    sha256_of,
)
from just_dna_pipelines.ancestry.compute import run_models
from just_dna_pipelines.ancestry.models import (
    ANCIENT_MIXTURE,
    EUROPEAN_POPULATION,
    FINE_POPULATION,
    MODELS,
    NEANDERTHAL_SHARE,
    UnknownModel,
    get_model,
)
from just_dna_pipelines.ancestry.results import ModelRecord, normalized_key, sample_state
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.liftover import default_liftover_inputs
from just_dna_pipelines.lite_mcp import samples
from just_dna_pipelines.predictions.reference import resolve_reference_fasta
from just_dna_pipelines.runtime import load_env
from just_dna_pipelines.urls import resolve_dagster_web_public_url

app = typer.Typer(name="ancestry", help="Ancestry models: nearest populations and mixtures (RM23).", no_args_is_help=True)
console = Console()


def saved_species(sample_dir: Path) -> Optional[str]:
    """The species saved for the sample this folder is the output of, or None when it is no user's sample
    folder of this installation (read as human, as everywhere)."""
    sample_id = samples.sample_id_of(sample_dir)
    if sample_id is None:
        return None
    ensure_dagster_home()
    return samples.member_species([sample_id])[sample_id]


def say_run(to: Console, run_id: Optional[str]) -> None:
    """Where the run a command made can be opened."""
    if run_id is not None:
        to.print(f"Dagster run: {resolve_dagster_web_public_url()}/runs/{run_id}", soft_wrap=True)


def _print_record(record: ModelRecord) -> None:
    model = get_model(record.model)
    took = "" if record.seconds is None else f", {record.seconds:.0f} s"
    console.print(f"[bold]{model.title}[/bold] ({model.id}): {record.status}{took}")
    if record.reason:
        console.print(f"  {record.reason}")
    result = record.result or {}
    if "ranked" in result:
        table = Table("label", "name", "probability")
        for row in result["ranked"]:
            table.add_row(row["label"], row["name"], f"{row['probability']:.3f}")
        console.print(table)
        distance = "" if result["distance"] is None else (
            f", distance {result['distance']} (close to the panel: {result['close_to_panel']})")
        console.print(f"  broad group: {result['broad_group']}{distance}")
        if result.get("reading"):
            console.print(f"  {result['reading']}")
    if "shares" in result:
        table = Table("group", "name", "share", "95% interval")
        for row in result["shares"]:
            interval = "" if row["low"] is None else f"{row['low']:.3f} to {row['high']:.3f}"
            table.add_row(row["group"], row["name"], f"{row['share']:.3f}", interval)
        console.print(table)
        console.print(f"  markers: {result['markers']}; absent read as {result['absent_read_as']}")
        console.print(f"  {result['reading']}")
    if model.kind == "share":
        console.print(f"  share: {result['share']:.2%} (95% interval {result['low']:.2%} to {result['high']:.2%})")
        console.print(f"  markers: {result['markers']}")
        console.print(f"  {result['reading']}")
    if "fit" in result:
        console.print(f"  fit: {result['fit']} (distance from the model {result['distance']}, shares are given up "
                      f"to {result['distance_limit']})")
    if result.get("note"):
        console.print(f"  {result['note']}")


@app.command("models")
def list_models() -> None:
    """List the ancestry models, what each needs on this machine and whether it is there."""
    load_env()
    table = Table("id", "title", "kind", "groups", "artefacts", "installed", title="Ancestry models")
    for model in MODELS.values():
        files = ", ".join(f"{a.filename} ({a.size_bytes / 1e6:.1f} MB)" for a in model.artefacts) or "none"
        here = "yes" if is_installed(model) else ("no (downloaded on its first run)" if is_downloadable(model) else "no")
        table.add_row(model.id, model.title, model.kind, str(len(model.groups)), files, here)
    console.print(table)


def _run_in_dagster(sample_id: str, sample_dir: Path, model_ids: list[str], species: Optional[str],
                    intervals: bool, force: bool) -> list[ModelRecord]:
    """The models' records from a run of ``compute_ancestry_job``; exits when the run fails."""
    # The Dagster definitions run module discovery, seconds no other ancestry command should pay (as `annotate` does).
    from just_dna_pipelines.annotation.ancestry_assets import ANCESTRY_ASSET, ANCESTRY_JOB, ancestry_run_config
    from just_dna_pipelines.annotation.assets import user_vcf_partitions
    from just_dna_pipelines.lite_mcp.dagster_run import run_for_command

    outcome, records = run_for_command(
        job=ANCESTRY_JOB, asset=ANCESTRY_ASSET, partitions=user_vcf_partitions, partition_key=sample_id,
        run_config=ancestry_run_config(model_ids, str(sample_dir), intervals=intervals, species=species, force=force))
    say_run(console, outcome.run_id)
    if outcome.status != "succeeded":
        console.print(f"[red]Not computed:[/red] {outcome.error}")
        raise typer.Exit(1)
    return records


@app.command("run")
def run(
    sample_dir: Annotated[Path, typer.Argument(help="A sample's output folder (holds user_vcf_normalized.parquet).")],
    model: Annotated[Optional[list[str]], typer.Option("--model", "-m", help="Model id (repeat); default every model.")] = None,
    intervals: Annotated[bool, typer.Option("--intervals", help="Bootstrap intervals for the mixture (8 to 17 minutes).")] = False,
    force: Annotated[bool, typer.Option("--force", help="Recompute even when a current result is stored.")] = False,
    species: Annotated[Optional[str], typer.Option(help="The sample's species; default what its details say, else human.")] = None,
) -> None:
    """Run ancestry models on one sample and keep the results in its ancestry.json.

    A model whose published files are not on this machine yet has them downloaded first. For a sample of this app it is
    a Dagster run, the one the app's own Ancestry tab makes; a folder elsewhere has no place in Dagster and is computed
    here.
    """
    load_env()
    try:
        for model_id in model or []:
            get_model(model_id)
    except UnknownModel as exc:
        raise typer.BadParameter(str(exc.args[0]), param_hint="--model") from exc
    if normalized_key(sample_dir) is None:
        raise typer.BadParameter(f"{sample_dir} holds no normalized genome: normalize the sample first")
    sample_id = samples.sample_id_of(sample_dir)
    if sample_id is None:
        console.print("[dim]Not a sample of this app, so Dagster keeps no run of it.[/dim]")
        records = run_models(sample_dir, model, species=species, intervals=intervals, force=force, fetch_missing=True)
    else:
        records = _run_in_dagster(sample_id, sample_dir.resolve(), model or [], species, intervals, force)
    for record in records:
        _print_record(record)


@app.command("show")
def show(
    sample_dir: Annotated[Path, typer.Argument(help="A sample's output folder.")],
    as_json: Annotated[bool, typer.Option("--json", help="Print the state as JSON.")] = False,
) -> None:
    """Show what is stored for a sample; computes nothing."""
    load_env()
    state = sample_state(sample_dir, saved_species(sample_dir))
    if as_json:
        typer.echo(state.model_dump_json(indent=1))
        return
    if state.species_refusal:
        console.print(state.species_refusal)
    for entry in state.models:
        stale = {"": "", "file": " (stale: the sample was normalized again since)",
                 "model": " (stale: the model has changed since)"}[entry.stale_reason]
        console.print(f"[bold]{entry.id}[/bold]: {entry.status}{stale} {entry.computed_at or ''}")
        if entry.reason:
            console.print(f"  {entry.reason}")
        if entry.result is not None:
            console.print_json(json.dumps(entry.result))


@app.command("install-artefact")
def install(
    model: Annotated[str, typer.Argument(help="Model id.")],
    path: Annotated[Path, typer.Argument(help="A local copy of the model's file.")],
) -> None:
    """Copy a model's file into this machine's cache, after checking its SHA-256 against the registry."""
    load_env()
    target = install_artefact(get_model(model), path)
    console.print(f"[green]Installed[/green] {target}")


@app.command("fetch")
def fetch_artefacts(
    model: Annotated[Optional[list[str]], typer.Argument(help="Model ids; default every model whose files are published.")] = None,
) -> None:
    """Download models' published files into this machine's cache, each checked against the registry.

    A file already here is left alone. A model named here whose files are published nowhere is an error; with
    no model named, such models are passed over.
    """
    load_env()
    named = [get_model(model_id) for model_id in model] if model else [
        m for m in MODELS.values() if m.artefacts and all(a.published is not None for a in m.artefacts)]
    failed = False
    for entry in named:
        try:
            fetched = fetch(entry)
        except (FetchFailed, ArtefactMismatch, FileNotFoundError) as exc:
            console.print(f"[red]{entry.id}[/red]: {exc}")
            failed = True
            continue
        for path in fetched:
            console.print(f"[green]Fetched[/green] {path} ({path.stat().st_size} bytes, sha256 {sha256_of(path)})")
        if not fetched:
            console.print(f"{entry.id}: nothing to fetch, its files are here")
    if failed:
        raise typer.Exit(code=1)


@app.command("build-fine-model")
def build_fine_model(
    out: Annotated[Optional[Path], typer.Option(help="Where to write the model file; default its place in the cache.")] = None,
) -> None:
    """Build the fine-population model file from the installed HGDP + 1000 Genomes panel.

    Prints the file's size and SHA-256 and whether they are the registry's. A file that is not the
    registry's is not used by a run: the registry entry names one build.
    """
    load_env()
    artefact = FINE_POPULATION.artefacts[0]
    target = out if out is not None else artefact_path(FINE_POPULATION, artefact)
    panel = fine.load_panel()
    fine.save_fine_model(fine.build_from_panel(panel), target)
    size, digest = target.stat().st_size, sha256_of(target)
    console.print(f"{target}: {size} bytes, sha256 {digest}")
    if (size, digest) == (artefact.size_bytes, artefact.sha256):
        console.print("[green]This is the registry's file.[/green]")
    else:
        console.print(f"[yellow]Not the registry's file[/yellow] ({artefact.size_bytes} bytes, sha256 {artefact.sha256}).")
        raise typer.Exit(code=1)


@app.command("build-ancient-panel")
def build_ancient_panel(
    aadr_dir: Annotated[Path, typer.Argument(
        help="The folder holding AADR v62.0's unpacked Poseidon packages, one folder each.")],
    out: Annotated[Optional[Path], typer.Option(help="Where to write the panel; default its place in the cache.")] = None,
    chain: Annotated[Optional[Path], typer.Option(
        help="GRCh37 to GRCh38 chain file; default the one `pipelines prepare-liftover` fetched.")] = None,
    fasta: Annotated[Optional[Path], typer.Option(
        help="GRCh38 FASTA with contigs named 1 to 22; default the one `pipelines predict fetch-reference` fetched.")] = None,
) -> None:
    """Build the ancient mixture's panel from the Allen Ancient DNA Resource.

    Lifts the 1240K markers to GRCh38, chooses the source people and counts their alleles (about a minute,
    2.5 GB). Prints the file's size and SHA-256 and whether they are the registry's. A file that is not the
    registry's is not used by a run: the registry entry names one build.
    """
    load_env()
    artefact = ANCIENT_MIXTURE.artefacts[0]
    target = out if out is not None else artefact_path(ANCIENT_MIXTURE, artefact)
    packages = [aadr_dir / name for name in ancient_panel.SOURCE_PACKAGES]
    missing = [p.name for p in packages if not p.is_dir()]
    if missing:
        console.print(f"[red]No folder {', '.join(missing)} in {aadr_dir}[/red]")
        raise typer.Exit(code=2)
    built = ancient_panel.build_panel(
        packages, chain if chain is not None else default_liftover_inputs().chain,
        fasta if fasta is not None else resolve_reference_fasta(),
    )
    for step, count in built.lift_counts.items():
        console.print(f"{step}: {count:,}")
    with pl.Config(tbl_rows=-1):
        console.print(built.people.group_by("source", maintain_order=True).agg(
            people=pl.len(), pseudo_haploid=(pl.col("observed_ploidy") == 1).sum()))
    ancient_panel.write_panel(built.panel, target)
    size, digest = target.stat().st_size, sha256_of(target)
    console.print(f"{target}: {built.panel.height:,} sites, {size} bytes, sha256 {digest}")
    if (size, digest) == (artefact.size_bytes, artefact.sha256):
        console.print("[green]This is the registry's file.[/green]")
    else:
        console.print(f"[yellow]Not the registry's file[/yellow] ({artefact.size_bytes} bytes, sha256 {artefact.sha256}).")
        raise typer.Exit(code=1)


@app.command("build-european-model")
def build_european_model(
    data_dir: Annotated[Path, typer.Argument(
        help="The folder of reference genotypes: sites.parquet, G_panel.npy, G_cohort.npy, panel.ids, cohort.ids, "
             "unrelated.ids (scripts/ancestry/european_reference/ makes it).")],
    panel_sample_table: Annotated[Optional[Path], typer.Option(
        help=f"The HGDP + 1000 Genomes sample table; default {european_build.PANEL_SAMPLE_TABLE} in the folder.")] = None,
    out: Annotated[Optional[Path], typer.Option(help="Where to write the model file; default its place in the cache.")] = None,
) -> None:
    """Build the European model's file from the reference genotypes (a minute and a half on 4 cores, 4 GB).

    Prints the people per group, the sites, the temperature and how many reference people the model names
    rightly when each is left out, then the file's size and SHA-256 and whether they are the registry's. A file
    that is not the registry's is not used by a run: the registry entry names one build.
    """
    load_env()
    artefact = EUROPEAN_POPULATION.artefacts[0]
    target = out if out is not None else artefact_path(EUROPEAN_POPULATION, artefact)
    table = panel_sample_table if panel_sample_table is not None else data_dir / european_build.PANEL_SAMPLE_TABLE
    built = european_build.build_from_matrices(data_dir, table)
    model = built.fitted.model
    console.print(f"people per group: {built.people} ({sum(built.people.values())} in all; "
                  f"{built.cohort_kept} of the cohort's {built.cohort_total} are unrelated to the second degree)")
    console.print(f"sites: {built.pruned_sites:,} pruned, {built.outlier_sites} dropped as outliers of the joint "
                  f"call, {model.n_sites:,} in the model")
    console.print(f"prior worth {model.prior_alleles:g} alleles; temperature {model.temperature:.1f}; leading group "
                  f"right for {built.fitted.held_out_accuracy:.3f} of the reference people, each left out in turn")
    european.save_model(model, target)
    size, digest = target.stat().st_size, sha256_of(target)
    console.print(f"{target}: {size} bytes, sha256 {digest}")
    if (size, digest) == (artefact.size_bytes, artefact.sha256):
        console.print("[green]This is the registry's file.[/green]")
    else:
        console.print(f"[yellow]Not the registry's file[/yellow] ({artefact.size_bytes} bytes, sha256 {artefact.sha256}).")
        raise typer.Exit(code=1)


@app.command("build-neanderthal-panel")
def build_neanderthal_panel(
    aadr_dir: Annotated[Path, typer.Argument(
        help="The folder holding AADR v62.0's unpacked Poseidon packages, one folder each.")],
    out: Annotated[Optional[Path], typer.Option(help="Where to write the panel; default its place in the cache.")] = None,
    chain: Annotated[Optional[Path], typer.Option(
        help="GRCh37 to GRCh38 chain file; default the one `pipelines prepare-liftover` fetched.")] = None,
    fasta: Annotated[Optional[Path], typer.Option(
        help="GRCh38 FASTA with contigs named 1 to 22; default the one `pipelines predict fetch-reference` fetched.")] = None,
) -> None:
    """Build the Neanderthal share's panel from the Allen Ancient DNA Resource, and say whether it is the registry's."""
    load_env()
    artefact = NEANDERTHAL_SHARE.artefacts[0]
    target = out if out is not None else artefact_path(NEANDERTHAL_SHARE, artefact)
    missing = [name for name in neanderthal.GENOMES if not (aadr_dir / name).is_dir()]
    if missing:
        console.print(f"[red]No folder {', '.join(missing)} in {aadr_dir}[/red]")
        raise typer.Exit(code=2)
    panel = neanderthal.build_panel(
        aadr_dir, chain if chain is not None else default_liftover_inputs().chain,
        fasta if fasta is not None else resolve_reference_fasta(),
    )
    ancient_panel.write_panel(panel, target)
    size, digest = target.stat().st_size, sha256_of(target)
    console.print(f"{target}: {panel.height:,} sites, {size} bytes, sha256 {digest}")
    if (size, digest) != (artefact.size_bytes, artefact.sha256):
        console.print(f"[yellow]Not the registry's file[/yellow] ({artefact.size_bytes} bytes, sha256 {artefact.sha256}).")
        raise typer.Exit(code=1)
    console.print("[green]This is the registry's file.[/green]")


@app.command("simulate-mixture")
def simulate_mixture(
    markers: Annotated[Path, typer.Option(help="The marker table.")],
    groups: Annotated[str, typer.Option(help="Source groups, comma-separated, as the table's AF_<group> columns.")] = ",".join(mixture.DEFAULT_GROUPS),
    pairs: Annotated[str, typer.Option(help="Pairs to mix, 'a:b,c:d'.")] = "nfe:afr,nfe:eas,nfe:fin,nfe:asj,sas:eas",
    missing: Annotated[str, typer.Option(help="Shares of markers not covered, comma-separated.")] = "0,0.3,0.6",
    replicates: Annotated[int, typer.Option(help="Simulated people per mixture and share.")] = 10,
    seed: Annotated[int, typer.Option(help="Seed.")] = 20261223,
    group_alleles: Annotated[Optional[str], typer.Option(
        help="Alleles genotyped per group, 'afr=41000,mid=290,...': draw people from frequencies with that sampling noise.",
    )] = None,
    output: Annotated[Optional[Path], typer.Option(help="Write the table as CSV here.")] = None,
) -> None:
    """Bias and error of the mixture estimate on people drawn from the marker table itself."""
    chosen = tuple(g.strip() for g in groups.split(",") if g.strip())
    table = mixture.read_markers(markers, chosen)
    pair_list = [tuple(p.split(":")) for p in pairs.split(",") if p]
    mixtures = mixture.scenario_mixtures(chosen, [(a, b) for a, b in pair_list])
    alleles = None if not group_alleles else {k: int(v) for k, v in (item.split("=") for item in group_alleles.split(","))}
    result = mixture.run_simulation(table, chosen, mixtures, tuple(float(x) for x in missing.split(",")), replicates,
                                    seed, group_alleles=alleles)
    with pl.Config(tbl_rows=-1, tbl_cols=-1, float_precision=4):
        console.print(result)
        console.print(
            result.group_by(["absent", "missing"], maintain_order=True).agg(
                worst_bias=pl.col("bias").abs().max(), mean_rmse=pl.col("rmse").mean(),
                worst_error=pl.col("max_abs_error").max(), worst_wrongly_assigned=pl.col("wrongly_assigned").max(),
            ).sort(["absent", "missing"])
        )
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        result.write_csv(output)
