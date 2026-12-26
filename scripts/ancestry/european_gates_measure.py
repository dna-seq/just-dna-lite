"""What the European gate refuses and what it costs, measured on reference people and simulated children
(docs/ANCESTRY.md, "The gate by the gnomAD mixture, measured for the European model").

For every person it fits the gnomAD mixture at the marker table's sites (`mixture.fit_admixture`, the app's own
fit), applies the gate's rule (`compute.reads_as_european`, the rule `compute.european_gate` applies to a sample's
stored answer) and scores the person with the installed `european_population` model. Per group it prints how
many the gate refuses, on which limit, and what the model would have said for the refused and says for the kept.

People:

- ``--panel PREFIX``: a PLINK fileset on GRCh38 of HGDP + 1000 Genomes people at the gnomAD markers and the
  model's sites (made with plink2 from the PGS Catalog's pgen: ``--extract`` the two site lists as
  ``chrom:pos:ref:alt`` ids, ``--keep`` the unrelated people of the populations wanted, ``--make-bed``), with
  ``--sample-table`` the panel's ``.psam``. Children are simulated from pairs of these people, one allele drawn
  from each parent at every site, and grandchildren from such a child and another person.
- ``--arrays PREFIX...``: the Estonian Biocentre's filesets on GRCh37, read at the markers their arrays hold.

Nothing is trained here, and no one of these people is in the model's Eastern European reference; the panel's
Europeans are in its other reference groups, so for them only the gate's verdict is new. gnomAD's group
frequencies were themselves computed with HGDP and 1000 Genomes people among many others, so the panel people
are not strangers to the mixture either.

usage: uv run python scripts/ancestry/european_gates_measure.py --panel PREFIX --sample-table PSAM [--arrays ...] --out OUT.json
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Optional

import numpy as np
import polars as pl
import typer
from pyliftover import LiftOver

from just_dna_pipelines.ancestry import artefacts, compute, european, mixture
from just_dna_pipelines.ancestry.models import (
    EUROPEAN_CLASS_LABELS,
    EUROPEAN_POPULATION,
    GNOMAD_MIXTURE,
    group_short_name,
)
from just_dna_pipelines.ancestry.plink_files import estonian_biocentre_group, grch37_to_grch38, place_at_sites, read_fileset
from just_dna_pipelines.annotation.liftover import default_liftover_inputs
from just_dna_pipelines.runtime import load_env

SEED = 20261226
CHILDREN = 20
#: Simulated children: (name, first parent's population, second parent's population).
CROSSES: tuple[tuple[str, str, str], ...] = (
    ("child of a north-western European (CEU) and a Han Chinese (CHB)", "CEU", "CHB"),
    ("child of a north-western European (CEU) and a Yoruba (YRI)", "CEU", "YRI"),
    ("child of a Tuscan (TSI) and a Punjabi (PJL)", "TSI", "PJL"),
    ("child of a north-western European (CEU) and a Druze", "CEU", "Druze"),
    ("child of a Tuscan (TSI) and a Finn (FIN)", "TSI", "FIN"),
    ("child of a north-western European (CEU) and a Spaniard (IBS)", "CEU", "IBS"),
    ("child of a Sardinian and a Finn (FIN)", "Sardinian", "FIN"),
)
#: A grandchild: a child of the cross named first and another person of the population named second.
GRANDCHILDREN: tuple[tuple[str, str, str], ...] = (
    ("grandchild with one Druze grandparent, three north-western European", CROSSES[3][0], "CEU"),
    ("grandchild with one Han Chinese grandparent, three north-western European", CROSSES[0][0], "CEU"),
    ("grandchild with one Punjabi grandparent, three Tuscan", CROSSES[2][0], "TSI"),
)


def child(first: np.ndarray, second: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """A child's copies: one allele drawn from each parent at every marker both are read at, else unknown."""
    known = (first >= 0) & (second >= 0)
    drawn = rng.binomial(1, np.where(known, first, 0) / 2) + rng.binomial(1, np.where(known, second, 0) / 2)
    return np.where(known, drawn, -1).astype(np.int8)


class Measure:
    """The gate's verdict and the model's answer for people given as copies at the two site tables."""

    def __init__(self) -> None:
        self.model = european.load_model(artefacts.verified_path(EUROPEAN_POPULATION, EUROPEAN_POPULATION.artefacts[0]))
        self.tables = european.model_tables(self.model)
        self.groups = tuple(group.id for group in GNOMAD_MIXTURE.groups)
        self.markers = mixture.read_markers(artefacts.verified_path(GNOMAD_MIXTURE, GNOMAD_MIXTURE.artefacts[0]), self.groups)
        self.frequencies = mixture.frequency_matrix(self.markers, self.groups)

    def person(self, at_markers: np.ndarray, at_model: np.ndarray) -> dict:
        known = at_markers >= 0
        fit = mixture.fit_admixture(at_markers[known], self.frequencies[known])
        shares = dict(zip(self.groups, (float(x) for x in fit.q)))
        outside, near = compute.outside_europe_shares(shares)
        probabilities = european.posterior(european.score_one(at_model, self.tables), self.model.temperature)
        top = int(np.argmax(probabilities))
        label = EUROPEAN_CLASS_LABELS.get(self.model.classes[top], self.model.classes[top])
        return {"outside": outside, "near": near, "kept": compute.reads_as_european(shares),
                "lead": group_short_name(EUROPEAN_POPULATION, label), "probability": float(probabilities[top]),
                "markers": int(known.sum()), "sites": int((at_model >= 0).sum())}

    def group(self, name: str, at_markers: np.ndarray, at_model: np.ndarray) -> dict:
        people = [self.person(at_markers[:, j], at_model[:, j]) for j in range(at_markers.shape[1])]

        def leads(rows: list[dict]) -> dict[str, list[float]]:
            found: dict[str, list[float]] = {}
            for row in rows:
                found.setdefault(row["lead"], []).append(round(row["probability"], 2))
            return {lead: sorted(values) for lead, values in sorted(found.items(), key=lambda item: -len(item[1]))}

        outside = [p for p in people if p["outside"] > compute.MAX_OUTSIDE_EUROPE_SHARE]
        near = [p for p in people if p["outside"] <= compute.MAX_OUTSIDE_EUROPE_SHARE and p["near"] > compute.MAX_NEAR_EUROPE_SHARE]
        kept = [p for p in people if p["kept"]]
        row = {
            "people": len(people), "refused_outside_europe": len(outside), "refused_middle_eastern": len(near),
            "kept": len(kept),
            "outside_share": [round(min(p["outside"] for p in people), 3), round(max(p["outside"] for p in people), 3)],
            "middle_eastern_share": [round(min(p["near"] for p in people), 3), round(max(p["near"] for p in people), 3)],
            "markers": [min(p["markers"] for p in people), max(p["markers"] for p in people)],
            "sites": [min(p["sites"] for p in people), max(p["sites"] for p in people)],
            "leads_of_the_refused": leads([p for p in people if not p["kept"]]), "leads_of_the_kept": leads(kept),
        }
        typer.echo(f"{name}: {json.dumps(row)}")
        return row


def main(
    panel: Annotated[Optional[Path], typer.Option(help="PLINK fileset of panel people on GRCh38.")] = None,
    sample_table: Annotated[Optional[Path], typer.Option(help="The panel's .psam (#IID, SuperPop, Population).")] = None,
    arrays: Annotated[Optional[list[Path]], typer.Option(help="Estonian Biocentre filesets on GRCh37.")] = None,
    out: Annotated[Optional[Path], typer.Option(help="Write the table as JSON here.")] = None,
) -> None:
    load_env()
    measure = Measure()
    rng = np.random.default_rng(SEED)
    result: dict[str, dict] = {}
    marker_sites = measure.markers.select("chrom", "pos", "ref", "alt")
    if panel is not None and sample_table is not None:
        copies, bim, people = read_fileset(panel)
        table = pl.DataFrame({"iid": people}).join(
            pl.read_csv(sample_table, separator="\t").rename({"#IID": "iid"}), on="iid", how="left", maintain_order="left")
        population = np.array(table["Population"].to_list())
        broad = np.array(table["SuperPop"].to_list())
        at_markers, counts = place_at_sites(marker_sites, copies, bim)
        at_model, model_counts = place_at_sites(measure.model.sites, copies, bim)
        typer.echo(f"panel at the gnomAD markers: {counts}; at the model's sites: {model_counts}")
        for wanted in ("MID", "EUR"):
            for name in sorted(set(population[broad == wanted])):
                members = (broad == wanted) & (population == name)
                result[f"{wanted} / {name}"] = measure.group(f"{wanted} / {name}", at_markers[:, members], at_model[:, members])
        children: dict[str, np.ndarray] = {}

        def parents(name: str) -> np.ndarray:
            return copies[:, rng.choice(np.flatnonzero(population == name), CHILDREN, replace=True)]

        for name, first, second in CROSSES:
            a, b = parents(first), parents(second)
            children[name] = np.stack([child(a[:, j], b[:, j], rng) for j in range(CHILDREN)], axis=1)
        for name, of, other in GRANDCHILDREN:
            b = parents(other)
            children[name] = np.stack([child(children[of][:, j], b[:, j], rng) for j in range(CHILDREN)], axis=1)
        for name, kids in children.items():
            kids_markers, _ = place_at_sites(marker_sites, kids, bim)
            kids_model, _ = place_at_sites(measure.model.sites, kids, bim)
            result[name] = measure.group(name, kids_markers, kids_model)
    lift = grch37_to_grch38(LiftOver(str(default_liftover_inputs().chain)))
    for prefix in arrays or []:
        copies, bim, people = read_fileset(prefix)
        at_markers, counts = place_at_sites(marker_sites, copies, bim, lift)
        at_model, model_counts = place_at_sites(measure.model.sites, copies, bim, lift)
        typer.echo(f"{prefix.name} at the gnomAD markers: {counts}; at the model's sites: {model_counts}")
        named = np.array([estonian_biocentre_group(person) or "" for person in people])
        for name in sorted(set(named) - {""}):
            result[f"array / {name}"] = measure.group(f"array / {name}", at_markers[:, named == name], at_model[:, named == name])
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    typer.run(main)
