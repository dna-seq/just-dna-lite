"""The child process of a validation instance (`validation.instance`): install its modules, or annotate one file.

Run as `python -m just_dna_pipelines.validation.instance_worker` with the instance's folders in the environment.
`annotate` is `uv run pipelines annotate` without the console output: the same request, the same
`annotation_runner.run_annotation`, and a record of the outcome written where the parent reads it.
"""

from pathlib import Path
from typing import Optional

import typer
from dagster import DagsterInstance

from just_dna_pipelines.annotation.annotation_runner import AnnotationRequest, ensure_dagster_home, run_annotation
from just_dna_pipelines.annotation.resources import ensure_vcf_in_user_input_dir
from just_dna_pipelines.module_store import install_default_modules
from just_dna_pipelines.prs_files import normalize_pgs_ids
from just_dna_pipelines.runtime import load_env
from just_dna_pipelines.validation.instance import RunRecord

app = typer.Typer(no_args_is_help=True, add_completion=False)


@app.command("install")
def install() -> None:
    """Install the default modules into this instance from the module store."""
    load_env()
    report = install_default_modules()
    for kind in ("installed", "present", "declined", "failed"):
        typer.echo(f"{kind}: {', '.join(report[kind])}")
    raise typer.Exit(1 if report["failed"] and not (report["installed"] or report["present"]) else 0)


@app.command("annotate")
def annotate(
    vcf: Path = typer.Argument(..., help="The file to annotate."),
    user: str = typer.Option(..., "--user"),
    record: Path = typer.Option(..., "--record", help="Where to write the run's record."),
    module: Optional[list[str]] = typer.Option(None, "--module", help="Modules to run; default: every module discovered."),
    pgs: Optional[list[str]] = typer.Option(None, "--pgs", help="PGS Catalog scores for the report to compute."),
) -> None:
    load_env()
    ensure_dagster_home()
    # Imported here as `pipelines annotate` does: building the definitions runs module discovery.
    from just_dna_pipelines.annotation.definitions import defs
    from just_dna_pipelines.annotation.hf_modules import DISCOVERED_MODULES

    wanted = list(module or DISCOVERED_MODULES)
    unknown = sorted(set(wanted) - set(DISCOVERED_MODULES))
    placed = ensure_vcf_in_user_input_dir(vcf.resolve(), user, log=None)
    request = AnnotationRequest(vcf_path=placed, user_name=user, modules=wanted, source_tag="validation",
                                pgs_ids=normalize_pgs_ids(pgs or []))
    if unknown:
        # `validate_modules` would drop an unknown name without a word, and the check would read "nothing found".
        result = RunRecord(sample=request.sample_name, user=user, vcf=str(vcf), success=False, sample_output_dir="",
                           error=f"module(s) not installed in this instance: {', '.join(unknown)}")
    else:
        outcome = run_annotation(request, DagsterInstance.get(), defs)
        result = RunRecord(sample=request.sample_name, user=user, vcf=str(vcf), success=outcome.success,
                           sample_output_dir=outcome.sample_output_dir, error=outcome.error,
                           skipped_modules=outcome.skipped_modules, failed_modules=outcome.failed_modules,
                           report_path=outcome.report_path, started_at=outcome.started_at,
                           finished_at=outcome.finished_at)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(result.model_dump_json(indent=1), encoding="utf-8")
    raise typer.Exit(0 if result.success else 1)


if __name__ == "__main__":
    app()
