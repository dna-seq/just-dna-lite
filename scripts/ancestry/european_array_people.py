"""Score array-genotyped people of known origin with the European model (docs/ANCESTRY.md, "Who else is placed in
the Eastern European group").

Reads PLINK binary filesets on GRCh37 (the Estonian Biocentre's public genotype files), carries their positions
to GRCh38 through the chain `pipelines prepare-liftover` fetched, keeps the markers that are sites of the installed
`european_population` model with the same two alleles (on either strand; markers whose alleles are each other's
complement are left out, since their strand cannot be told), and scores every person of the named groups. None
of these people is in the model's reference, so each is held out by construction. Nothing is trained here.

An array holds a part of the model's sites, well under the share the app requires of a user's file, and fewer
sites flatten the probabilities; the group a person is placed in is the robust part of the answer.

usage: uv run python scripts/ancestry/european_array_people.py FILESET_PREFIX... [--out result.json]
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Optional

import numpy as np
import typer
from pyliftover import LiftOver

from just_dna_pipelines.ancestry import artefacts, european
from just_dna_pipelines.ancestry.plink_files import estonian_biocentre_group, grch37_to_grch38, place_at_sites, read_fileset
from just_dna_pipelines.ancestry.models import EASTERN_EUROPEAN, EUROPEAN_CLASS_LABELS, EUROPEAN_POPULATION, group_short_name
from just_dna_pipelines.annotation.liftover import default_liftover_inputs
from just_dna_pipelines.runtime import load_env

def main(
    filesets: Annotated[list[Path], typer.Argument(help="PLINK fileset prefixes (GRCh37).")],
    out: Annotated[Optional[Path], typer.Option(help="Write the per-group result as JSON here.")] = None,
) -> None:
    load_env()
    model = european.load_model(artefacts.verified_path(EUROPEAN_POPULATION, EUROPEAN_POPULATION.artefacts[0]))
    tables = european.model_tables(model)
    lift = grch37_to_grch38(LiftOver(str(default_liftover_inputs().chain)))
    eastern = next(i for i, name in enumerate(model.classes) if EUROPEAN_CLASS_LABELS.get(name, name) == EASTERN_EUROPEAN)
    result: dict[str, dict] = {}
    for prefix in filesets:
        copies, bim, people = read_fileset(prefix)
        placed, counts = place_at_sites(model.sites, copies, bim, lift)
        # The orientation check: the fileset's own frequency of the model's alternate allele against the model's.
        known = placed >= 0
        covered = known.any(axis=1)
        frequency = np.where(known, placed, 0).sum(axis=1)[covered] / (2 * known.sum(axis=1)[covered])
        counts["frequency_correlation_with_the_model"] = round(float(np.corrcoef(frequency, model.prior_mean[covered])[0, 1]), 4)
        typer.echo(f"{prefix.name}: {counts}")
        for column, person in enumerate(people):
            group = estonian_biocentre_group(person)
            if group is None:
                continue
            x = placed[:, column]
            p = european.posterior(european.score_one(x, tables), model.temperature)
            top = int(np.argmax(p))
            entry = result.setdefault(group, {"source": prefix.name, "people": 0, "sites_read": [], "placed": {}, "eastern": []})
            entry["people"] += 1
            entry["sites_read"].append(int((x >= 0).sum()))
            label = group_short_name(EUROPEAN_POPULATION, EUROPEAN_CLASS_LABELS.get(model.classes[top], model.classes[top]))
            entry["placed"][label] = entry["placed"].get(label, 0) + 1
            entry["eastern"].append(round(float(p[eastern]), 3))
    for group, entry in result.items():
        entry["eastern"].sort()
        entry["eastern_over_half"] = sum(p > 0.5 for p in entry["eastern"])
        entry["sites_read"] = [min(entry["sites_read"]), max(entry["sites_read"])]
        typer.echo(f"{group} ({entry['source']}, {entry['people']} people, {entry['sites_read'][0]:,} to "
                   f"{entry['sites_read'][1]:,} sites): placed {entry['placed']}; Eastern European probability "
                   f"{entry['eastern']}; over one half {entry['eastern_over_half']}")
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    typer.run(main)
