"""A European genome's nearest reference group, by likelihood over many nearly independent markers (RM23, D14).

The model is a naive-Bayes classifier. A reference group is described at each marker by how many of its people's
alleles are the alternate one; a genotype's probability in that group is the beta-binomial one for two alleles,
the group's counts shrunk toward the mean frequency of all groups with a prior worth `prior_alleles` alleles (so
a group of 15 people is pulled further than one of 210). A genome's log-likelihoods over the markers it is read
at are added per group, divided by one `temperature` and turned into probabilities. The temperature is there
because people of one group are not independent draws from one frequency vector: the spread of a person's score
is 2 to 25 times what independent markers would give, and without it every answer reads as certain.

**It is for Europeans only**: the classes are European, so `compute.run_european_population` answers only
behind the continental call. **A variant-only file is read with restoration** (`mixture.read_sample` and the
``restore`` rule of `mixture.likelihood_inputs`, the mixtures' own reading): the markers a file lists are the
ones where the genome differs from the reference, so scoring those alone reads every genome as unlike the groups
whose common allele is the reference's, and the answer changes (`listed_only_copies` exists to show that in a
test, never for use).

The file is built by `european_build` (``pipelines ancestry build-european-model``). How it was measured:
docs/ANCESTRY.md, "european_population".
"""

from __future__ import annotations

import io
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import polars as pl

from just_dna_pipelines.ancestry import mixture

#: Below this share of the model's markers read, no answer is given. Measured on the two public genomes by
#: taking markers away at random, ten draws each (docs/ANCESTRY.md). The leading label held in every draw down
#: to 38 % read, but the one temperature was fitted on full readings and does not scale with the markers read,
#: so the probabilities flatten as markers go: with 76 % read a leading 0.98 read 0.94 to 0.95 and a leading
#: 0.69 read 0.53 to 0.60; with 57 % read, 0.83 to 0.88 and 0.37 to 0.49; with 38 %, 0.60 to 0.67 and 0.26 to
#: 0.37. The floor is the lowest share tried at which a leading probability over one half stayed over one half.
MIN_SITE_SHARE: float = 0.75
#: A whole genome reads 95 to 96 % of the markers. Under this share the result says that its probabilities are
#: flatter than a full reading gives (with 86 % read, the same two read 0.96 to 0.97 and 0.59 to 0.66).
FULL_READING_SHARE: float = 0.9
#: A group under this probability is left out of a served list, as the fine model leaves it out.
MIN_REPORTED_PROBABILITY: float = 0.005


@dataclass(frozen=True)
class EuropeanModel:
    """The reference groups' allele counts at the model's markers, and the two fitted constants."""

    sites: pl.DataFrame  # chrom (String, no "chr"), pos (Int64, 1-based), ref, alt; in the file's order
    alt_counts: np.ndarray  # classes by sites: alternate alleles counted in the class
    allele_counts: np.ndarray  # classes by sites: alleles read in the class
    prior_mean: np.ndarray  # per site: the mean over classes of each class's frequency
    prior_alleles: float
    temperature: float
    classes: tuple[str, ...]  # as the reference data names them (`models.EUROPEAN_CLASS_LABELS` maps to labels)

    @property
    def n_sites(self) -> int:
        return self.sites.height


def prior_mean_of(alt_counts: np.ndarray, allele_counts: np.ndarray) -> np.ndarray:
    """The frequency every class is shrunk toward: the mean over classes of each class's own frequency (with half
    an allele of each kind added, so a class with nothing read at a site counts as one half)."""
    return ((alt_counts + 0.5) / (allele_counts + 1)).mean(axis=0)


def log_tables(alt_counts: np.ndarray, allele_counts: np.ndarray, prior_mean: np.ndarray, prior_alleles: float) -> np.ndarray:
    """``log P(genotype | class)`` per site for 0, 1 and 2 alternate copies: (3, classes, sites), float32.

    The posterior predictive of two alleles under a Beta(m p, m (1 - p)) prior on the class's frequency, m being
    `prior_alleles` and p the `prior_mean`.
    """
    a = alt_counts + prior_alleles * prior_mean
    b = (allele_counts - alt_counts) + prior_alleles * (1 - prior_mean)
    s = a + b
    den = np.log(s) + np.log(s + 1)
    return np.stack([
        np.log(b) + np.log(b + 1) - den,
        np.log(2) + np.log(a) + np.log(b) - den,
        np.log(a) + np.log(a + 1) - den,
    ]).astype(np.float32)


def model_tables(model: EuropeanModel) -> np.ndarray:
    return log_tables(model.alt_counts.astype(np.float32), model.allele_counts.astype(np.float32),
                      model.prior_mean, model.prior_alleles)


def score_people(copies: np.ndarray, tables: np.ndarray) -> np.ndarray:
    """Each person's summed log-likelihood per class: `copies` is sites by people (-1 where nothing was read),
    the answer people by classes."""
    scores = np.zeros((copies.shape[1], tables.shape[1]), dtype=np.float64)
    for genotype in range(3):
        scores += (copies == genotype).astype(np.float32).T @ tables[genotype].T
    return scores


def score_one(copies: np.ndarray, tables: np.ndarray) -> np.ndarray:
    """One person's summed log-likelihood per class, in double precision over the sites read."""
    scores = np.zeros(tables.shape[1], dtype=np.float64)
    for genotype in range(3):
        scores += tables[genotype][:, copies == genotype].sum(axis=1, dtype=np.float64)
    return scores


def posterior(scores: np.ndarray, temperature: float) -> np.ndarray:
    """Probabilities over the classes (the last axis) from log-likelihoods divided by the temperature."""
    scaled = (scores - scores.max(axis=-1, keepdims=True)) / temperature
    p = np.exp(scaled)
    return p / p.sum(axis=-1, keepdims=True)


def fit_temperature(scores: np.ndarray, labels: np.ndarray) -> float:
    """The temperature, on a fixed grid from 1 to about 3,000, under which the people's own classes are most
    probable (lowest mean log loss). `scores` must be ones no person contributed to."""
    best = (np.inf, 1.0)
    for temperature in np.logspace(0, 3.5, 141):
        own = posterior(scores, float(temperature))[np.arange(len(labels)), labels]
        best = min(best, (float(-np.log(np.maximum(own, 1e-300)).mean()), float(temperature)))
    return best[1]


# --------------------------------------------------------------------------- fitting


def class_counts(copies: np.ndarray, labels: np.ndarray, n_classes: int) -> tuple[np.ndarray, np.ndarray]:
    """Alternate alleles and alleles read per class and site, from sites by people copies (-1 unknown)."""
    alt = np.zeros((n_classes, copies.shape[0]), dtype=np.float32)
    alleles = np.zeros((n_classes, copies.shape[0]), dtype=np.float32)
    for k in range(n_classes):
        block = copies[:, labels == k]
        known = block >= 0
        alt[k] = np.where(known, block, 0).sum(axis=1, dtype=np.int64)
        alleles[k] = 2 * known.sum(axis=1, dtype=np.int64)
    return alt, alleles


@dataclass(frozen=True)
class Fitted:
    """A fitted model with each training person's score when left out of it."""

    model: EuropeanModel
    held_out_scores: np.ndarray  # people by classes
    labels: np.ndarray

    @property
    def held_out_accuracy(self) -> float:
        return float((self.held_out_scores.argmax(axis=1) == self.labels).mean())


def fit_model(
    sites: pl.DataFrame, copies: np.ndarray, labels: np.ndarray, classes: tuple[str, ...], prior_alleles: float
) -> Fitted:
    """The model from reference people's genotypes: `copies` is sites by people (-1 unknown), `labels` each
    person's index into `classes`.

    The temperature is fitted on scores no person contributed to: each person is scored against tables rebuilt
    without them, their class's counts **and the prior mean** both. Taking a person out of the class only leaks
    through the mean, most for small classes (a first run did that and reported 0.979 where the exact figure
    is 0.920).
    """
    alt, alleles = class_counts(copies, labels, len(classes))
    mean = prior_mean_of(alt, alleles)
    rows = np.arange(copies.shape[0])
    scores = np.zeros((copies.shape[1], len(classes)), dtype=np.float64)
    for person in range(copies.shape[1]):
        own = copies[:, person]
        known = own >= 0
        seen = np.where(known, own, 0)
        alt_out, alleles_out = alt.copy(), alleles.copy()
        alt_out[labels[person]] -= seen
        alleles_out[labels[person]] -= 2 * known
        tables = log_tables(alt_out, alleles_out, prior_mean_of(alt_out, alleles_out), prior_alleles)
        scores[person] = tables[seen, :, rows][known].sum(axis=0, dtype=np.float64)
    model = EuropeanModel(
        sites=sites.select(pl.col("chrom").cast(pl.String), pl.col("pos").cast(pl.Int64), "ref", "alt"),
        alt_counts=alt.astype(np.uint16), allele_counts=alleles.astype(np.uint16),
        prior_mean=mean.astype(np.float32), prior_alleles=float(prior_alleles),
        temperature=fit_temperature(scores, labels), classes=tuple(classes),
    )
    return Fitted(model, scores, labels)


# --------------------------------------------------------------------------- the file


def save_model(model: EuropeanModel, path: Path) -> None:
    """Write the model as an ``.npz`` whose bytes depend on its content alone (fixed entry order and dates), as
    `fine.save_fine_model` does, so one build gives one SHA-256."""
    arrays: dict[str, np.ndarray] = {
        "chrom": model.sites["chrom"].to_numpy().astype("U2"), "pos": model.sites["pos"].to_numpy().astype(np.int64),
        "ref": model.sites["ref"].to_numpy().astype("U1"), "alt": model.sites["alt"].to_numpy().astype("U1"),
        "alt_counts": model.alt_counts.astype(np.uint16), "allele_counts": model.allele_counts.astype(np.uint16),
        "prior_mean": model.prior_mean.astype(np.float32),
        "prior_alleles": np.array(model.prior_alleles, dtype=np.float64),
        "temperature": np.array(model.temperature, dtype=np.float64), "classes": np.array(model.classes),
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


def load_model(path: Path) -> EuropeanModel:
    with np.load(path, allow_pickle=False) as stored:
        return EuropeanModel(
            sites=pl.DataFrame({
                "chrom": stored["chrom"].astype(str), "pos": stored["pos"].astype(np.int64),
                "ref": stored["ref"].astype(str), "alt": stored["alt"].astype(str),
            }, schema={"chrom": pl.String, "pos": pl.Int64, "ref": pl.String, "alt": pl.String}),
            alt_counts=stored["alt_counts"], allele_counts=stored["allele_counts"], prior_mean=stored["prior_mean"],
            prior_alleles=float(stored["prior_alleles"]), temperature=float(stored["temperature"]),
            classes=tuple(str(name) for name in stored["classes"]),
        )


# --------------------------------------------------------------------------- a sample


@dataclass(frozen=True)
class SampleCopies:
    """One sample at the model's markers, in the model's order, with how its file was read."""

    copies: Optional[np.ndarray]  # int8, -1 where nothing is read; None where the file's absences cannot be read
    restoration_enabled: bool
    restoration: str
    marker_status: dict[str, int]
    hard_region_mask: bool
    hard_regions_reason: str
    left_out_in_hard_regions: int

    @property
    def sites_read(self) -> int:
        return 0 if self.copies is None else int((self.copies >= 0).sum())


def _in_model_order(model: EuropeanModel, frame: pl.DataFrame) -> np.ndarray:
    """`frame`'s copies (rows are markers that are read) as one int8 per model marker, -1 for the rest."""
    aligned = model.sites.with_row_index("row").join(
        frame.select("chrom", "pos", "copies"), on=["chrom", "pos"], how="left").sort("row")
    return aligned["copies"].fill_null(-1).cast(pl.Int8).to_numpy()


def read_sample(model: EuropeanModel, normalized: Path) -> SampleCopies:
    """The sample's copies at the model's markers, read as the mixtures read a file: passing calls and the
    absent markers restoration reads as reference, both outside the hard-region mask (`mixture.read_sample`,
    `mixture.likelihood_inputs` under ``restore``). Where restoration is off for the file nothing is read:
    the verdict and its reason are restoration's own, never a second rule here."""
    sample = mixture.read_sample(model.sites, normalized)
    copies = None
    if sample.restoration_enabled:
        used, _ = mixture.likelihood_inputs(sample.frame, "restore")
        copies = _in_model_order(model, used)
    return SampleCopies(
        copies=copies, restoration_enabled=sample.restoration_enabled, restoration=sample.restoration_reason,
        marker_status=sample.counts, hard_region_mask=sample.hard_region_mask,
        hard_regions_reason=sample.hard_regions_reason,
        left_out_in_hard_regions=sample.called_in_hard_regions if sample.restoration_enabled else 0,
    )


def listed_only_copies(model: EuropeanModel, normalized: Path) -> np.ndarray:
    """The wrong reading, for tests: only the markers the file lists, every absent one left out."""
    frame = mixture.called_copies(model.sites, normalized)
    return _in_model_order(model, frame.filter(pl.col("status") == "called"))


@dataclass(frozen=True)
class Prediction:
    ranked: list[tuple[str, float]]  # class as the model names it, probability; most probable first
    sites_read: int


def classify(model: EuropeanModel, copies: np.ndarray) -> Prediction:
    """Probabilities over the model's classes for one person's copies (-1 where nothing was read)."""
    probabilities = posterior(score_one(copies, model_tables(model)), model.temperature)
    order = sorted(range(len(model.classes)), key=lambda k: (-probabilities[k], model.classes[k]))
    return Prediction([(model.classes[k], float(probabilities[k])) for k in order], int((copies >= 0).sum()))
