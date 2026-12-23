"""RM23: the panel classifier validated on the reference people's real genotypes.

`panel_classifier.py` could only score held-out people on stored coordinates or on simulated
genotypes. With the genotypes of the PGS Catalog panel (`panel_genotypes.py extract`) a held-out
person is projected as a user is: the fold's PCA is built from the training people's genotypes alone,
and the held-out person's genotype vector goes through just-vcf's OADP projection.

- ``kinship``: KING-robust kinship between all people of a genotype file, and the groups of people
  related at second degree or closer (folds never split a group).
- ``sample-dosage``: normalized parquets read at the panel's sites as just-prs reads them.
- ``project``: one fold (or, with ``--fold -1``, everyone): the PCA, the coordinates of the held-out
  people with all sites, with 20/40/60 % of sites missing (set to the panel mean, or the PCA
  recomputed on the kept sites), with a cohort's own pattern of missing sites, a PCA per broad group,
  and the coordinates of an extra cohort and of single samples.
- ``classify``: every model on the folds ``project`` wrote, scored; ``--final`` instead fits on
  everyone and reads the single samples.

Run from this folder with the repository's environment:
``uv run python real_genotypes.py --help``.
"""

import json
import time
from pathlib import Path
from typing import Optional

import numpy as np
import typer
from just_vcf.ancestry._projection import ReferencePCA, oadp, ref_aug_procrustes, svd_eigcov, svd_online_from_projection

from panel_classifier import MISSING, SEED, Panel, encode, load_panel, sample_dosage, stratified_group_folds

app = typer.Typer(add_completion=False, help=__doc__)

COMPONENTS = 120
# name -> coordinates read, coordinates of the augmented PCA fitted back, components of the online update
VIEWS: dict[str, tuple[int, int, int]] = {"d10": (10, 20, 40), "d20": (20, 40, 40), "d30": (30, 40, 40), "d60": (60, 120, 120)}
STORED_VIEWS = ("d10", "d20", "d30")
"""Views a 40-component panel (what is installed today) can serve."""
SUB_VIEW: dict[str, tuple[int, int, int]] = {"sub": (20, 40, 40)}
SUB_COMPONENTS = 40
LEVELS = (20, 40, 60)
SECOND_DEGREE = 0.0884
TEMPERATURE_GRID = np.logspace(-2.0, 3.0, 101)


# --- genotypes ---------------------------------------------------------------------------------


def panel_genotypes(path: Path, panel: Panel) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The genotype file's columns for the panel's people, in the panel's order, their column numbers
    in the file, and the ids of the file's people."""
    stored = np.load(path)
    ids = np.array([str(x) for x in stored["psam_IID"].tolist()])
    column = {iid: i for i, iid in enumerate(ids.tolist())}
    absent = [str(i) for i in panel.iids.tolist() if str(i) not in column]
    if absent:
        raise typer.BadParameter(f"{len(absent)} panel people are not in the genotype file, e.g. {absent[:3]}")
    columns = np.array([column[str(i)] for i in panel.iids.tolist()])
    return stored["dosage"][:, columns], columns, ids


def standardise(G: np.ndarray, mean: Optional[np.ndarray] = None, std: Optional[np.ndarray] = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """just-vcf's `standardize` on a sites x people int8 matrix, vectorised: per-site mean and
    population deviation over the known calls (a constant site gets 1), unknown calls 0 afterwards."""
    known = G != int(MISSING)
    if mean is None or std is None:
        n = np.maximum(known.sum(axis=1), 1)
        mean = np.where(known, G, 0).sum(axis=1) / n
        std = np.sqrt(np.where(known, np.square(G - mean[:, None]), 0.0).sum(axis=1) / n)
        std[std == 0] = 1.0
    X = (G - mean[:, None]) / std[:, None]
    X[~known] = 0.0
    return X, mean, std


def build_pca(G: np.ndarray, components: int) -> ReferencePCA:
    """just-vcf's `build_reference_pca` with a chosen number of stored components."""
    X, mean, std = standardise(G)
    components = min(components, G.shape[1] - 1)
    s, V = svd_eigcov(X.T @ X)
    s, V = s[:components], V[:, :components]
    U = X @ (V / np.where(s == 0, 1.0, s))
    return ReferencePCA(mean.reshape((-1, 1)), std.reshape((-1, 1)), s, V, U, 10, 20, components)


def random_keep(person: int, level: int, n_sites: int) -> np.ndarray:
    """The sites one person keeps when `level` % are missing; the same for every command."""
    return np.random.default_rng([SEED, level, person]).random(n_sites) >= level / 100.0


def project_person(pca: ReferencePCA, gram: np.ndarray, g: np.ndarray, keep: np.ndarray,
                   views: dict[str, tuple[int, int, int]], restricted: bool) -> dict[str, np.ndarray]:
    """One person's coordinates in each view, from the sites kept and known.

    `restricted` recomputes the PCA on those sites (just-vcf's `project_restricted`, here for several
    views from one pass over the left-out sites); otherwise left-out sites are set to the panel mean,
    which is what `project_samples` does for a sample today.
    """
    known = keep & (g != int(MISSING))
    w = np.where(known, (g - pca.mean[:, 0]) / pca.std[:, 0], 0.0)
    out: dict[str, np.ndarray] = {}
    s_all = np.asarray(pca.s, dtype=np.float64)
    if restricted and not known.all():
        left_out = pca.U[np.flatnonzero(~known)]
        gram_kept = gram - left_out.T @ left_out
        cross = pca.U.T @ w
        norm_sq = float(w @ w)
        for name, (ref, stu, online) in views.items():
            s = s_all[:online]
            s_kept, rotation = svd_eigcov((s[:, None] * gram_kept[:online, :online]) * s[None, :])
            coordinates = (rotation.T @ (s * cross[:online])) / np.where(s_kept == 0, 1.0, s_kept)
            s_aug, V_aug = svd_online_from_projection(s_kept, pca.V[:, :online] @ rotation, coordinates, norm_sq)
            out[name] = ref_aug_procrustes(pca.V[:, :ref] * s_all[:ref], V_aug[:, :stu] * s_aug[:stu])[:ref]
        return out
    for name, (ref, stu, online) in views.items():
        out[name] = oadp(pca.U, s_all, pca.V, w.reshape((-1, 1)), dim_ref=ref, dim_stu=stu, dim_online=online)
    return out


# --- kinship -----------------------------------------------------------------------------------


def king_robust(G: np.ndarray) -> np.ndarray:
    """KING-robust kinship (Manichaikul 2010, between-family estimator) for every pair of columns of a
    sites x people matrix of 0/1/2 with -9 unknown. A person's heterozygous count for a pair is taken
    at the sites the other person has a call."""
    het = (G == 1).astype(np.float32)
    known = (G != int(MISSING)).astype(np.float32)
    both_het = het.T @ het
    het_at_known = het.T @ known
    opposite = (G == 0).astype(np.float32).T @ (G == 2).astype(np.float32)
    opposite = opposite + opposite.T
    smaller = np.maximum(np.minimum(het_at_known, het_at_known.T), 1.0)
    return (both_het - 2.0 * opposite) / (2.0 * smaller) + 0.5 - 0.25 * (het_at_known + het_at_known.T) / smaller


def components_of(n: int, pairs: np.ndarray) -> np.ndarray:
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs.tolist():
        parent[find(a)] = find(b)
    return np.unique(np.array([find(i) for i in range(n)]), return_inverse=True)[1]


@app.command()
def kinship(
    genotypes: Path = typer.Argument(..., help="A genotype file: `dosage` (sites x people) and ids."),
    out: Path = typer.Option(..., help="The kinship file to write (.npz)."),
    ids_key: str = typer.Option("psam_IID", help="The array of people's ids in the file (`samples` for a cohort file)."),
    dosage_key: str = typer.Option("dosage"),
) -> None:
    """Pairs related at third degree or closer, and second-degree groups, from the genotypes themselves."""
    stored = np.load(genotypes)
    ids = np.array([str(x) for x in stored[ids_key].tolist()])
    kin = king_robust(stored[dosage_key].astype(np.int8))
    np.fill_diagonal(kin, 0.0)
    first, second = np.nonzero(np.triu(kin > SECOND_DEGREE / 2.0))
    close = kin[first, second] > SECOND_DEGREE
    groups = components_of(ids.shape[0], np.stack([first[close], second[close]], axis=1))
    sizes = np.bincount(groups)
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, ids=ids, groups=groups, pair_first=first, pair_second=second, pair_kinship=kin[first, second])
    values = kin[first, second]
    typer.echo(json.dumps({
        "people": int(ids.shape[0]),
        "pairs_duplicate_or_twin_above_0.354": int((values > 0.354).sum()),
        "pairs_first_degree_0.177_to_0.354": int(((values > 0.177) & (values <= 0.354)).sum()),
        "pairs_second_degree_0.0884_to_0.177": int(((values > SECOND_DEGREE) & (values <= 0.177)).sum()),
        "pairs_third_degree_0.0442_to_0.0884": int((values <= SECOND_DEGREE).sum()),
        "people_in_a_group_with_another": int((sizes[groups] > 1).sum()),
        "largest_group": int(sizes.max()),
        "closest_pairs": [[str(ids[a]), str(ids[b]), round(float(kin[a, b]), 3)]
                          for a, b in sorted(zip(first.tolist(), second.tolist(), strict=True), key=lambda ab: -kin[ab[0], ab[1]])[:10]],
    }, indent=1))


@app.command("sample-dosage")
def sample_dosage_command(
    parquets: list[Path] = typer.Argument(..., help="Normalized parquets (GRCh38)."),
    out: Path = typer.Option(..., help="The dosage file to write (.npz)."),
    panel_name: str = typer.Option("hgdp_1kg", "--panel"),
) -> None:
    """Each sample's effect-allele counts at the panel's sites, read as just-prs reads a sample."""
    panel = load_panel(panel_name)
    columns, counts = [], {}
    for parquet in parquets:
        dosage, read = sample_dosage(parquet, panel)
        columns.append(dosage.astype(np.float32))
        counts[parquet.parent.name] = read
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out, dosage=np.stack(columns, axis=1), samples=np.array([p.parent.name for p in parquets]), panel=panel_name)
    typer.echo(json.dumps(counts, indent=1))


# --- projection ----------------------------------------------------------------------------------


def panel_folds(panel: Panel, columns: np.ndarray, kinship_file: Path, folds: int) -> tuple[np.ndarray, np.ndarray, list[str], np.ndarray]:
    """Fold per panel person (related people together, each population dealt round the folds), the
    family group per person, the labels and the label index per person."""
    groups = np.load(kinship_file)["groups"][columns]
    names, y = encode(panel.model.populations)
    return stratified_group_folds(y, groups, folds, SEED), groups, names, y


def superpop_names(panel: Panel) -> list[str]:
    return sorted({str(s) for s in panel.model.superpops.tolist()})


def load_extra(path: Optional[Path], key: str) -> Optional[np.ndarray]:
    return None if path is None else np.load(path)[key].astype(np.int8)


@app.command()
def project(
    genotypes: Path = typer.Argument(..., help="The panel people's genotypes (`panel_genotypes.py extract`)."),
    kinship_file: Path = typer.Option(..., "--kinship", help="The file `kinship` wrote for the same genotype file."),
    out: Path = typer.Option(..., help="Directory for the fold files."),
    fold: int = typer.Option(..., help="The fold to hold out, or -1 for nobody (the model on everyone)."),
    folds: int = typer.Option(5),
    panel_name: str = typer.Option("hgdp_1kg", "--panel"),
    cohort: Optional[Path] = typer.Option(None, help="A cohort's dosage file (`extra_class.py dosages`)."),
    singles: Optional[Path] = typer.Option(None, help="Dosage file of single samples (`sample-dosage`, `extra_class.py dosages`)."),
    extra_singles: Optional[Path] = typer.Option(None, help="A second file of single samples."),
) -> None:
    """Build the fold's PCA from the training people's genotypes and project everyone else onto it."""
    started = time.monotonic()
    panel = load_panel(panel_name)
    G, columns, _ = panel_genotypes(genotypes, panel)
    n_sites = G.shape[0]
    fold_of, _, _, _ = panel_folds(panel, columns, kinship_file, folds)
    test = np.flatnonzero(fold_of == fold)
    train = np.flatnonzero(fold_of != fold)
    pca = build_pca(G[:, train], COMPONENTS)
    gram = pca.U.T @ pca.U
    s_all = np.asarray(pca.s, dtype=np.float64)
    result: dict[str, np.ndarray] = {
        "train_idx": train, "test_idx": test, "s": s_all,
        "train_coords": (pca.V * s_all).astype(np.float32),
    }
    shipped = panel.model.pca
    typer.echo(json.dumps({
        "fold": fold, "train": int(train.shape[0]), "test": int(test.shape[0]),
        "missing_share_of_panel_genotypes": round(float((G == int(MISSING)).mean()), 6),
        "singular_values_first5": [round(float(x), 1) for x in s_all[:5]],
        "installed_panel_first5": [round(float(x), 1) for x in np.asarray(shipped.s)[:5]],
        "site_mean_correlation_with_installed": round(float(np.corrcoef(pca.mean[:, 0], shipped.mean[:, 0])[0, 1]), 5),
    }))

    supers = superpop_names(panel)
    super_of_person = np.array([str(s) for s in panel.model.superpops.tolist()])
    subs: list[tuple[ReferencePCA, np.ndarray]] = []
    for name in supers:
        members = train[super_of_person[train] == name]
        sub = build_pca(G[:, members], SUB_COMPONENTS)
        subs.append((sub, sub.U.T @ sub.U))
        result[f"sub_train_idx_{name}"] = members
        result[f"sub_train_coords_{name}"] = (sub.V * np.asarray(sub.s))[:, : SUB_VIEW["sub"][0]].astype(np.float32)

    def sub_coordinates(g: np.ndarray, keep: np.ndarray, restricted: bool) -> np.ndarray:
        return np.stack([project_person(sub, sub_gram, g, keep, SUB_VIEW, restricted)["sub"] for sub, sub_gram in subs])

    everything = np.ones(n_sites, dtype=bool)
    cohort_known = None
    if cohort is not None:
        cohort_known = np.load(cohort)["dosage_absent_missing"] != MISSING
    conditions: list[tuple[str, int, bool, tuple[str, ...]]] = [("all", 0, False, tuple(VIEWS))]
    conditions += [(f"restricted_{level}", level, True, tuple(VIEWS)) for level in LEVELS]
    conditions += [(f"meanfill_{level}", level, False, STORED_VIEWS) for level in LEVELS]
    for condition, level, restricted, views in conditions:
        coords = {view: np.zeros((test.shape[0], VIEWS[view][0]), dtype=np.float32) for view in views}
        sub_coords = np.zeros((test.shape[0], len(supers), SUB_VIEW["sub"][0]), dtype=np.float32)
        for row, person in enumerate(test.tolist()):
            keep = random_keep(person, level, n_sites) if level else everything
            for view, value in project_person(pca, gram, G[:, person], keep, {v: VIEWS[v] for v in views}, restricted).items():
                coords[view][row] = value
            if condition == "all" or restricted:
                sub_coords[row] = sub_coordinates(G[:, person], keep, restricted)
        for view, value in coords.items():
            result[f"test_{condition}_{view}"] = value
        if condition == "all" or restricted:
            result[f"subtest_{condition}"] = sub_coords
        typer.echo(f"fold {fold} {condition}: {time.monotonic() - started:.0f} s")

    if cohort_known is not None:
        rng = np.random.default_rng([SEED, 999])
        donors = rng.integers(0, cohort_known.shape[1], size=test.shape[0])
        coords = {view: np.zeros((test.shape[0], VIEWS[view][0]), dtype=np.float32) for view in STORED_VIEWS}
        sub_coords = np.zeros((test.shape[0], len(supers), SUB_VIEW["sub"][0]), dtype=np.float32)
        for row, person in enumerate(test.tolist()):
            keep = cohort_known[:, donors[row]]
            for view, value in project_person(pca, gram, G[:, person], keep, {v: VIEWS[v] for v in STORED_VIEWS}, True).items():
                coords[view][row] = value
            sub_coords[row] = sub_coordinates(G[:, person], keep, True)
        for view, value in coords.items():
            result[f"test_cohortmask_{view}"] = value
        result["subtest_cohortmask"] = sub_coords
        result["cohortmask_donor"] = donors
        for variant in ("dosage", "dosage_absent_missing"):
            D = load_extra(cohort, variant)
            for restricted in (True, False):
                tag = f"cohort_{variant}_{'restricted' if restricted else 'meanfill'}"
                coords = {view: np.zeros((D.shape[1], VIEWS[view][0]), dtype=np.float32) for view in VIEWS}
                for j in range(D.shape[1]):
                    for view, value in project_person(pca, gram, D[:, j], everything, VIEWS, restricted).items():
                        coords[view][j] = value
                for view, value in coords.items():
                    result[f"{tag}_{view}"] = value
            result[f"cohort_{variant}_sub"] = np.stack([sub_coordinates(D[:, j], everything, True) for j in range(D.shape[1])]).astype(np.float32)
        typer.echo(f"fold {fold} cohort: {time.monotonic() - started:.0f} s")

    names: list[str] = []
    vectors: list[np.ndarray] = []
    for path in (singles, extra_singles):
        if path is not None:
            stored = np.load(path)
            names += [str(x) for x in stored["samples"].tolist()]
            vectors += [stored["dosage"][:, j].astype(np.int8) for j in range(stored["dosage"].shape[1])]
    if vectors:
        for view in VIEWS:
            result[f"singles_{view}"] = np.stack([project_person(pca, gram, g, everything, VIEWS, True)[view] for g in vectors]).astype(np.float32)
        result["singles_sub"] = np.stack([sub_coordinates(g, everything, True) for g in vectors]).astype(np.float32)
        result["singles_names"] = np.array(names)
        result["singles_known_sites"] = np.array([int((g != int(MISSING)).sum()) for g in vectors])

    out.mkdir(parents=True, exist_ok=True)
    if fold < 0:
        np.savez_compressed(
            out / "model_pca.npz", mean=pca.mean[:, 0].astype(np.float32), std=pca.std[:, 0].astype(np.float32),
            U=pca.U.astype(np.float32), s=s_all.astype(np.float32), V=pca.V.astype(np.float32),
        )
        np.savez_compressed(out / "model_sub_pca.npz", **{
            f"{key}_{name}": value.astype(np.float32)
            for name, (sub, _) in zip(supers, subs, strict=True)
            for key, value in (("mean", sub.mean[:, 0]), ("std", sub.std[:, 0]), ("U", sub.U), ("s", np.asarray(sub.s)), ("V", sub.V))
        })
    result["seconds"] = np.array(time.monotonic() - started)
    np.savez_compressed(out / f"fold_{fold if fold >= 0 else 'all'}.npz", **result)
    typer.echo(f"fold {fold} done: {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    app()
