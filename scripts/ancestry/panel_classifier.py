"""RM23 prototype: a probability distribution over a reference panel's fine populations for one sample.

The panels just-prs installs (1000 Genomes; HGDP + 1000 Genomes) hold, per reference person, PC
coordinates, and per site the PCA loadings. They hold no genotypes. This script trains small
classifiers on those coordinates and validates them on held-out people:

- ``describe``: what the installed panels hold.
- ``validate``: stratified, family-grouped k-fold. Held-out people are scored twice: on their stored
  coordinates, and re-projected. For the second the fold's reference PCA is rebuilt without them (from
  the panel's rank-40 factors), each held-out person is rebuilt as their rank-40 part plus fresh
  Gaussian noise of the norm the factors leave unexplained, sites are removed (30 %, 60 %, one whole
  chromosome), and the remainder is projected as a user's genotypes are. The genotypes are simulated,
  the coordinates and labels are the panel's.
- ``train``: fit on everyone and write the model file.
- ``predict``: a normalized parquet's distribution, read at the panel's sites exactly as just-prs
  reads it, also with sites removed.

Run with the repository's environment: ``uv run python scripts/ancestry/panel_classifier.py --help``.
"""

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import polars as pl
import typer
from just_prs import ancestry_adapter, resolve_cache_dir
from just_vcf.ancestry._projection import ReferencePCA, oadp, standardize, svd_eigcov
from just_vcf.ancestry.pca import PcaPanel, load_pca_panel, project_restricted
from just_vcf.ancestry.sites import facet_of, site_dosages

app = typer.Typer(add_completion=False, help=__doc__)

ASSEMBLY = "GRCh38"
MISSING = -9.0
SEED = 20261223
# HGDP and 1000 Genomes sampled these populations twice under two names; scored also as one label.
SAME_POPULATION: dict[str, str] = {"Yoruba": "YRI", "Japanese": "JPT", "Tuscan": "TSI", "Dai": "CDX"}
TEMPERATURES = np.logspace(-1.0, 1.5, 51)
WITHIN_SHRINKAGE = 0.1
KNN_K = 20
Logits = Callable[[np.ndarray], np.ndarray]


@dataclass(frozen=True)
class Panel:
    """One installed panel: just-vcf's model plus the people's ids, in the model's row order."""

    name: str
    model: PcaPanel
    iids: np.ndarray
    chroms: np.ndarray

    @property
    def n_people(self) -> int:
        return int(self.iids.shape[0])


def panel_dir() -> Path:
    return resolve_cache_dir() / "ancestry"


def load_panel(name: str) -> Panel:
    directory = panel_dir()
    model = load_pca_panel(directory, name, ASSEMBLY)
    paths = ancestry_adapter.panel_paths(directory, name, ASSEMBLY)
    iids = pl.read_parquet(paths["refpcs"], columns=["iid"])["iid"].to_numpy()
    return Panel(name=name, model=model, iids=iids, chroms=model.sites["chrom"].to_numpy())


def reference_pca(base: ReferencePCA, s: np.ndarray, V: np.ndarray, U: np.ndarray, dim: int) -> ReferencePCA:
    """A panel PCA read at `dim` coordinates (just-vcf's default reads 10 of the 40 stored)."""
    online = int(s.shape[0])
    return ReferencePCA(base.mean, base.std, s, V, U, dim, min(2 * dim, online), online)


def encode(labels: np.ndarray) -> tuple[list[str], np.ndarray]:
    names = sorted({str(x) for x in labels.tolist()})
    index = {name: i for i, name in enumerate(names)}
    return names, np.array([index[str(x)] for x in labels.tolist()], dtype=np.int64)


# --- folds -------------------------------------------------------------------------------------


def family_groups(iids: np.ndarray, pedigree: Optional[Path]) -> tuple[np.ndarray, int]:
    """A group id per person: people joined by a parent-child line of the pedigree share one.

    Returns the groups and how many people share a group with someone else. Without a pedigree each
    person is alone.
    """
    parent = {str(i): str(i) for i in iids.tolist()}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    if pedigree is not None:
        ped = pl.read_csv(pedigree, separator=" ", infer_schema_length=0)
        for child, father, mother in ped.select("SampleID", "FatherID", "MotherID").iter_rows():
            for other in (father, mother):
                if child in parent and other in parent:
                    parent[find(child)] = find(other)
    roots = np.array([find(str(i)) for i in iids.tolist()])
    _, inverse, counts = np.unique(roots, return_inverse=True, return_counts=True)
    return inverse, int((counts[inverse] > 1).sum())


def stratified_group_folds(y: np.ndarray, groups: np.ndarray, k: int, seed: int) -> np.ndarray:
    """A fold per person: each class's groups are dealt round the folds, a group never split."""
    rng = np.random.default_rng(seed)
    fold_of_group: dict[int, int] = {}
    offset = 0
    for cls in np.unique(y):
        members = np.unique(groups[y == cls])
        rng.shuffle(members)
        for group in members.tolist():
            if group not in fold_of_group:
                fold_of_group[group] = offset % k
                offset += 1
    return np.array([fold_of_group[int(g)] for g in groups.tolist()], dtype=np.int64)


# --- classifiers -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Whitener:
    """Centre, then scale so the pooled within-population covariance is the identity."""

    centre: np.ndarray
    transform: np.ndarray

    def __call__(self, X: np.ndarray) -> np.ndarray:
        return (X - self.centre) @ self.transform


def fit_whitener(X: np.ndarray, y: np.ndarray, n_classes: int) -> Whitener:
    within = np.zeros((X.shape[1], X.shape[1]))
    for cls in range(n_classes):
        rows = X[y == cls]
        if rows.shape[0] > 1:
            centred = rows - rows.mean(axis=0)
            within += centred.T @ centred
    within /= max(X.shape[0] - n_classes, 1)
    within = (1.0 - WITHIN_SHRINKAGE) * within + WITHIN_SHRINKAGE * np.diag(np.diag(within))
    values, vectors = np.linalg.eigh(within)
    return Whitener(centre=X.mean(axis=0), transform=vectors / np.sqrt(np.maximum(values, 1e-12)))


def class_centroids(Z: np.ndarray, y: np.ndarray, n_classes: int) -> np.ndarray:
    """Centroids per class; a class with nobody in this training set sits far away from everyone."""
    centroids = np.full((n_classes, Z.shape[1]), 1e6)
    for cls in range(n_classes):
        rows = Z[y == cls]
        if rows.shape[0]:
            centroids[cls] = rows.mean(axis=0)
    return centroids


def log_softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=1, keepdims=True)
    return shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))


def log_panel_share(y: np.ndarray, n_classes: int) -> np.ndarray:
    """Log of each population's share of the training people (an absent one gets a very low value)."""
    counts = np.bincount(y, minlength=n_classes).astype(np.float64)
    return np.where(counts > 0, np.log(np.maximum(counts, 1.0) / counts.sum()), -1e3)


def fit_gaussian(X: np.ndarray, y: np.ndarray, n_classes: int, panel_prior: bool = False) -> Logits:
    """Shared-covariance Gaussian per population. Equal priors unless `panel_prior`, which weighs each
    population by its share of the panel (what a neighbour vote does implicitly)."""
    whiten = fit_whitener(X, y, n_classes)
    centroids = class_centroids(whiten(X), y, n_classes)
    prior = log_panel_share(y, n_classes) if panel_prior else np.zeros(n_classes)

    def logits(Q: np.ndarray) -> np.ndarray:
        Z = whiten(Q)
        return -0.5 * (np.square(Z[:, None, :] - centroids[None, :, :]).sum(axis=2)) + prior

    return logits


def fit_gaussian_prior(X: np.ndarray, y: np.ndarray, n_classes: int) -> Logits:
    return fit_gaussian(X, y, n_classes, panel_prior=True)


def softmax_weights(Z: np.ndarray, y: np.ndarray, n_classes: int, steps: int = 500, rate: float = 0.05,
                    l2: float = 1e-3, panel_prior: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Multinomial logistic regression started from the Gaussian solution. Populations weigh equally
    unless `panel_prior`, which weighs people equally (so a population by its share of the panel)."""
    present = np.bincount(y, minlength=n_classes) > 0
    centroids = np.where(present[:, None], class_centroids(Z, y, n_classes), 0.0)
    W = centroids.copy()
    b = np.where(present, -0.5 * np.square(centroids).sum(axis=1), -1e3)
    counts = np.bincount(y, minlength=n_classes).astype(np.float64)
    weight = np.ones(y.shape[0]) if panel_prior else 1.0 / counts[y]
    weight /= weight.sum()
    if panel_prior:
        b = b + np.where(present, log_panel_share(y, n_classes), 0.0)
    onehot = np.zeros((Z.shape[0], n_classes))
    onehot[np.arange(Z.shape[0]), y] = 1.0
    m_w, v_w, m_b, v_b = np.zeros_like(W), np.zeros_like(W), np.zeros_like(b), np.zeros_like(b)
    for step in range(1, steps + 1):
        error = (np.exp(log_softmax(Z @ W.T + b)) - onehot) * weight[:, None]
        grad_w = error.T @ Z + l2 * (W - centroids)
        grad_b = np.where(present, error.sum(axis=0), 0.0)
        m_w, v_w = 0.9 * m_w + 0.1 * grad_w, 0.999 * v_w + 0.001 * np.square(grad_w)
        m_b, v_b = 0.9 * m_b + 0.1 * grad_b, 0.999 * v_b + 0.001 * np.square(grad_b)
        scale = rate * np.sqrt(1.0 - 0.999**step) / (1.0 - 0.9**step)
        W -= scale * m_w / (np.sqrt(v_w) + 1e-9)
        b -= scale * m_b / (np.sqrt(v_b) + 1e-9)
    return W, b


def fit_logistic(X: np.ndarray, y: np.ndarray, n_classes: int, panel_prior: bool = False) -> Logits:
    whiten = fit_whitener(X, y, n_classes)
    W, b = softmax_weights(whiten(X), y, n_classes, panel_prior=panel_prior)
    return lambda Q: whiten(Q) @ W.T + b


def fit_logistic_prior(X: np.ndarray, y: np.ndarray, n_classes: int) -> Logits:
    return fit_logistic(X, y, n_classes, panel_prior=True)


def weighted_votes(queries: np.ndarray, Z: np.ndarray, y: np.ndarray, n_classes: int) -> np.ndarray:
    """Log vote shares of the `KNN_K` nearest people (whitened space), each weighing
    1 / (1 + squared distance), with a light smoothing so no population reads as impossible."""
    distance = np.square(queries[:, None, :] - Z[None, :, :]).sum(axis=2)
    nearest = np.argsort(distance, axis=1, kind="stable")[:, :KNN_K]
    votes = np.full((queries.shape[0], n_classes), 0.01)
    rows = np.repeat(np.arange(queries.shape[0]), nearest.shape[1])
    np.add.at(votes, (rows, y[nearest].ravel()), (1.0 / (1.0 + np.take_along_axis(distance, nearest, axis=1))).ravel())
    return np.log(votes / votes.sum(axis=1, keepdims=True))


def fit_knn(X: np.ndarray, y: np.ndarray, n_classes: int) -> Logits:
    """Distance-weighted votes of the nearest people in whitened space."""
    whiten = fit_whitener(X, y, n_classes)
    Z = whiten(X)
    return lambda Q: weighted_votes(whiten(Q), Z, y, n_classes)


def fit_knn_plain(X: np.ndarray, y: np.ndarray, n_classes: int) -> Logits:
    """Today's rule at population resolution: the share of the 20 nearest people, unwhitened."""

    def logits(Q: np.ndarray) -> np.ndarray:
        distance = np.square(Q[:, None, :] - X[None, :, :]).sum(axis=2)
        nearest = np.argsort(distance, axis=1, kind="stable")[:, :KNN_K]
        votes = np.full((Q.shape[0], n_classes), 1e-4)
        np.add.at(votes, (np.repeat(np.arange(Q.shape[0]), nearest.shape[1]), y[nearest].ravel()), 1.0)
        return np.log(votes / votes.sum(axis=1, keepdims=True))

    return logits


FITTERS: dict[str, Callable[[np.ndarray, np.ndarray, int], Logits]] = {
    "gaussian": fit_gaussian,
    "gaussian_prior": fit_gaussian_prior,
    "logistic": fit_logistic,
    "logistic_prior": fit_logistic_prior,
    "knn_weighted": fit_knn,
    "knn_plain": fit_knn_plain,
}
CALIBRATED = {"gaussian", "gaussian_prior", "logistic", "logistic_prior", "knn_weighted"}


def nll(logits: np.ndarray, y: np.ndarray, temperature: float) -> float:
    return float(-log_softmax(logits / temperature)[np.arange(y.shape[0]), y].mean())


def fit_temperature(method: str, X: np.ndarray, y: np.ndarray, groups: np.ndarray, n_classes: int, seed: int) -> float:
    """One temperature from predictions on people the model had not seen (inner folds of `X`)."""
    if method not in CALIBRATED:
        return 1.0
    inner = stratified_group_folds(y, groups, 4, seed)
    held = np.zeros((X.shape[0], n_classes))
    for fold in range(4):
        test = inner == fold
        held[test] = FITTERS[method](X[~test], y[~test], n_classes)(X[test])
    seen = np.isin(y, np.unique(y)[np.bincount(y, minlength=n_classes)[np.unique(y)] > 1])
    return float(TEMPERATURES[int(np.argmin([nll(held[seen], y[seen], t) for t in TEMPERATURES]))])


# --- scoring -----------------------------------------------------------------------------------


def merged(names: list[str]) -> tuple[list[str], np.ndarray]:
    targets = sorted({SAME_POPULATION.get(name, name) for name in names})
    return targets, np.array([targets.index(SAME_POPULATION.get(name, name)) for name in names])


def pooled(probabilities: np.ndarray, mapping: np.ndarray, n_out: int) -> np.ndarray:
    out = np.zeros((probabilities.shape[0], n_out))
    np.add.at(out.T, mapping, probabilities.T)
    return out


def reliability(probabilities: np.ndarray, y: np.ndarray, bins: int = 10) -> tuple[float, list[dict]]:
    """Expected calibration error of the leading probability, and its table."""
    confidence = probabilities.max(axis=1)
    correct = probabilities.argmax(axis=1) == y
    edges = np.linspace(0.0, 1.0, bins + 1)
    table, error = [], 0.0
    for low, high in zip(edges[:-1], edges[1:], strict=True):
        inside = (confidence > low) & (confidence <= high)
        if inside.any():
            gap = abs(float(correct[inside].mean()) - float(confidence[inside].mean()))
            error += gap * float(inside.mean())
            table.append({"bin": f"{low:.1f}-{high:.1f}", "n": int(inside.sum()),
                          "mean_probability": round(float(confidence[inside].mean()), 3),
                          "correct": round(float(correct[inside].mean()), 3)})
    return error, table


def score(probabilities: np.ndarray, y: np.ndarray, names: list[str], superpops: np.ndarray) -> dict:
    order = np.argsort(-probabilities, axis=1)
    top1 = order[:, 0] == y
    top3 = (order[:, :3] == y[:, None]).any(axis=1)
    merged_names, mapping = merged(names)
    merged_p, merged_y = pooled(probabilities, mapping, len(merged_names)), mapping[y]
    merged_order = np.argsort(-merged_p, axis=1)
    super_names, super_of_person = encode(superpops)
    super_of_class = np.array([super_of_person[y == c][0] if (y == c).any() else 0 for c in range(len(names))])
    super_p = pooled(probabilities, super_of_class, len(super_names))
    ece, table = reliability(merged_p, merged_y)
    per_class_top1 = [float(top1[y == c].mean()) for c in range(len(names)) if (y == c).any()]
    return {
        "n": int(y.shape[0]),
        "top1": round(float(top1.mean()), 4),
        "top3": round(float(top3.mean()), 4),
        "top1_mean_over_populations": round(float(np.mean(per_class_top1)), 4),
        "top1_same_population_merged": round(float((merged_order[:, 0] == merged_y).mean()), 4),
        "top3_same_population_merged": round(float((merged_order[:, :3] == merged_y[:, None]).any(axis=1).mean()), 4),
        "superpopulation_top1": round(float((super_p.argmax(axis=1) == super_of_person).mean()), 4),
        "log_loss_merged": round(float(-np.log(np.maximum(merged_p[np.arange(y.shape[0]), merged_y], 1e-12)).mean()), 4),
        "ece_merged": round(ece, 4),
        "reliability_merged": table,
    }


def per_population(probabilities: np.ndarray, y: np.ndarray, names: list[str], superpops: np.ndarray) -> list[dict]:
    order = np.argsort(-probabilities, axis=1)
    rows = []
    for cls, name in enumerate(names):
        mine = y == cls
        if not mine.any():
            continue
        wrong = order[mine, 0][order[mine, 0] != cls]
        confused = ""
        if wrong.size:
            values, counts = np.unique(wrong, return_counts=True)
            top = np.argsort(-counts, kind="stable")[:3]
            confused = ", ".join(f"{names[int(values[i])]} {int(counts[i])}" for i in top)
        rows.append({
            "superpop": str(superpops[mine][0]), "population": name, "n": int(mine.sum()),
            "top1": round(float((order[mine, 0] == cls).mean()), 3),
            "top3": round(float((order[mine, :3] == cls).any(axis=1).mean()), 3),
            "mean_probability_of_own": round(float(probabilities[mine, cls].mean()), 3),
            "called_instead": confused,
        })
    return rows


# --- held-out people, re-projected ---------------------------------------------------------------


def fold_pca(pca: ReferencePCA, train: np.ndarray, dim: int) -> ReferencePCA:
    """The reference PCA of the training people alone, from the panel's rank-40 factors.

    The panel keeps `U diag(s) V^T`; without the held-out rows of V the factors' SVD is that of
    `U diag(s) V[train]^T`: with `diag(s) V[train]^T V[train] diag(s) = Q diag(s'^2) Q^T`, the loadings are
    `U Q` and the people's eigenvectors `V[train] diag(s) Q / s'`. Site means and deviations stay the
    panel's.
    """
    s = np.asarray(pca.s, dtype=np.float64)
    kept = pca.V[train]
    values, rotation = svd_eigcov((s[:, None] * (kept.T @ kept)) * s[None, :])
    return reference_pca(pca, values, (kept * s) @ rotation / values, pca.U @ rotation, dim)


def simulated_targets(pca: ReferencePCA, people: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Standardised genotype vectors (sites x people) for held-out people: their rank-40 part plus
    Gaussian noise carrying the squared norm the 40 factors leave of a standardised person (sites
    minus the explained part). The noise stands in for the genotypes the panel files do not keep."""
    s = np.asarray(pca.s, dtype=np.float64)
    signal = pca.U @ (pca.V[people] * s).T
    n_sites = signal.shape[0]
    residual = np.maximum(n_sites - np.square(pca.V[people] * s).sum(axis=1), 0.5 * n_sites)
    noise = rng.standard_normal(signal.shape)
    return signal + noise * np.sqrt(residual / n_sites)


def keep_mask(condition: str, chroms: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    if condition == "all_sites":
        return np.ones(chroms.shape[0], dtype=bool)
    if condition.startswith("missing_"):
        return rng.random(chroms.shape[0]) >= float(condition.removeprefix("missing_")) / 100.0
    return chroms != condition.removeprefix("without_chr")


CONDITIONS = ("all_sites", "missing_30", "missing_60", "without_chr1", "without_chr6")


def project_target(pca: ReferencePCA, target: np.ndarray, keep: np.ndarray, restricted: bool) -> np.ndarray:
    """One standardised target's coordinates from the kept sites: the PCA recomputed on those sites
    (`restricted`), or the left-out sites set to the panel mean, as `project_samples` does today."""
    w = np.where(keep, target, 0.0)
    if restricted and not keep.all():
        return project_restricted(pca, w.reshape((-1, 1)), keep)
    return oadp(pca.U, pca.s, pca.V, w.reshape((-1, 1)), dim_ref=pca.dim_ref, dim_stu=pca.dim_stu,
                dim_online=pca.dim_online)


# --- commands ----------------------------------------------------------------------------------


@app.command()
def describe() -> None:
    """What the installed panels hold: people, populations, sites, file sizes."""
    directory = panel_dir()
    for name in ("1000g", "hgdp_1kg"):
        panel = load_panel(name)
        paths = ancestry_adapter.panel_paths(directory, name, ASSEMBLY)
        counts = (
            pl.DataFrame({"superpop": panel.model.superpops, "population": panel.model.populations})
            .group_by("superpop", "population").len().sort("superpop", "population")
        )
        typer.echo(json.dumps({
            "panel": name, "people": panel.n_people, "sites": panel.model.sites.height,
            "populations": counts.height, "stored_components": int(panel.model.pca.dim_online),
            "coordinates_read_today": int(panel.model.pca.dim_ref),
            "bytes": {key: path.stat().st_size for key, path in paths.items()},
            "per_population": {f"{a}/{b}": c for a, b, c in counts.iter_rows()},
        }, indent=1))


def cross_validate(panel: Panel, dim: int, methods: list[str], groups: np.ndarray, folds: int,
                   reproject: bool, restricted: bool) -> dict:
    """Held-out predictions per method and condition, scored. `reproject` simulates and re-projects
    the held-out people; without it they are scored on their stored coordinates."""
    names, y = encode(panel.model.populations)
    base = panel.model.pca
    stored = (base.V * np.asarray(base.s))[:, :dim]
    fold_of = stratified_group_folds(y, groups, folds, SEED)
    conditions = CONDITIONS if reproject else ("stored_coordinates",)
    held = {(m, c): np.zeros((panel.n_people, len(names))) for m in methods for c in conditions}
    rng = np.random.default_rng(SEED + dim)
    for fold in range(folds):
        test = np.flatnonzero(fold_of == fold)
        train = np.flatnonzero(fold_of != fold)
        if reproject:
            pca = fold_pca(base, train, dim)
            X_train = pca.pcs_ref
            targets = simulated_targets(base, test, rng)
            queries = {}
            for condition in conditions:
                coords = np.zeros((test.shape[0], dim))
                for j in range(test.shape[0]):
                    keep = keep_mask(condition, panel.chroms, rng)
                    coords[j] = project_target(pca, targets[:, j], keep, restricted)
                queries[condition] = coords
        else:
            X_train, queries = stored[train], {"stored_coordinates": stored[test]}
        for method in methods:
            temperature = fit_temperature(method, X_train, y[train], groups[train], len(names), SEED + fold)
            model = FITTERS[method](X_train, y[train], len(names))
            for condition, Q in queries.items():
                held[(method, condition)][test] = np.exp(log_softmax(model(Q) / temperature))
    scorable = np.bincount(y, minlength=len(names))[y] > 1
    out: dict = {"panel": panel.name, "dim": dim, "reprojected": reproject,
                 "missing_sites": "pca_on_kept_sites" if restricted else "panel_mean", "methods": {}}
    for (method, condition), p in held.items():
        entry = score(p[scorable], y[scorable], names, panel.model.superpops[scorable])
        entry["per_population"] = per_population(p[scorable], y[scorable], names, panel.model.superpops[scorable])
        out["methods"].setdefault(method, {})[condition] = entry
    return out


@app.command()
def validate(
    out: Path = typer.Option(..., help="Directory for the result JSON files."),
    panels: str = typer.Option("hgdp_1kg,1000g"),
    dims: str = typer.Option("10,20,30"),
    methods: str = typer.Option("gaussian,gaussian_prior,logistic,logistic_prior,knn_weighted,knn_plain"),
    folds: int = typer.Option(5),
    pedigree: Optional[Path] = typer.Option(None, help="1000 Genomes pedigree (FamilyID SampleID FatherID MotherID ...)."),
    reproject: bool = typer.Option(True, help="Also simulate and re-project the held-out people."),
) -> None:
    """Family-grouped stratified k-fold on each panel, every method, every number of coordinates."""
    out.mkdir(parents=True, exist_ok=True)
    for name in panels.split(","):
        panel = load_panel(name)
        groups, n_related = family_groups(panel.iids, pedigree)
        typer.echo(f"{name}: {panel.n_people} people, {n_related} share a pedigree line with another panel member")
        for dim in [int(d) for d in dims.split(",")]:
            runs = [(False, True)] + ([(True, True), (True, False)] if reproject else [])
            for reprojected, restricted in runs:
                started = time.monotonic()
                result = cross_validate(panel, dim, methods.split(","), groups, folds, reprojected, restricted)
                result["people_sharing_a_pedigree_line"] = n_related
                tag = ("reprojected_" + ("restricted" if restricted else "meanfill")) if reprojected else "stored"
                (out / f"cv_{name}_d{dim}_{tag}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
                for method, by_condition in result["methods"].items():
                    for condition, entry in by_condition.items():
                        typer.echo(f"{name} d={dim} {tag} {method} {condition}: top1 {entry['top1']} top3 {entry['top3']} "
                                   f"merged {entry['top1_same_population_merged']} ece {entry['ece_merged']} "
                                   f"logloss {entry['log_loss_merged']}")
                typer.echo(f"  {time.monotonic() - started:.0f} s")


def write_model(out: Path, panel_name: str, dim: int, method: str, X: np.ndarray, labels: np.ndarray,
                superpops: np.ndarray, groups: np.ndarray) -> float:
    """Fit `method` on coordinates `X` with one label per row and write the model file: whitening,
    the linear weights or the people's whitened coordinates, temperature, labels. Returns the temperature."""
    names, y = encode(labels)
    temperature = fit_temperature(method, X, y, groups, len(names), SEED)
    whiten = fit_whitener(X, y, len(names))
    Z = whiten(X)
    centroids = class_centroids(Z, y, len(names))
    panel_prior = method.endswith("_prior")
    if method.startswith("logistic"):
        W, b = softmax_weights(Z, y, len(names), panel_prior=panel_prior)
        fitted = {"weights": W.astype(np.float32), "bias": b.astype(np.float32)}
    elif method.startswith("gaussian"):
        b = -0.5 * np.square(centroids).sum(axis=1) + (log_panel_share(y, len(names)) if panel_prior else 0.0)
        fitted = {"weights": centroids.astype(np.float32), "bias": b.astype(np.float32)}
    elif method == "knn_weighted":
        fitted = {"reference": Z.astype(np.float32), "reference_labels": y.astype(np.int16)}
    else:
        raise typer.BadParameter("the model file holds gaussian, logistic (with or without _prior) or knn_weighted")
    own = np.sqrt(np.square(Z - centroids[y]).sum(axis=1))
    super_of = {str(p): str(s) for p, s in zip(labels, superpops, strict=True)}
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        out, panel=panel_name, dim=dim, method=method, temperature=temperature,
        centre=whiten.centre.astype(np.float32), transform=whiten.transform.astype(np.float32),
        centroids=centroids.astype(np.float32), **fitted,
        own_distance_quantiles=np.quantile(own, [0.5, 0.95, 0.99]).astype(np.float32),
        populations=np.array(names), superpops=np.array([super_of[n] for n in names]),
    )
    return temperature


@app.command()
def train(
    out: Path = typer.Option(..., help="The model file to write (.npz)."),
    panel_name: str = typer.Option("hgdp_1kg", "--panel"),
    dim: int = typer.Option(20),
    method: str = typer.Option("logistic"),
    pedigree: Optional[Path] = typer.Option(None),
) -> None:
    """Fit on every panel member and write the model file."""
    panel = load_panel(panel_name)
    groups, _ = family_groups(panel.iids, pedigree)
    X = (panel.model.pca.V * np.asarray(panel.model.pca.s))[:, :dim]
    temperature = write_model(out, panel_name, dim, method, X, panel.model.populations, panel.model.superpops, groups)
    typer.echo(f"wrote {out.name}: {out.stat().st_size} bytes, temperature {temperature:.3f}")


def sample_dosage(parquet: Path, panel: Panel) -> tuple[np.ndarray, dict]:
    """Effect-allele dosage per panel site, read as just-prs reads it (-9 where unknown)."""
    lf = pl.scan_parquet(parquet)
    columns = lf.collect_schema().names()
    if "pos" not in columns and "start" in columns:
        lf = lf.rename({"start": "pos"})
    if "end" in lf.collect_schema().names():
        lf = lf.drop("end")
    loaded = ancestry_adapter.loaded_from_genotypes(lf, ASSEMBLY)
    sample = ancestry_adapter._panel_input(loaded, panel_dir(), panel.name)
    counts = site_dosages(sample, facet_of(sample), panel.model.sites)
    return counts.dosage, {
        "sites_panel": int(counts.dosage.shape[0]), "sites_observed": counts.n_observed,
        "sites_absent_read_as_reference": counts.n_absent_as_reference, "sites_unusable": counts.n_unusable,
    }


@app.command()
def predict(
    parquets: list[Path] = typer.Argument(..., help="Normalized parquets (GRCh38)."),
    model: Path = typer.Option(..., help="The model file `train` wrote."),
    out: Optional[Path] = typer.Option(None, help="Write the result JSON here."),
    top: int = typer.Option(8),
) -> None:
    """Each sample's distribution over the panel's populations, also with sites removed."""
    stored = np.load(model)
    panel = load_panel(str(stored["panel"]))
    dim = int(stored["dim"])
    pca = reference_pca(panel.model.pca, np.asarray(panel.model.pca.s), panel.model.pca.V, panel.model.pca.U, dim)
    names = [str(n) for n in stored["populations"].tolist()]
    superpops = [str(n) for n in stored["superpops"].tolist()]
    merged_names, mapping = merged(names)
    rng = np.random.default_rng(SEED)
    results = []
    for parquet in parquets:
        dosage, counts = sample_dosage(parquet, panel)
        known = dosage != MISSING
        target = dosage.astype(np.float64).reshape((-1, 1))
        standardize(target, pca.mean, pca.std, miss=MISSING)
        record: dict = {"sample": parquet.parent.name, **counts, "conditions": {}}
        for condition in CONDITIONS:
            keep = known & keep_mask(condition, panel.chroms, rng)
            coords = project_target(pca, target[:, 0], keep, restricted=True)
            Z = (coords - stored["centre"]) @ stored["transform"]
            if "reference" in stored:
                raw = weighted_votes(Z[None, :], stored["reference"].astype(np.float64),
                                     stored["reference_labels"].astype(np.int64), len(names))
            else:
                raw = (Z @ stored["weights"].T + stored["bias"])[None, :]
            p = np.exp(log_softmax(raw / float(stored["temperature"])))[0]
            p_merged = pooled(p[None, :], mapping, len(merged_names))[0]
            by_super: dict[str, float] = {}
            for name, value in zip(superpops, p, strict=True):
                by_super[name] = by_super.get(name, 0.0) + float(value)
            nearest = float(np.sqrt(np.square(Z - stored["centroids"]).sum(axis=1)).min())
            order = np.argsort(-p_merged)[:top]
            record["conditions"][condition] = {
                "sites_used": int(keep.sum()),
                "populations": {merged_names[int(i)]: round(float(p_merged[int(i)]), 4) for i in order},
                "superpopulations": {k: round(v, 4) for k, v in sorted(by_super.items(), key=lambda kv: -kv[1])},
                "distance_to_nearest_centroid": round(nearest, 2),
                "panel_people_own_centroid_distance_q50_q95_q99": [round(float(x), 2) for x in stored["own_distance_quantiles"]],
                "first_coordinates": [round(float(x), 2) for x in coords[:10]],
            }
        results.append(record)
        typer.echo(json.dumps(record, indent=1))
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    app()
