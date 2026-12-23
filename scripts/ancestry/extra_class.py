"""RM23 prototype: add a population to the panel classifier from a multi-sample VCF of real people.

The cohort is not in the panel's PCA. Its people are projected onto the panel exactly as a user is,
and their coordinates become one more class of the classifier (`panel_classifier.py`). Because these
are real genotypes, removing sites here tests the projection on real data, which the panel's own
files (coordinates only) cannot.

- ``dosages``: the cohort's effect-allele counts at the panel's sites, from a VCF already cut down to
  those sites (plain text, GRCh38, `chr`-prefixed or not).
- ``evaluate``: where the cohort lands without its class; k-fold with the class added, the cohort's
  held-out people also with 30 % and 60 % of sites or a chromosome removed; the model file with the
  class.

Run from this folder's parent with the repository's environment:
``uv run python scripts/ancestry/extra_class.py --help``.
"""

import json
from pathlib import Path

import numpy as np
import polars as pl
import typer
from just_vcf.ancestry._projection import standardize

from panel_classifier import (
    CONDITIONS,
    FITTERS,
    MISSING,
    SEED,
    encode,
    fit_temperature,
    fit_whitener,
    keep_mask,
    load_panel,
    log_softmax,
    project_target,
    reference_pca,
    stratified_group_folds,
    write_model,
)

app = typer.Typer(add_completion=False, help=__doc__)
VCF_FIXED = ["#CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO", "FORMAT"]


def genotype_count(cell: str, allele: str) -> float:
    """Copies of ALT number `allele` in one sample cell: -9 for a no-call or any other ALT."""
    alleles = cell.split(":", 1)[0].replace("|", "/").split("/")
    if len(alleles) != 2 or any(a not in ("0", allele) for a in alleles):
        return MISSING
    return float(alleles.count(allele))


@app.command()
def dosages(
    vcf: Path = typer.Argument(..., help="Multi-sample VCF text holding only the panel's positions."),
    out: Path = typer.Option(..., help="The dosage file to write (.npz)."),
    panel_name: str = typer.Option("hgdp_1kg", "--panel"),
    prefix: str = typer.Option("", help="Put before each sample name in the file written."),
) -> None:
    """Effect-allele counts per panel site and person. A position the joint-called file does not list
    is read as reference for everyone (an assumption: jointly called whole genomes); a record that
    did not pass, a no-call, another REF or another ALT is unknown."""
    panel = load_panel(panel_name)
    frame = pl.read_csv(vcf, separator="\t", infer_schema_length=0, quote_char=None)
    samples = [c for c in frame.columns if c not in VCF_FIXED]
    sites = panel.model.sites.with_row_index("site").select(
        "site", pl.col("chrom").cast(pl.String), pl.col("pos").cast(pl.Int64), "ref_allele", "effect_allele"
    )
    rows = (
        frame.with_columns(pl.col("#CHROM").str.replace("^chr", "").alias("chrom"), pl.col("POS").cast(pl.Int64).alias("pos"))
        .join(sites, on=["chrom", "pos"], how="inner")
        .sort("site")
    )
    matrix = np.zeros((sites.height, len(samples)), dtype=np.float32)
    listed = np.zeros(sites.height, dtype=bool)
    unusable = 0
    for row in rows.iter_rows(named=True):
        site = int(row["site"])
        alts = row["ALT"].split(",")
        usable = (
            row["FILTER"] in ("PASS", ".") and row["REF"] == row["ref_allele"] and row["effect_allele"] in alts
            and not listed[site]
        )
        if listed[site]:
            continue
        listed[site] = True
        if not usable:
            matrix[site] = MISSING
            unusable += 1
            continue
        allele = str(alts.index(row["effect_allele"]) + 1)
        matrix[site] = [genotype_count(row[s], allele) for s in samples]
    out.parent.mkdir(parents=True, exist_ok=True)
    absent_as_missing = matrix.copy()
    absent_as_missing[~listed] = MISSING
    np.savez_compressed(out, dosage=matrix, dosage_absent_missing=absent_as_missing, listed=listed,
                        samples=np.array([prefix + s for s in samples]), panel=panel_name)
    typer.echo(json.dumps({
        "panel": panel_name, "people": len(samples), "sites_panel": sites.height, "sites_listed": int(listed.sum()),
        "sites_listed_unusable": unusable, "sites_absent_read_as_reference": int((~listed).sum()),
        "unknown_share_of_cells": round(float((matrix == MISSING).mean()), 4),
    }, indent=1))


def summarise(probabilities: np.ndarray, names: list[str], top: int = 8) -> dict:
    mean = probabilities.mean(axis=0)
    values, counts = np.unique(probabilities.argmax(axis=1), return_counts=True)
    return {
        "mean_distribution": {names[int(i)]: round(float(mean[int(i)]), 3) for i in np.argsort(-mean)[:top]},
        "leading_label_counts": {names[int(v)]: int(c) for v, c in sorted(zip(values, counts, strict=True), key=lambda vc: -vc[1])},
    }


@app.command()
def evaluate(
    dosage_file: Path = typer.Argument(..., help="The file `dosages` wrote."),
    out: Path = typer.Option(..., help="Directory for the result JSON and the model file."),
    label: str = typer.Option("Ukrainian"),
    superpop: str = typer.Option("EUR"),
    dim: int = typer.Option(20),
    method: str = typer.Option("logistic_prior"),
    folds: int = typer.Option(5),
) -> None:
    """The cohort against the panel classifier, without and with its own class."""
    stored = np.load(dosage_file)
    panel = load_panel(str(stored["panel"]))
    base = panel.model.pca
    pca = reference_pca(base, np.asarray(base.s), base.V, base.U, dim)
    dosage = stored["dosage"].astype(np.float64)
    n_cohort = dosage.shape[1]
    rng = np.random.default_rng(SEED)
    coords = {condition: np.zeros((n_cohort, dim)) for condition in CONDITIONS}
    for j in range(n_cohort):
        target = dosage[:, j].reshape((-1, 1)).copy()
        known = target[:, 0] != MISSING
        standardize(target, pca.mean, pca.std, miss=MISSING)
        for condition in CONDITIONS:
            keep = known & keep_mask(condition, panel.chroms, rng)
            coords[condition][j] = project_target(pca, target[:, 0], keep, restricted=True)

    X_panel = pca.pcs_ref
    labels_panel = np.array([str(p) for p in panel.model.populations.tolist()])
    supers_panel = np.array([str(s) for s in panel.model.superpops.tolist()])
    groups_panel = np.arange(panel.n_people)
    result: dict = {"panel": panel.name, "dim": dim, "method": method, "cohort": label, "people": n_cohort}

    names, y = encode(labels_panel)
    temperature = fit_temperature(method, X_panel, y, groups_panel, len(names), SEED)
    without = FITTERS[method](X_panel, y, len(names))
    result["without_its_class"] = {
        condition: summarise(np.exp(log_softmax(without(coords[condition]) / temperature)), names) for condition in CONDITIONS
    }

    X_all = np.vstack([X_panel, coords["all_sites"]])
    labels_all = np.concatenate([labels_panel, np.full(n_cohort, label)])
    supers_all = np.concatenate([supers_panel, np.full(n_cohort, superpop)])
    groups_all = np.arange(X_all.shape[0])
    names2, y2 = encode(labels_all)
    cohort_class = names2.index(label)
    fold_of = stratified_group_folds(y2, groups_all, folds, SEED)
    is_cohort = np.arange(X_all.shape[0]) >= panel.n_people
    held_panel = np.zeros((panel.n_people, len(names2)))
    held_panel_before = np.zeros((panel.n_people, len(names)))
    held_cohort = {condition: np.zeros((n_cohort, len(names2))) for condition in CONDITIONS}
    for fold in range(folds):
        train = fold_of != fold
        test_panel = np.flatnonzero(~train & ~is_cohort)
        test_cohort = np.flatnonzero(~train & is_cohort) - panel.n_people
        t = fit_temperature(method, X_all[train], y2[train], groups_all[train], len(names2), SEED + fold)
        model = FITTERS[method](X_all[train], y2[train], len(names2))
        held_panel[test_panel] = np.exp(log_softmax(model(X_panel[test_panel]) / t))
        for condition in CONDITIONS:
            held_cohort[condition][test_cohort] = np.exp(log_softmax(model(coords[condition][test_cohort]) / t))
        train_panel = train[: panel.n_people]
        t0 = fit_temperature(method, X_panel[train_panel], y[train_panel], groups_panel[train_panel], len(names), SEED + fold)
        before = FITTERS[method](X_panel[train_panel], y[train_panel], len(names))
        held_panel_before[test_panel] = np.exp(log_softmax(before(X_panel[test_panel]) / t0))

    with_class: dict = {}
    for condition in CONDITIONS:
        p = held_cohort[condition]
        order = np.argsort(-p, axis=1)
        with_class[condition] = {
            "top1": round(float((order[:, 0] == cohort_class).mean()), 3),
            "top3": round(float((order[:, :3] == cohort_class).any(axis=1).mean()), 3),
            "mean_probability_of_own": round(float(p[:, cohort_class].mean()), 3),
            **summarise(p, names2),
        }
    y_panel2 = y2[: panel.n_people]
    called_cohort = held_panel.argmax(axis=1) == cohort_class
    values, counts = np.unique(labels_panel[called_cohort], return_counts=True)
    result["with_its_class"] = {
        "cohort_held_out": with_class,
        "panel_people_called_cohort": {str(v): int(c) for v, c in zip(values, counts, strict=True)},
        "panel_people_mean_probability_of_cohort_by_population": {
            name: round(float(held_panel[labels_panel == name, cohort_class].mean()), 3)
            for name in sorted(set(labels_panel[supers_panel == superpop].tolist()))
        },
        "panel_top1_with_class": round(float((held_panel.argmax(axis=1) == y_panel2).mean()), 4),
        "panel_top1_without_class": round(float((held_panel_before.argmax(axis=1) == y).mean()), 4),
    }
    whiten = fit_whitener(X_panel, y, len(names))
    spread = {
        name: float(np.sqrt(np.square(whiten(X_panel[labels_panel == name]) - whiten(X_panel[labels_panel == name]).mean(axis=0)).sum(axis=1).mean()))
        for name in sorted(set(labels_panel[supers_panel == superpop].tolist()))
    }
    cohort_white = whiten(coords["all_sites"])
    result["rms_distance_to_own_centroid_whitened"] = {
        label: round(float(np.sqrt(np.square(cohort_white - cohort_white.mean(axis=0)).sum(axis=1).mean())), 2),
        **{name: round(value, 2) for name, value in spread.items()},
    }
    out.mkdir(parents=True, exist_ok=True)
    model_path = out / f"model_{panel.name}_d{dim}_{method}_with_{label.lower()}.npz"
    write_model(model_path, panel.name, dim, method, X_all, labels_all, supers_all, groups_all)
    result["model_bytes"] = model_path.stat().st_size
    (out / f"extra_class_{label.lower()}_{panel.name}_d{dim}_{method}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    typer.echo(json.dumps(result, indent=1))


if __name__ == "__main__":
    app()
