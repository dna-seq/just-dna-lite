"""RM23: does an extra cohort differ from the panel's people by ancestry or by how it was sequenced?

Checks that need no classifier, on the cohort's genotypes at the panel's sites beside the panel
people's real genotypes (the classifier checks are `real_classify.py cohort`):

- the sites the cohort's file does not list or cannot be read at, and how common the alternate allele
  is there among the panel's people of the same broad group;
- per person: share of sites unknown, share heterozygous, squared norm of the standardised genotypes;
- Hudson's Fst between the cohort and each population of the broad group, beside the same table for a
  panel population named as the geographic neighbour;
- per-site allele-frequency tests between pairs of populations: a batch effect shows as a tail of
  sites far beyond what the pair's overall divergence gives;
- departures from Hardy-Weinberg proportions within each population: genotyping artefacts show as
  sites with far too many or too few heterozygotes, whatever the ancestry.

Run from this folder: ``uv run python cohort_batch.py --help``.
"""

import json
from pathlib import Path

import numpy as np
import typer

from panel_classifier import MISSING, load_panel
from real_genotypes import SECOND_DEGREE, king_robust, panel_genotypes, standardise

app = typer.Typer(add_completion=False, help=__doc__)
MIN_KNOWN_SHARE = 0.9
MIN_MAF_FOR_HWE = 0.05


def allele_frequency(G: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Alternate-allele frequency per site and the number of alleles it rests on."""
    known = G != int(MISSING)
    alleles = 2.0 * known.sum(axis=1)
    return np.where(known, G, 0).sum(axis=1) / np.maximum(alleles, 1.0), alleles


def hudson_fst(A: np.ndarray, B: np.ndarray) -> float:
    """Hudson's Fst as a ratio of sums over sites (Bhatia 2013), with the sample-size correction."""
    p1, n1 = allele_frequency(A)
    p2, n2 = allele_frequency(B)
    ok = (n1 > 2) & (n2 > 2)
    p1, p2, n1, n2 = p1[ok], p2[ok], n1[ok], n2[ok]
    numerator = np.square(p1 - p2) - p1 * (1 - p1) / (n1 - 1) - p2 * (1 - p2) / (n2 - 1)
    return float(numerator.sum() / (p1 * (1 - p2) + p2 * (1 - p1)).sum())


def frequency_test(A: np.ndarray, B: np.ndarray) -> dict:
    """Per-site chi-square of the allele-frequency difference; its median over the null's median (the
    inflation the pair's divergence gives every site) and the share of sites far beyond that."""
    p1, n1 = allele_frequency(A)
    p2, n2 = allele_frequency(B)
    pooled = (p1 * n1 + p2 * n2) / np.maximum(n1 + n2, 1.0)
    ok = (n1 > 2) & (n2 > 2) & (pooled > 0.02) & (pooled < 0.98)
    chi = np.square(p1[ok] - p2[ok]) / (pooled[ok] * (1 - pooled[ok]) * (1 / n1[ok] + 1 / n2[ok]))
    inflation = float(np.median(chi) / 0.4549)
    scaled = chi / inflation
    return {
        "sites": int(ok.sum()), "inflation": round(inflation, 3),
        "share_scaled_chi_over_15": round(float((scaled > 15).mean()), 5),
        "share_scaled_chi_over_30": round(float((scaled > 30).mean()), 5),
        "expected_share_over_15_under_null": 0.00011, "largest_scaled_chi": round(float(scaled.max()), 1),
    }


def hardy_weinberg(G: np.ndarray) -> dict:
    """Sites with a common allele in this population: the mean inbreeding coefficient and the share of
    sites whose chi-square (n F^2) exceeds 20, split by too many and too few heterozygotes."""
    known = G != int(MISSING)
    n = known.sum(axis=1)
    p, _ = allele_frequency(G)
    expected = 2.0 * p * (1 - p)
    ok = (np.minimum(p, 1 - p) >= MIN_MAF_FOR_HWE) & (n >= MIN_KNOWN_SHARE * G.shape[1])
    F = 1.0 - ((G == 1).sum(axis=1)[ok] / n[ok]) / expected[ok]
    chi = n[ok] * np.square(F)
    return {
        "sites": int(ok.sum()), "mean_F": round(float(F.mean()), 4),
        "share_het_excess_chi_over_20": round(float(((chi > 20) & (F < 0)).mean()), 5),
        "share_het_deficit_chi_over_20": round(float(((chi > 20) & (F > 0)).mean()), 5),
    }


def per_person(G: np.ndarray, mean: np.ndarray, std: np.ndarray) -> dict:
    known = G != int(MISSING)
    het = (G == 1).sum(axis=0) / np.maximum(known.sum(axis=0), 1)
    X, _, _ = standardise(G, mean, std)
    norm = np.square(X).sum(axis=0) / np.maximum(known.sum(axis=0), 1)
    return {
        "n": int(G.shape[1]), "unknown_share_mean": round(float(1 - known.mean()), 4),
        "heterozygous_share_mean": round(float(het.mean()), 4), "heterozygous_share_sd": round(float(het.std()), 4),
        "standardised_norm_per_site_mean": round(float(norm.mean()), 4), "standardised_norm_per_site_sd": round(float(norm.std()), 4),
    }


@app.command()
def main(
    genotypes: Path = typer.Argument(..., help="The panel people's genotypes (`panel_genotypes.py extract`)."),
    cohort: Path = typer.Option(..., help="The cohort's dosage file (`extra_class.py dosages`)."),
    out: Path = typer.Option(..., help="The result JSON."),
    panel_name: str = typer.Option("hgdp_1kg", "--panel"),
    label: str = typer.Option("Ukrainian"),
    superpop: str = typer.Option("EUR"),
    neighbour: str = typer.Option("Russian", help="The panel population geography puts nearest the cohort."),
    hwe_populations: str = typer.Option("CEU,GBR,FIN,TSI,IBS"),
) -> None:
    panel = load_panel(panel_name)
    G, _, _ = panel_genotypes(genotypes, panel)
    stored = np.load(cohort)
    D = stored["dosage_absent_missing"].astype(np.int8)
    listed = stored["listed"]
    populations = np.array([str(p) for p in panel.model.populations.tolist()])
    in_super = np.array([str(s) for s in panel.model.superpops.tolist()]) == superpop
    names = sorted(set(populations[in_super].tolist()))
    broad_frequency, _ = allele_frequency(G[:, in_super])
    site_known = (D != int(MISSING)).mean(axis=1)
    unusable = listed & (site_known == 0)
    good = site_known >= MIN_KNOWN_SHARE
    result: dict = {"cohort": label, "people": int(D.shape[1])}
    result["sites"] = {
        "panel": int(D.shape[0]), "listed": int(listed.sum()), "not_listed": int((~listed).sum()),
        "listed_but_unreadable_for_everyone": int(unusable.sum()), "known_for_at_least_90_percent": int(good.sum()),
        "broad_group_alt_frequency_mean": {
            "known_for_at_least_90_percent": round(float(broad_frequency[good].mean()), 4),
            "not_listed": round(float(broad_frequency[~listed].mean()), 4),
            "listed_but_unreadable": round(float(broad_frequency[unusable].mean()), 4),
        },
        "not_listed_where_all_reference_is_unlikely": int(((1 - broad_frequency[~listed]) ** (2 * D.shape[1]) < 0.01).sum()),
        "share_of_not_listed_with_broad_alt_frequency_over_0.05": round(float((broad_frequency[~listed] > 0.05).mean()), 4),
    }
    mean, std = panel.model.pca.mean[:, 0], panel.model.pca.std[:, 0]
    Gg, Dg = G[good], D[good]
    result["per_person_at_well_read_sites"] = {label: per_person(Dg, mean[good], std[good])}
    for name in names:
        result["per_person_at_well_read_sites"][name] = per_person(Gg[:, populations == name], mean[good], std[good])
    groups = {name: Gg[:, populations == name] for name in names}
    groups[label] = Dg
    result["fst"] = {
        a: {b: round(hudson_fst(groups[a], groups[b]), 5) for b in [*names, label] if b != a} for a in (label, neighbour, "CEU")
    }
    others = [n for n in names if n not in (neighbour,)]
    result["fst_rank_correlation_with_neighbour"] = round(float(np.corrcoef(
        np.argsort(np.argsort([result["fst"][label][n] for n in others])),
        np.argsort(np.argsort([result["fst"][neighbour][n] for n in others])))[0, 1]), 3)
    pairs = [(label, "CEU"), (label, neighbour), (label, "FIN"), (neighbour, "CEU"), ("FIN", "CEU"), ("GBR", "CEU"), ("TSI", "CEU"), ("IBS", "TSI")]
    result["frequency_tests"] = {f"{a} vs {b}": frequency_test(groups[a], groups[b]) for a, b in pairs}
    result["hardy_weinberg"] = {name: hardy_weinberg(groups[name]) for name in [label, *hwe_populations.split(",")]}
    difference = {name: allele_frequency(groups[name])[0] - allele_frequency(groups["CEU"])[0] for name in (label, neighbour, "FIN", "TSI")}
    result["correlation_of_frequency_difference_from_CEU"] = {
        f"{label} with {name}": round(float(np.corrcoef(difference[label], difference[name])[0, 1]), 3) for name in (neighbour, "FIN", "TSI")
    } | {f"{neighbour} with FIN": round(float(np.corrcoef(difference[neighbour], difference["FIN"])[0, 1]), 3)}
    kin = king_robust(D[listed])
    np.fill_diagonal(kin, 0.0)
    result["cohort_pairs_second_degree_or_closer"] = int((np.triu(kin) > SECOND_DEGREE).sum())
    result["cohort_largest_kinship"] = round(float(kin.max()), 3)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    typer.echo(json.dumps(result, indent=1))


if __name__ == "__main__":
    app()
