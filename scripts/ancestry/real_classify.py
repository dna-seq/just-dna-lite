"""RM23: fine-population models scored on held-out people projected from their real genotypes.

Reads the fold files `real_genotypes.py project` wrote. Every model's temperature is cross-fitted: the
people of one fold are scaled by the temperature that minimises the log loss of the other folds'
held-out predictions.

Models:

- ``vote``: today's rule, the share of the 20 nearest reference people in unwhitened coordinates.
- ``gaussian`` / ``logistic`` / ``weighted_vote``: `panel_classifier.py`'s, on 10 to 60 coordinates.
- ``two_stage``: the broad group from the 20-coordinate Gaussian, then a Gaussian on 20 coordinates of
  a PCA built from that broad group's people alone.
- ``frequency``: a direct genotype model. Each population's allele counts with a Beta prior centred on
  its broad group's frequency give a beta-binomial probability of the person's genotype at every site
  (Rannala and Mountain's assignment test); sites are treated as independent. A missing site is left
  out of the sum, so nothing is projected or filled.

- ``cv``: the accuracy table, per-population rows and the confusion among one broad group.
- ``cohort``: the same with an extra cohort as one more class, and the checks for a batch effect that
  need a classifier.
- ``final``: fit on everyone and read single samples.

Run from this folder: ``uv run python real_classify.py --help``.
"""

import json
import re
from pathlib import Path
from typing import Optional

import numpy as np
import typer

from panel_classifier import (
    FITTERS,
    MISSING,
    SAME_POPULATION,
    SEED,
    Panel,
    fit_gaussian,
    fit_whitener,
    load_panel,
    log_softmax,
    merged,
    per_population,
    pooled,
    score,
    stratified_group_folds,
)
from real_genotypes import LEVELS, SUB_VIEW, TEMPERATURE_GRID, VIEWS, panel_folds, panel_genotypes, random_keep, superpop_names

app = typer.Typer(add_completion=False, help=__doc__)

PC_MODELS: list[tuple[str, str, str]] = [
    ("vote", "knn_plain", "d10"), ("vote", "knn_plain", "d20"),
    ("gaussian", "gaussian_prior", "d10"), ("gaussian", "gaussian_prior", "d20"),
    ("gaussian", "gaussian_prior", "d30"), ("gaussian", "gaussian_prior", "d60"),
    ("logistic", "logistic_prior", "d20"), ("logistic", "logistic_prior", "d30"), ("logistic", "logistic_prior", "d60"),
    ("weighted_vote", "knn_weighted", "d20"), ("weighted_vote", "knn_weighted", "d30"),
]
PRIOR_PEOPLE = 2.0
"""Strength of the frequency model's prior, in people of the broad group."""
ONE_THOUSAND_GENOMES = re.compile(r"^[A-Z]{3}$")


def nll(logits: np.ndarray, y: np.ndarray, temperature: float) -> float:
    return float(-log_softmax(logits / temperature)[np.arange(y.shape[0]), y].mean())


def best_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    return float(TEMPERATURE_GRID[int(np.argmin([nll(logits, y, t) for t in TEMPERATURE_GRID]))])


def cross_fitted(logits: np.ndarray, y: np.ndarray, fold_of: np.ndarray, usable: np.ndarray, fixed: Optional[float] = None) -> tuple[np.ndarray, float]:
    """Probabilities with each fold's temperature fitted on the other folds' held-out people, and the
    temperature fitted on everyone (the one a model trained on everyone would carry)."""
    probabilities = np.zeros_like(logits)
    for fold in np.unique(fold_of).tolist():
        mine = fold_of == fold
        temperature = fixed if fixed is not None else best_temperature(logits[~mine & usable], y[~mine & usable])
        probabilities[mine] = np.exp(log_softmax(logits[mine] / temperature))
    return probabilities, fixed if fixed is not None else best_temperature(logits[usable], y[usable])


def group_log_softmax(raw: np.ndarray, group_of_class: np.ndarray) -> np.ndarray:
    out = np.zeros_like(raw)
    for group in np.unique(group_of_class).tolist():
        members = group_of_class == group
        out[:, members] = log_softmax(raw[:, members])
    return out


class Problem:
    """The panel's people, labels and folds, optionally with a cohort as one more class at the end."""

    def __init__(self, panel: Panel, genotypes: Path, kinship: Path, folds_dir: Path, folds: int,
                 cohort: Optional[Path] = None, cohort_kinship: Optional[Path] = None, cohort_label: str = "Ukrainian",
                 cohort_superpop: str = "EUR", cohort_variant: str = "dosage_absent_missing") -> None:
        self.panel = panel
        self.G, columns, _ = panel_genotypes(genotypes, panel)
        self.fold_of, self.groups, self.names, self.y = panel_folds(panel, columns, kinship, folds)
        self.files = [np.load(folds_dir / f"fold_{fold}.npz") for fold in range(folds)]
        for fold, file in enumerate(self.files):
            if not np.array_equal(file["test_idx"], np.flatnonzero(self.fold_of == fold)):
                raise typer.BadParameter(f"fold {fold} on disk was cut from other folds than these")
        self.supers = superpop_names(panel)
        self.superpop_of_person = np.array([str(s) for s in panel.model.superpops.tolist()])
        self.n_panel = panel.n_people
        self.cohort_variant = cohort_variant
        self.D: Optional[np.ndarray] = None
        if cohort is not None:
            stored = np.load(cohort)
            self.D = stored[cohort_variant].astype(np.int8)
            self.D_known_mask = stored["dosage_absent_missing"] != MISSING
            m = self.D.shape[1]
            cohort_groups = np.load(cohort_kinship)["groups"] if cohort_kinship is not None else np.arange(m)
            self.cohort_fold = stratified_group_folds(np.zeros(m, dtype=np.int64), cohort_groups, folds, SEED)
            self.names = [*self.names, cohort_label]
            self.y = np.concatenate([self.y, np.full(m, len(self.names) - 1)])
            self.fold_of = np.concatenate([self.fold_of, self.cohort_fold])
            self.superpop_of_person = np.concatenate([self.superpop_of_person, np.full(m, cohort_superpop)])
        self.n = self.y.shape[0]
        self.n_classes = len(self.names)
        self.super_of_class = np.array([
            self.supers.index(str(self.superpop_of_person[self.y == c][0])) for c in range(self.n_classes)
        ])
        counts = np.bincount(self.y, minlength=self.n_classes)
        self.scorable = counts[self.y] > 1

    def split(self, fold: int) -> tuple[np.ndarray, np.ndarray]:
        return np.flatnonzero(self.fold_of != fold), np.flatnonzero(self.fold_of == fold)

    def coordinates(self, fold: int, view: str, condition: str) -> tuple[np.ndarray, np.ndarray]:
        """Training and held-out coordinates of one fold, in the order of `split`."""
        file = self.files[fold]
        train, test = file["train_coords"][:, : VIEWS[view][0]].astype(np.float64), file[f"test_{condition}_{view}"].astype(np.float64)
        if self.D is not None:
            cohort = file[f"cohort_{self.cohort_variant}_restricted_{view}"].astype(np.float64)
            train = np.vstack([train, cohort[self.cohort_fold != fold]])
            test = np.vstack([test, cohort[self.cohort_fold == fold]])
        return train, test

    def sub_coordinates(self, fold: int, condition: str) -> tuple[dict[str, tuple[np.ndarray, np.ndarray]], np.ndarray]:
        """Per broad group: its training people (indices into everyone) and their coordinates in the
        group's own PCA; and every held-out person's coordinates in each group's PCA."""
        file = self.files[fold]
        test = file[f"subtest_{condition}"].astype(np.float64)
        train: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for index, name in enumerate(self.supers):
            people, coords = file[f"sub_train_idx_{name}"], file[f"sub_train_coords_{name}"].astype(np.float64)
            if self.D is not None and str(self.superpop_of_person[-1]) == name:
                mine = np.flatnonzero(self.cohort_fold != fold)
                people = np.concatenate([people, self.n_panel + mine])
                coords = np.vstack([coords, file[f"cohort_{self.cohort_variant}_sub"][mine, index].astype(np.float64)])
            train[name] = (people, coords)
        if self.D is not None:
            test = np.concatenate([test, file[f"cohort_{self.cohort_variant}_sub"][self.cohort_fold == fold].astype(np.float64)])
        return train, test


def pc_logits(problem: Problem, fitter: str, view: str, condition: str, columns: Optional[slice] = None) -> np.ndarray:
    held = np.zeros((problem.n, problem.n_classes))
    for fold in range(len(problem.files)):
        train, test = problem.split(fold)
        X, Q = problem.coordinates(fold, view, condition)
        if columns is not None:
            X, Q = X[:, columns], Q[:, columns]
        held[test] = FITTERS[fitter](X, problem.y[train], problem.n_classes)(Q)
    return held


def two_stage_parts(problem: Problem, condition: str, broad_probabilities: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Log probability of each class's broad group per person (from the broad model's probabilities),
    and the raw logits of the within-group Gaussians, each class filled from its own group's model."""
    broad = np.log(np.maximum(pooled(broad_probabilities, problem.super_of_class, len(problem.supers)), 1e-12))
    raw = np.zeros((problem.n, problem.n_classes))
    for fold in range(len(problem.files)):
        _, test = problem.split(fold)
        train, Q = problem.sub_coordinates(fold, condition if f"subtest_{condition}" in problem.files[fold] else "all")
        for index, name in enumerate(problem.supers):
            people, coords = train[name]
            classes = np.flatnonzero(problem.super_of_class == index)
            local = np.searchsorted(classes, problem.y[people])
            raw[np.ix_(test, classes)] = fit_gaussian(coords, local, classes.shape[0], panel_prior=True)(Q[:, index, :])
    return broad[:, problem.super_of_class], raw


def two_stage_logits(broad: np.ndarray, raw: np.ndarray, super_of_class: np.ndarray, temperature: float) -> np.ndarray:
    return broad + group_log_softmax(raw / temperature, super_of_class)


def two_stage(problem: Problem, condition: str, broad_condition: Optional[str] = None) -> tuple[np.ndarray, float, float]:
    """Probabilities of the two-stage model; the within-group temperature is cross-fitted."""
    broad_logits = pc_logits(problem, "gaussian_prior", "d20", broad_condition or condition)
    broad_probabilities, broad_temperature = cross_fitted(broad_logits, problem.y, problem.fold_of, problem.scorable)
    broad, raw = two_stage_parts(problem, condition, broad_probabilities)

    def loss(rows: np.ndarray, temperature: float) -> float:
        logits = two_stage_logits(broad[rows], raw[rows], problem.super_of_class, temperature)
        return float(-logits[np.arange(rows.sum()), problem.y[rows]].mean())

    probabilities = np.zeros_like(raw)
    for fold in np.unique(problem.fold_of).tolist():
        mine = problem.fold_of == fold
        others = ~mine & problem.scorable
        temperature = float(TEMPERATURE_GRID[int(np.argmin([loss(others, t) for t in TEMPERATURE_GRID]))])
        probabilities[mine] = np.exp(two_stage_logits(broad[mine], raw[mine], problem.super_of_class, temperature))
    overall = float(TEMPERATURE_GRID[int(np.argmin([loss(problem.scorable, t) for t in TEMPERATURE_GRID]))])
    return probabilities / probabilities.sum(axis=1, keepdims=True), broad_temperature, overall


def frequency_tables(G: np.ndarray, y: np.ndarray, n_classes: int, super_of_class: np.ndarray, prior_people: float) -> np.ndarray:
    """Log beta-binomial probability of genotype 0, 1, 2 per site and class (3 x sites x classes)."""
    onehot = np.zeros((y.shape[0], n_classes), dtype=np.float32)
    onehot[np.arange(y.shape[0]), y] = 1.0
    known = G != int(MISSING)
    alt = np.where(known, G, 0).astype(np.float32) @ onehot
    total = 2.0 * (known.astype(np.float32) @ onehot)
    membership = np.zeros((n_classes, int(super_of_class.max()) + 1), dtype=np.float32)
    membership[np.arange(n_classes), super_of_class] = 1.0
    broad = ((alt @ membership + 0.5) / (total @ membership + 1.0))[:, super_of_class]
    a = alt + 2.0 * prior_people * broad
    b = (total - alt) + 2.0 * prior_people * (1.0 - broad)
    norm = np.log(a + b) + np.log(a + b + 1.0)
    return np.stack([np.log(b) + np.log(b + 1.0) - norm, np.log(2.0) + np.log(a) + np.log(b) - norm, np.log(a) + np.log(a + 1.0) - norm])


def frequency_score(tables: np.ndarray, genotypes: np.ndarray, keep: np.ndarray) -> np.ndarray:
    """Logits (people x classes) per thousand sites used: the summed log probability of each person's
    known, kept genotypes (sites x people) under each class."""
    used = keep & (genotypes != int(MISSING))
    total = np.zeros((genotypes.shape[1], tables.shape[2]), dtype=np.float64)
    for value in (0, 1, 2):
        total += ((genotypes == value) & used).astype(np.float32).T @ tables[value]
    return total / np.maximum(used.sum(axis=0), 1)[:, None] * 1000.0


def frequency_logits(problem: Problem, level: int, prior_people: float = PRIOR_PEOPLE, cohort_mask: bool = False) -> np.ndarray:
    held = np.zeros((problem.n, problem.n_classes))
    n_sites = problem.G.shape[0]
    everyone = problem.G if problem.D is None else np.concatenate([problem.G, problem.D], axis=1)
    for fold in range(len(problem.files)):
        train, test = problem.split(fold)
        tables = frequency_tables(everyone[:, train], problem.y[train], problem.n_classes, problem.super_of_class, prior_people)
        keep = np.ones((n_sites, test.shape[0]), dtype=bool)
        panel_rows = test < problem.n_panel
        if level:
            keep = np.stack([random_keep(int(person), level, n_sites) for person in test.tolist()], axis=1)
        if cohort_mask:
            donors = problem.files[fold]["cohortmask_donor"]
            keep[:, panel_rows] = problem.D_known_mask[:, donors]
        held[test] = frequency_score(tables, everyone[:, test], keep)
    return held


def confusion(probabilities: np.ndarray, y: np.ndarray, names: list[str], rows: list[str]) -> dict[str, dict[str, int]]:
    """For each named true population: how many of its people got each leading label."""
    called = probabilities.argmax(axis=1)
    out: dict[str, dict[str, int]] = {}
    for name in rows:
        values, counts = np.unique(called[y == names.index(name)], return_counts=True)
        out[name] = {names[int(v)]: int(c) for v, c in sorted(zip(values, counts, strict=True), key=lambda vc: -vc[1])}
    return out


def summary(problem: Problem, probabilities: np.ndarray, rows: Optional[np.ndarray] = None) -> dict:
    keep = problem.scorable if rows is None else problem.scorable & rows
    entry = score(probabilities[keep], problem.y[keep], problem.names, problem.superpop_of_person[keep])
    entry.pop("reliability_merged")
    return entry


def evaluate(problem: Problem, probabilities: np.ndarray, detail: bool) -> dict:
    in_1000g = np.array([bool(ONE_THOUSAND_GENOMES.match(problem.names[c])) for c in problem.y.tolist()])
    entry = summary(problem, probabilities)
    entry["people_of_1000_genomes"] = {k: v for k, v in summary(problem, probabilities, in_1000g).items()
                                       if k in ("n", "top1", "top3", "top1_same_population_merged", "superpopulation_top1")}
    european = problem.superpop_of_person == "EUR"
    entry["europeans"] = {k: v for k, v in summary(problem, probabilities, european).items()
                          if k in ("n", "top1", "top3", "top1_same_population_merged")}
    if detail:
        keep = problem.scorable
        entry["per_population"] = per_population(probabilities[keep], problem.y[keep], problem.names, problem.superpop_of_person[keep])
        rows = sorted({problem.names[c] for c in problem.y[european].tolist()})
        entry["european_confusion"] = confusion(probabilities, problem.y, problem.names, rows)
    return entry


def all_models(problem: Problem, conditions: list[str], detail_for: tuple[str, ...]) -> tuple[dict, dict[str, np.ndarray]]:
    """Every model under every condition: scores, and the probabilities under the first condition."""
    results: dict[str, dict] = {}
    kept: dict[str, np.ndarray] = {}
    temperatures: dict[str, float] = {}
    for condition in conditions:
        level = int(condition.rsplit("_", 1)[1]) if condition[-2:].isdigit() else 0
        for family, fitter, view in PC_MODELS:
            if f"test_{condition}_{view}" not in problem.files[0]:
                continue
            logits = pc_logits(problem, fitter, view, condition)
            probabilities, temperature = cross_fitted(logits, problem.y, problem.fold_of, problem.scorable, fixed=1.0 if family == "vote" else None)
            key = f"{family}_{view}"
            results.setdefault(key, {})[condition] = evaluate(problem, probabilities, condition in detail_for)
            if condition == conditions[0]:
                kept[key], temperatures[key] = probabilities, temperature
        if f"subtest_{condition}" in problem.files[0]:
            probabilities, _, temperature = two_stage(problem, condition)
            results.setdefault("two_stage", {})[condition] = evaluate(problem, probabilities, condition in detail_for)
            if condition == conditions[0]:
                kept["two_stage"], temperatures["two_stage"] = probabilities, temperature
        if not condition.startswith("meanfill"):
            for prior in (PRIOR_PEOPLE, 0.5, 8.0):
                if prior != PRIOR_PEOPLE and condition != conditions[0]:
                    continue
                probabilities, temperature = cross_fitted(frequency_logits(problem, level, prior), problem.y, problem.fold_of, problem.scorable)
                key = "frequency" if prior == PRIOR_PEOPLE else f"frequency_prior_{prior:g}"
                results.setdefault(key, {})[condition] = evaluate(problem, probabilities, condition in detail_for)
                if condition == conditions[0]:
                    kept[key], temperatures[key] = probabilities, temperature
        typer.echo(f"{condition} done")
    results["temperatures"] = temperatures
    return results, kept


def print_table(results: dict, conditions: list[str]) -> None:
    for key, by_condition in results.items():
        if key == "temperatures":
            continue
        for condition in conditions:
            if condition in by_condition:
                e = by_condition[condition]
                typer.echo(f"{key:24s} {condition:14s} n {e['n']} top1 {e['top1']:.3f} merged {e['top1_same_population_merged']:.3f} "
                           f"top3 {e['top3_same_population_merged']:.3f} super {e['superpopulation_top1']:.3f} "
                           f"logloss {e['log_loss_merged']:.2f} ece {e['ece_merged']:.3f} | 1000G top1 {e['people_of_1000_genomes']['top1']:.3f} "
                           f"| EUR top1 {e['europeans']['top1']:.3f}")


@app.command()
def cv(
    genotypes: Path = typer.Argument(...),
    kinship: Path = typer.Option(...),
    folds_dir: Path = typer.Option(..., help="Where `real_genotypes.py project` wrote the folds."),
    out: Path = typer.Option(..., help="The result JSON."),
    folds: int = typer.Option(5),
    panel_name: str = typer.Option("hgdp_1kg", "--panel"),
) -> None:
    """The accuracy table on the panel's people, every model and condition."""
    problem = Problem(load_panel(panel_name), genotypes, kinship, folds_dir, folds)
    conditions = ["all", *[f"restricted_{level}" for level in LEVELS], *[f"meanfill_{level}" for level in LEVELS]]
    results, kept = all_models(problem, conditions, detail_for=("all",))
    sizes = np.bincount(problem.groups)
    results["setup"] = {
        "people": problem.n, "labels": problem.n_classes, "folds": folds,
        "people_scored": int(problem.scorable.sum()),
        "people_in_a_family_group": int((sizes[problem.groups] > 1).sum()),
        "family_groups_split_across_folds": int(sum(np.unique(problem.fold_of[problem.groups == g]).shape[0] > 1 for g in np.flatnonzero(sizes > 1))),
        "same_population_labels": SAME_POPULATION,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    np.savez_compressed(out.with_suffix(".probabilities.npz"), y=problem.y, names=np.array(problem.names), fold_of=problem.fold_of, **kept)
    print_table(results, conditions)


def cohort_report(problem: Problem, probabilities: np.ndarray) -> dict:
    cohort_class = problem.n_classes - 1
    called = probabilities.argmax(axis=1)
    is_cohort = np.arange(problem.n) >= problem.n_panel
    panel_called = problem.y[~is_cohort & (called == cohort_class)]
    values, counts = np.unique(panel_called, return_counts=True)
    values_c, counts_c = np.unique(called[is_cohort], return_counts=True)
    panel_rows = ~is_cohort & problem.scorable
    european = (problem.superpop_of_person == "EUR") & ~is_cohort
    return {
        "cohort_n": int(is_cohort.sum()),
        "cohort_called_cohort": int((called[is_cohort] == cohort_class).sum()),
        "cohort_mean_probability_of_own": round(float(probabilities[is_cohort, cohort_class].mean()), 3),
        "cohort_called": {problem.names[int(v)]: int(c) for v, c in sorted(zip(values_c, counts_c, strict=True), key=lambda vc: -vc[1])},
        "panel_people_called_cohort": {problem.names[int(v)]: int(c) for v, c in zip(values, counts, strict=True)},
        "panel_people_called_cohort_total": int(panel_called.shape[0]),
        "europeans_mean_probability_of_cohort": round(float(probabilities[european, cohort_class].mean()), 4),
        "panel_top1": round(float((called[panel_rows] == problem.y[panel_rows]).mean()), 4),
    }


@app.command()
def cohort(
    genotypes: Path = typer.Argument(...),
    cohort_file: Path = typer.Option(..., "--cohort", help="The cohort's dosage file (`extra_class.py dosages`)."),
    kinship: Path = typer.Option(...),
    folds_dir: Path = typer.Option(...),
    out: Path = typer.Option(..., help="The result JSON."),
    cohort_kinship: Optional[Path] = typer.Option(None, help="`real_genotypes.py kinship` on the cohort file."),
    label: str = typer.Option("Ukrainian"),
    superpop: str = typer.Option("EUR"),
    folds: int = typer.Option(5),
    panel_name: str = typer.Option("hgdp_1kg", "--panel"),
) -> None:
    """The cohort as one more class, held out by person, beside held-out panel people projected the
    same way; with the cohort's absent sites read as reference or as missing; with the cohort's
    pattern of missing sites laid over the panel's people; and from high coordinates alone."""
    panel = load_panel(panel_name)
    results: dict = {}
    for variant in ("dosage_absent_missing", "dosage"):
        problem = Problem(panel, genotypes, kinship, folds_dir, folds, cohort_file, cohort_kinship, label, superpop, variant)
        entry: dict = {}
        for panel_condition in ("all", "cohortmask"):
            models: dict[str, np.ndarray] = {}
            for family, fitter, view in (("vote", "knn_plain", "d10"), ("gaussian", "gaussian_prior", "d20"), ("gaussian", "gaussian_prior", "d30")):
                logits = pc_logits(problem, fitter, view, panel_condition)
                models[f"{family}_{view}"], _ = cross_fitted(logits, problem.y, problem.fold_of, problem.scorable, fixed=1.0 if family == "vote" else None)
            models["two_stage"], _, _ = two_stage(problem, panel_condition)
            models["frequency"], _ = cross_fitted(frequency_logits(problem, 0, cohort_mask=panel_condition == "cohortmask"),
                                                  problem.y, problem.fold_of, problem.scorable)
            entry[f"panel_people_{panel_condition}"] = {key: cohort_report(problem, p) for key, p in models.items()}
        if variant == "dosage_absent_missing":
            european = problem.superpop_of_person == "EUR"
            for name, columns in (("coordinates_1_to_20", slice(0, 20)), ("coordinates_21_to_40", slice(20, 40)), ("coordinates_41_to_60", slice(40, 60))):
                logits = pc_logits(problem, "gaussian_prior", "d60", "all", columns)
                not_european = np.array([problem.supers[s] != "EUR" for s in problem.super_of_class.tolist()])
                logits[:, not_european] = -1e9
                probabilities, _ = cross_fitted(logits, problem.y, problem.fold_of, problem.scorable & european)
                called = probabilities.argmax(axis=1)
                entry[f"europeans_only_{name}"] = {
                    problem.names[c]: {"n": int((problem.y == c).sum()), "recall": round(float((called[problem.y == c] == c).mean()), 3),
                                       "others_called_it": int(((called == c) & (problem.y != c) & european).sum())}
                    for c in np.unique(problem.y[european]).tolist()
                }
            whiten = fit_whitener(problem.files[0]["train_coords"][:, :20].astype(np.float64), problem.y[problem.files[0]["train_idx"]], problem.n_classes)
            X, _ = problem.coordinates(0, "d20", "all")
            train, _ = problem.split(0)
            Z = whiten(X)
            centre = Z[problem.y[train] == problem.n_classes - 1].mean(axis=0)
            entry["whitened_distance_from_cohort_centroid_fold0"] = dict(sorted(
                ((problem.names[c], round(float(np.linalg.norm(Z[problem.y[train] == c].mean(axis=0) - centre)), 2))
                 for c in np.unique(problem.y[train][problem.superpop_of_person[train] == "EUR"]).tolist()), key=lambda kv: kv[1]))
        results[f"absent_sites_{'missing' if variant.endswith('missing') else 'reference'}"] = entry
        typer.echo(f"{variant} done")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    typer.echo(json.dumps(results, indent=1))


FINAL_PC_MODELS = (("vote", "knn_plain", "d10"), ("gaussian", "gaussian_prior", "d20"), ("gaussian", "gaussian_prior", "d30"))


@app.command()
def final(
    genotypes: Path = typer.Argument(...),
    kinship: Path = typer.Option(...),
    folds_dir: Path = typer.Option(..., help="Holds the folds and `fold_all.npz` (`project --fold -1`)."),
    out: Path = typer.Option(..., help="The result JSON."),
    singles: list[Path] = typer.Option(..., help="The single samples' dosage files, in the order `project` was given them."),
    cohort_file: Optional[Path] = typer.Option(None, "--cohort"),
    cohort_kinship: Optional[Path] = typer.Option(None),
    leave_out: str = typer.Option("", help="Cohort people left out of the class, comma-separated ids."),
    label: str = typer.Option("Ukrainian"),
    superpop: str = typer.Option("EUR"),
    folds: int = typer.Option(5),
    panel_name: str = typer.Option("hgdp_1kg", "--panel"),
    top: int = typer.Option(6),
) -> None:
    """Models fitted on everyone, temperatures from the cross-validation, read for single samples."""
    problem = Problem(load_panel(panel_name), genotypes, kinship, folds_dir, folds, cohort_file, cohort_kinship, label, superpop)
    file = np.load(folds_dir / "fold_all.npz")
    kept_cohort = np.zeros(0, dtype=bool)
    if problem.D is not None:
        ids = [str(x) for x in np.load(cohort_file)["samples"].tolist()]
        kept_cohort = np.array([i not in leave_out.split(",") for i in ids])
    rows = np.concatenate([np.ones(problem.n_panel, dtype=bool), kept_cohort])
    y = problem.y[rows]
    names = [str(x) for x in file["singles_names"].tolist()]
    vectors = np.concatenate([np.load(path)["dosage"].astype(np.int8) for path in singles], axis=1)
    if [str(x) for path in singles for x in np.load(path)["samples"].tolist()] != names:
        raise typer.BadParameter("the single samples are not the ones the fold file holds, in its order")
    merged_names, mapping = merged(problem.names)

    def train_coordinates(view: str) -> np.ndarray:
        X = file["train_coords"][:, : VIEWS[view][0]].astype(np.float64)
        if problem.D is None:
            return X
        return np.vstack([X, file[f"cohort_{problem.cohort_variant}_restricted_{view}"][kept_cohort].astype(np.float64)])

    distributions: dict[str, np.ndarray] = {}
    temperatures: dict[str, float] = {}
    for family, fitter, view in FINAL_PC_MODELS:
        key = f"{family}_{view}"
        _, temperatures[key] = cross_fitted(pc_logits(problem, fitter, view, "all"), problem.y, problem.fold_of, problem.scorable,
                                            fixed=1.0 if family == "vote" else None)
        logits = FITTERS[fitter](train_coordinates(view), y, problem.n_classes)(file[f"singles_{view}"].astype(np.float64))
        distributions[key] = np.exp(log_softmax(logits / temperatures[key]))
    _, _, temperatures["two_stage"] = two_stage(problem, "all")
    broad = np.log(np.maximum(pooled(distributions["gaussian_d20"], problem.super_of_class, len(problem.supers)), 1e-12))[:, problem.super_of_class]
    raw = np.zeros((len(names), problem.n_classes))
    for index, name in enumerate(problem.supers):
        people, coords = file[f"sub_train_idx_{name}"], file[f"sub_train_coords_{name}"].astype(np.float64)
        labels = problem.y[people]
        if problem.D is not None and name == superpop:
            coords = np.vstack([coords, file[f"cohort_{problem.cohort_variant}_sub"][kept_cohort, index].astype(np.float64)])
            labels = np.concatenate([labels, np.full(int(kept_cohort.sum()), problem.n_classes - 1)])
        classes = np.flatnonzero(problem.super_of_class == index)
        raw[:, classes] = fit_gaussian(coords, np.searchsorted(classes, labels), classes.shape[0], panel_prior=True)(
            file["singles_sub"][:, index, :].astype(np.float64))
    distributions["two_stage"] = np.exp(two_stage_logits(broad, raw, problem.super_of_class, temperatures["two_stage"]))
    _, temperatures["frequency"] = cross_fitted(frequency_logits(problem, 0), problem.y, problem.fold_of, problem.scorable)
    everyone = problem.G if problem.D is None else np.concatenate([problem.G, problem.D[:, kept_cohort]], axis=1)
    tables = frequency_tables(everyone, y, problem.n_classes, problem.super_of_class, PRIOR_PEOPLE)
    logits = frequency_score(tables, vectors, np.ones(vectors.shape, dtype=bool))
    distributions["frequency"] = np.exp(log_softmax(logits / temperatures["frequency"]))

    whiten = fit_whitener(train_coordinates("d20"), y, problem.n_classes)
    Z = whiten(train_coordinates("d20"))
    centroids = np.stack([Z[y == c].mean(axis=0) for c in range(problem.n_classes)])
    own = np.sqrt(np.square(Z - centroids[y]).sum(axis=1))
    singles_white = whiten(file["singles_d20"].astype(np.float64))
    result: dict = {"labels": problem.n_classes, "cohort_people_in_class": int(kept_cohort.sum()), "temperatures": temperatures,
                    "panel_people_distance_to_own_centroid_q50_q95": [round(float(x), 2) for x in np.quantile(own, [0.5, 0.95])],
                    "samples": {}}
    for row, name in enumerate(names):
        entry: dict = {"known_sites": int(file["singles_known_sites"][row]),
                       "distance_to_nearest_centroid_d20": round(float(np.sqrt(np.square(singles_white[row] - centroids).sum(axis=1)).min()), 2)}
        for key, p in distributions.items():
            p_merged = pooled(p[row][None, :], mapping, len(merged_names))[0]
            by_super = pooled(p[row][None, :], problem.super_of_class, len(problem.supers))[0]
            entry[key] = {
                "populations": {merged_names[int(i)]: round(float(p_merged[int(i)]), 3) for i in np.argsort(-p_merged)[:top] if p_merged[int(i)] >= 0.005},
                "broad": {problem.supers[int(i)]: round(float(by_super[int(i)]), 3) for i in np.argsort(-by_super)[:2]},
            }
        result["samples"][name] = entry
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    typer.echo(json.dumps(result, indent=1))


if __name__ == "__main__":
    app()
