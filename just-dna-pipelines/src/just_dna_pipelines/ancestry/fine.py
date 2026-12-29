"""The fine-population model: a genome's nearest populations in a reference panel (roadmap RM23).

A genome is read at the panel's sites, placed on the panel's principal axes and given a probability for each
of the panel's populations from a distance-weighted vote of its nearest reference people. What was measured,
on real held-out genotypes of the panel's own people, is in ``docs/ancestry/panel_classifier.md`` (round 2);
the choices below follow it:

- **30 axes**, not the 10 just-prs reads: 0.87 against 0.80 for the leading population.
- **A distance-weighted vote** in coordinates whitened by the pooled within-population covariance: as exact as
  a Gaussian or a logistic model at 30 axes and the best calibrated of the three.
- **Sites the file does not show are left out of the placement** (just-vcf's `project_restricted`, the PCA
  recomputed on the kept sites). Setting them to the panel's mean pulls the genome to the panel's centre: with
  60 % of sites missing the leading population was right for 0.12 of people that way and 0.84 this way.
- **Labels are merged** where the panel cannot tell them apart (`models.LABEL_MERGES`).
- **A genome far from every population's centre is said to be so** (`CLOSE_DISTANCE`).

The model file holds the panel people's whitened coordinates and nothing of the panel's sites: a run needs the
panel itself too, which just-prs installs (`hgdp_1kg`, about 18 MB).
"""

import io
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

import numpy as np
import polars as pl
from just_prs import ancestry_adapter, resolve_cache_dir
from just_prs.hf import pull_ancestry_model
from just_vcf.ancestry._projection import DEFAULT_MISSING, ReferencePCA, project_samples, standardize
from just_vcf.ancestry.pca import PcaPanel, load_pca_panel, panel_paths, project_restricted
from just_vcf.ancestry.sites import facet_of, site_dosages

from just_dna_pipelines.ancestry.models import FINE_POPULATIONS, LABEL_MERGES
from just_dna_pipelines.annotation.restoration import VCF_FACET_NAME, chip_refusal

PANEL = "hgdp_1kg"
ASSEMBLY = "GRCh38"
#: Axes read. The panel stores 40; the singular values flatten into noise from about the 25th.
DIM = 30
KNN_K = 20
#: Share of the diagonal mixed into the within-population covariance before whitening.
WITHIN_SHRINKAGE = 0.1
#: One temperature for the vote's log shares, cross-fitted on real held-out projections of the panel's people
#: (five folds by person, 30 axes; docs/ancestry/panel_classifier.md, round 2). Below 1: it sharpens the vote.
TEMPERATURE = 0.44668359215096326
#: A genome further than this (whitened units, 30 axes) from every population's centre is "not close to any
#: population in the panel". It is the 95th percentile of that distance over the panel's 3,330 people, each
#: projected from their own genotypes onto a PCA built without them (median 4.16, 99th percentile 10.85); so
#: 5 % of people whose population is in the panel are flagged too, 1 % of Europeans. The two public genomes,
#: whose populations are not in the panel, lie at 9.3 and 8.6.
CLOSE_DISTANCE = 7.68
#: Below this share of the panel's sites read, no placement is made. The restricted projection was measured
#: down to 40 % of sites kept (60 % removed at random); below that nothing is known.
MIN_SITE_COVERAGE = 0.4
#: A variant-only file that lists fewer of the panel's sites than this is no whole genome, and its gaps say
#: nothing (just-prs's `MIN_WHOLE_GENOME_SITE_SHARE`: everyone differs from the reference at about half of them).
MIN_WHOLE_GENOME_SITE_SHARE = 0.4
#: Of the sites read, at least this share must read as two copies of the reference allele, or no placement is
#: made: the sites are then the ones where the person differs from the reference, no sample of their genome. That
#: is a file where one record carries `<*>`, so an absent site is unknown, while the others are variants alone
#: (issue 72). An ordinary genome reads as reference at about half of the sites, a genotyping chip lists such sites.
MIN_REFERENCE_SHARE = 0.1
#: Labels below this probability are left out of a result. The vote's smoothing gives every label a little
#: (about 0.001 each), which is no finding; so a result's listed probabilities add up to a little under 1.
MIN_REPORTED_PROBABILITY = 0.005
MAX_REPORTED_LABELS = 10


class PanelUnavailable(FileNotFoundError):
    """The reference panel is not on this machine and could not be fetched."""


class ModelMismatch(ValueError):
    """The model file and the installed panel do not belong together."""


# --- the classifier ----------------------------------------------------------------------------


def fit_whitening(X: np.ndarray, y: np.ndarray, n_classes: int) -> tuple[np.ndarray, np.ndarray]:
    """`(centre, transform)`: `(X - centre) @ transform` has the identity as its pooled within-class
    covariance (shrunk towards its diagonal by `WITHIN_SHRINKAGE`)."""
    within = np.zeros((X.shape[1], X.shape[1]))
    for cls in range(n_classes):
        rows = X[y == cls]
        if rows.shape[0] > 1:
            centred = rows - rows.mean(axis=0)
            within += centred.T @ centred
    within /= max(X.shape[0] - n_classes, 1)
    within = (1.0 - WITHIN_SHRINKAGE) * within + WITHIN_SHRINKAGE * np.diag(np.diag(within))
    values, vectors = np.linalg.eigh(within)
    return X.mean(axis=0), vectors / np.sqrt(np.maximum(values, 1e-12))


def log_softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=-1, keepdims=True)
    return shifted - np.log(np.exp(shifted).sum(axis=-1, keepdims=True))


def weighted_votes(query: np.ndarray, reference: np.ndarray, labels: np.ndarray, n_classes: int, k: int = KNN_K) -> np.ndarray:
    """Log vote shares of the `k` nearest reference people to one whitened point, each weighing
    1 / (1 + squared distance), with a light smoothing so no population reads as impossible."""
    distance = np.square(reference - query[None, :]).sum(axis=1)
    nearest = np.argsort(distance, kind="stable")[:k]
    votes = np.full(n_classes, 0.01)
    np.add.at(votes, labels[nearest], 1.0 / (1.0 + distance[nearest]))
    return np.log(votes / votes.sum())


@dataclass(frozen=True)
class FineModel:
    """Everything a placement on the panel's axes is read with."""

    panel: str
    dim: int
    knn_k: int
    temperature: float
    distance_threshold: float
    centre: np.ndarray        # (dim,)
    transform: np.ndarray     # (dim, dim)
    reference: np.ndarray     # (people, dim), whitened
    reference_labels: np.ndarray  # (people,), index into `populations`
    centroids: np.ndarray     # (populations, dim), whitened
    populations: tuple[str, ...]
    superpops: tuple[str, ...]    # one per population
    n_sites: int

    def whiten(self, coords: np.ndarray) -> np.ndarray:
        return (coords - self.centre) @ self.transform


@dataclass(frozen=True)
class FinePrediction:
    """One genome's placement."""

    probabilities: dict[str, float]   # merged label -> probability, every label, sums to 1
    broad: dict[str, float]           # broad group -> probability
    distance: float                   # to the nearest population centre, whitened units
    close_to_panel: bool

    @property
    def ranked(self) -> list[tuple[str, float]]:
        return sorted(self.probabilities.items(), key=lambda item: (-item[1], item[0]))


def fit_fine_model(
    coords: np.ndarray,
    populations: np.ndarray,
    superpops: np.ndarray,
    *,
    panel: str = PANEL,
    n_sites: int = 0,
    knn_k: int = KNN_K,
    temperature: float = TEMPERATURE,
    distance_threshold: float = CLOSE_DISTANCE,
) -> FineModel:
    """The model for reference people at `coords` (people by axes) with one population and one broad group each.

    Fitted on the panel's own labels, unmerged: merging happens when a genome is read (`classify`), by adding
    the probabilities of labels that are one population, as the measurement did.
    """
    names = sorted({str(p) for p in populations.tolist()})
    index = {name: i for i, name in enumerate(names)}
    y = np.array([index[str(p)] for p in populations.tolist()], dtype=np.int64)
    super_of = {str(p): str(s) for p, s in zip(populations.tolist(), superpops.tolist(), strict=True)}
    X = np.asarray(coords, dtype=np.float64)
    centre, transform = fit_whitening(X, y, len(names))
    Z = (X - centre) @ transform
    centroids = np.stack([Z[y == cls].mean(axis=0) for cls in range(len(names))])
    return FineModel(
        panel=panel, dim=int(X.shape[1]), knn_k=knn_k, temperature=float(temperature),
        distance_threshold=float(distance_threshold),
        centre=centre.astype(np.float32), transform=transform.astype(np.float32),
        reference=Z.astype(np.float32), reference_labels=y.astype(np.int16),
        centroids=centroids.astype(np.float32),
        populations=tuple(names), superpops=tuple(super_of[n] for n in names), n_sites=int(n_sites),
    )


def classify(model: FineModel, coords: np.ndarray, merges: Optional[Mapping[str, str]] = None) -> FinePrediction:
    """The distribution over the panel's populations for a genome at `coords` (the panel's axes, unwhitened).

    Populations in `merges` (default `models.LABEL_MERGES`) are reported under one label, their probabilities
    added. The distance is to the nearest centre of the panel's own, unmerged populations.
    """
    merges = LABEL_MERGES if merges is None else merges
    z = model.whiten(np.asarray(coords, dtype=np.float64)[: model.dim])
    reference = model.reference.astype(np.float64)
    raw = weighted_votes(z, reference, model.reference_labels.astype(np.int64), len(model.populations), model.knn_k)
    p = np.exp(log_softmax(raw / model.temperature))
    probabilities: dict[str, float] = {}
    broad: dict[str, float] = {}
    for name, group, value in zip(model.populations, model.superpops, p.tolist(), strict=True):
        label = merges.get(name, name)
        probabilities[label] = probabilities.get(label, 0.0) + value
        broad[group] = broad.get(group, 0.0) + value
    distance = float(np.sqrt(np.square(model.centroids.astype(np.float64) - z[None, :]).sum(axis=1)).min())
    return FinePrediction(probabilities=probabilities, broad=broad, distance=distance,
                          close_to_panel=distance <= model.distance_threshold)


# --- projection --------------------------------------------------------------------------------


def pca_at(pca: ReferencePCA, dim: int) -> ReferencePCA:
    """The panel's PCA read at `dim` axes (just-vcf's default reads 10 of the stored ones)."""
    online = int(np.asarray(pca.s).shape[0])
    if dim > online:
        raise ModelMismatch(f"the panel stores {online} axes, the model reads {dim}")
    return ReferencePCA(pca.mean, pca.std, np.asarray(pca.s, dtype=np.float64), pca.V, pca.U, dim, min(2 * dim, online), online)


def panel_coordinates(pca: ReferencePCA, dim: int) -> np.ndarray:
    """The reference people's stored coordinates on the first `dim` axes."""
    return (pca.V * np.asarray(pca.s, dtype=np.float64))[:, :dim]


def project_dosage(pca: ReferencePCA, dosage: np.ndarray, dim: int, restricted: bool = True) -> np.ndarray:
    """A genome's coordinates on the panel's first `dim` axes from its effect-allele dosage per panel site
    (`DEFAULT_MISSING` where unknown).

    `restricted` (what a run uses) leaves the unknown sites out and recomputes the PCA on the rest.
    `restricted=False` is just-vcf's `project_samples`, which sets them to the panel's mean; it is kept so the
    difference can be tested, not for use on a file with gaps.
    """
    model = pca_at(pca, dim)
    if not restricted:
        return project_samples(model, np.asarray(dosage, dtype=np.float64).reshape((-1, 1)).copy())[0]
    known = np.asarray(dosage) != DEFAULT_MISSING
    target = np.asarray(dosage, dtype=np.float64).reshape((-1, 1)).copy()
    standardize(target, model.mean, model.std, miss=DEFAULT_MISSING)
    return project_restricted(model, target, known)


# --- the model file ----------------------------------------------------------------------------


def save_fine_model(model: FineModel, path: Path) -> None:
    """Write the model as an ``.npz`` whose bytes depend on its content alone (fixed entry order and dates),
    so the same panel gives the same SHA-256 on the same numeric libraries."""
    arrays: dict[str, np.ndarray] = {
        "panel": np.array(model.panel), "dim": np.array(model.dim, dtype=np.int64),
        "knn_k": np.array(model.knn_k, dtype=np.int64), "n_sites": np.array(model.n_sites, dtype=np.int64),
        "temperature": np.array(model.temperature, dtype=np.float64),
        "distance_threshold": np.array(model.distance_threshold, dtype=np.float64),
        "centre": model.centre, "transform": model.transform, "reference": model.reference,
        "reference_labels": model.reference_labels, "centroids": model.centroids,
        "populations": np.array(model.populations), "superpops": np.array(model.superpops),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".writing")
    with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(arrays):
            buffer = io.BytesIO()
            np.lib.format.write_array(buffer, np.asarray(arrays[name]), allow_pickle=False)
            info = zipfile.ZipInfo(f"{name}.npy", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, buffer.getvalue())
    os.replace(partial, path)


def load_fine_model(path: Path) -> FineModel:
    with np.load(path, allow_pickle=False) as stored:
        return FineModel(
            panel=str(stored["panel"]), dim=int(stored["dim"]), knn_k=int(stored["knn_k"]),
            temperature=float(stored["temperature"]), distance_threshold=float(stored["distance_threshold"]),
            centre=stored["centre"], transform=stored["transform"], reference=stored["reference"],
            reference_labels=stored["reference_labels"], centroids=stored["centroids"],
            populations=tuple(str(n) for n in stored["populations"].tolist()),
            superpops=tuple(str(n) for n in stored["superpops"].tolist()), n_sites=int(stored["n_sites"]),
        )


# --- the installed panel -----------------------------------------------------------------------


def panel_dir() -> Path:
    """Where just-prs keeps its reference panels."""
    return resolve_cache_dir() / "ancestry"


def load_panel(name: str = PANEL) -> PcaPanel:
    """The installed panel, fetched by just-prs's own download when it is not on this machine yet."""
    directory = panel_dir()
    paths = panel_paths(directory, name, ASSEMBLY)
    if not all(path.exists() for path in paths.values()):
        pull_ancestry_model(directory, name, ASSEMBLY)
    if not all(path.exists() for path in paths.values()):
        raise PanelUnavailable(
            f"The reference panel {name} ({ASSEMBLY}) is not on this machine and could not be fetched "
            f"(expected under the just-prs cache, ancestry/)."
        )
    return load_pca_panel(directory, name, ASSEMBLY)


def registered_labels() -> dict[str, str]:
    """Every label the registry names, with its broad group."""
    return {group.id: broad for broad, groups in FINE_POPULATIONS.items() for group in groups}


def build_from_panel(panel: PcaPanel) -> FineModel:
    """The model fitted on every person of the installed panel, with the measured temperature and distance.

    Refuses a panel whose populations, once merged, are not the registry's labels in the registry's broad
    groups: a label would be served without a name, or a registered label could never be given.
    """
    given = {
        LABEL_MERGES.get(str(p), str(p)): str(s)
        for p, s in zip(panel.populations.tolist(), panel.superpops.tolist(), strict=True)
    }
    registered = registered_labels()
    if given != registered:
        raise ModelMismatch(
            f"panel {panel.name} does not hold the populations the registry names: only in the panel "
            f"{sorted(set(given.items()) - set(registered.items()))}, only in the registry "
            f"{sorted(set(registered.items()) - set(given.items()))}"
        )
    return fit_fine_model(
        panel_coordinates(panel.pca, DIM), panel.populations, panel.superpops,
        panel=panel.name, n_sites=panel.sites.height,
    )


def check_model_fits_panel(model: FineModel, panel: PcaPanel) -> None:
    """Raise `ModelMismatch` unless the model was built from this panel: same name, people and sites."""
    people = int(panel.populations.shape[0])
    if (model.panel, model.reference.shape[0], model.n_sites) != (panel.name, people, panel.sites.height):
        raise ModelMismatch(
            f"the model file was built from panel {model.panel} with {model.reference.shape[0]} people and "
            f"{model.n_sites} sites; the installed {panel.name} has {people} people and {panel.sites.height} sites. "
            f"Rebuild it with `pipelines ancestry build-fine-model`."
        )


# --- reading a sample --------------------------------------------------------------------------


@dataclass(frozen=True)
class PanelDosage:
    """A sample at the panel's sites."""

    dosage: np.ndarray  # effect-allele copies per site, `DEFAULT_MISSING` where unknown
    n_panel: int
    n_observed: int
    n_absent_as_reference: int
    n_unusable: int
    whole_genome: bool  # False: the file lists too few of the sites for its gaps to mean anything

    @property
    def reference_share(self) -> float:
        """Of the sites read, the share with no copy of the effect allele (the panel's effect allele is its ALT)."""
        return float((self.dosage == 0).sum()) / self.n_used if self.n_used else 0.0

    @property
    def n_used(self) -> int:
        return self.n_observed + self.n_absent_as_reference


def read_panel_dosage(normalized: Path, panel: PcaPanel) -> PanelDosage:
    """The sample's effect-allele dosage at each panel site, read as just-prs reads it for its own call.

    just-vcf decides what an absent site means from the file itself: reference in a variant-only whole
    genome, unknown otherwise (a gVCF's gaps, an array). As just-prs does, a variant-only file that lists
    fewer than `MIN_WHOLE_GENOME_SITE_SHARE` of the sites is not taken for a whole genome, and its absent
    sites stay unknown. Unknown sites are `DEFAULT_MISSING`; the projection leaves them out.
    """
    lf = pl.scan_parquet(normalized)
    columns = lf.collect_schema().names()
    if "pos" not in columns and "start" in columns:
        lf = lf.rename({"start": "pos"})
    if "end" in lf.collect_schema().names():
        lf = lf.drop("end")
    loaded = ancestry_adapter.loaded_from_genotypes(lf, ASSEMBLY)
    # just-prs's own step before it reads a panel: a record that does not describe the panel's site in
    # either orientation stays present as an unknown instead of being read as a matching genotype.
    sample = ancestry_adapter._panel_input(loaded, panel_dir(), panel.name)
    absence = sample.facets.select("absence_means").collect().item()
    whole_genome = True
    if absence == "weak_reference":
        share = sample.calls.select(pl.struct("chrom", "pos").n_unique()).collect().item() / panel.sites.height
        # A genotyping chip is no whole genome however many of the panel's sites it lists: a position it does
        # not list was not tested (`restoration.chip_refusal`, the record beside the parquet), so the share
        # rule is not what decides for it.
        if share < MIN_WHOLE_GENOME_SITE_SHARE or chip_refusal(normalized.with_name(VCF_FACET_NAME)):
            whole_genome = False
            sample = sample.model_copy(update={
                "facets": sample.facets.with_columns(pl.lit("unknown").alias("absence_means")),
            })
    counts = site_dosages(sample, facet_of(sample), panel.sites)
    return PanelDosage(
        dosage=counts.dosage, n_panel=int(counts.dosage.shape[0]), n_observed=counts.n_observed,
        n_absent_as_reference=counts.n_absent_as_reference, n_unusable=counts.n_unusable, whole_genome=whole_genome,
    )
