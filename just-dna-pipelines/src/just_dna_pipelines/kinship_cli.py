"""``pipelines kinship``: relatedness between samples and family labels from the command line (docs/KINSHIP.md)."""

import time
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table

from just_dna_pipelines.ancestry.cli import saved_species
from just_dna_pipelines.annotation.annotation_runner import ensure_dagster_home
from just_dna_pipelines.annotation.resources import get_user_output_dir
from just_dna_pipelines.family import FamilyLabels, parse_pedigree
from just_dna_pipelines.kinship import cohort_kinship, read_regions, with_labels
from just_dna_pipelines.lite_mcp import kinship_ops
from just_dna_pipelines.runtime import load_env

app = typer.Typer(name="kinship", help="How samples are related, by their DNA, beside their family labels.",
                  no_args_is_help=True)
console = Console()


def _sample_id(sample_dir: Path) -> Optional[str]:
    """``user/sample`` for a sample folder of this installation, else None (a folder elsewhere has no labels)."""
    resolved = sample_dir.resolve()
    if resolved.parent.parent != get_user_output_dir().resolve():
        return None
    return f"{resolved.parent.name}/{resolved.name}"


@app.command("pairs")
def pairs(
    sample_dirs: Annotated[list[Path], typer.Argument(help="Two or more sample folders, each holding the "
                                                      "normalized file")],
    label: Annotated[Optional[list[str]], typer.Option("--label", "-l", help="A name per sample, in order")] = None,
    regions: Annotated[Optional[Path], typer.Option(help="The capture kit's targets as a BED file, for exomes; "
                                                    "a run with it is not cached")] = None,
    force: Annotated[bool, typer.Option(help="Estimate again the pairs already stored")] = False,
) -> None:
    """Estimate the kinship of every pair (KING-robust) and print it beside what the samples' family labels say.

    A relatedness estimate from the files and a check against swapped files; not a paternity test.
    """
    load_env()
    if len(sample_dirs) < 2:
        raise typer.BadParameter("give two or more sample folders")
    if label and len(label) != len(sample_dirs):
        raise typer.BadParameter("one --label per sample folder")
    names = list(label) if label else [d.name for d in sample_dirs]
    started = time.monotonic()
    estimated = cohort_kinship(sample_dirs, names=names, species=[saved_species(d) for d in sample_dirs],
                               regions=read_regions(regions) if regions else None, force=force)
    ids = [_sample_id(d) for d in sample_dirs]
    labels: dict[str, FamilyLabels] = {}
    if all(ids):
        ensure_dagster_home()
        labels = kinship_ops.family_labels([i for i in ids if i])
    shown = with_labels(estimated, [i or n for i, n in zip(ids, names)], labels)
    table = Table("A", "B", "kinship", "IBS0", "sites", "DNA says", "labels say", "agreement")
    for pair in shown:
        table.add_row(
            pair.a, pair.b,
            "" if pair.kinship is None else f"{pair.kinship:.4f}", "" if pair.ibs0 is None else f"{pair.ibs0:.5f}",
            f"{pair.sites:,}" if pair.sites else "",
            pair.estimated_relation_words or f"{pair.status.replace('_', ' ')}: {pair.reason}",
            pair.expected_relation_words or "no label", pair.agreement.replace("_", " "))
    console.print(table)
    for note in dict.fromkeys(n for p in shown for n in p.notes):
        console.print(f"note: {note}")
    console.print(f"{len(shown)} pairs of {len(sample_dirs)} samples in {time.monotonic() - started:.1f} s")
    if any(p.agreement == "disagrees" for p in shown):
        for pair in shown:
            if pair.agreement == "disagrees":
                console.print(f"[bold red]{pair.a} and {pair.b}: {pair.agreement_words}[/bold red]")
        raise typer.Exit(code=1)


@app.command("import-pedigree")
def import_pedigree(
    pedigree: Annotated[Path, typer.Argument(help="A PLINK .fam, .ped or .psam file")],
    user: Annotated[str, typer.Option("--user", "-u", help="The user whose samples the file names")],
) -> None:
    """Label a user's samples from a pedigree file: family id, role, and the father's and mother's samples.

    A person is matched to the sample of that name, else of that subject id, else the one sample whose name
    starts with the id and a dot; a person with two candidate samples is left unlabelled and named.
    """
    load_env()
    ensure_dagster_home()
    result = kinship_ops.import_pedigree(user, parse_pedigree(pedigree.read_text(encoding="utf-8")))
    for individual, sample_id in result.labelled.items():
        console.print(f"{individual}: labelled {sample_id}")
    for individual, why in result.unmatched.items():
        console.print(f"[yellow]{individual}: not labelled, {why}[/yellow]")
    if not result.labelled:
        raise typer.Exit(code=1)
