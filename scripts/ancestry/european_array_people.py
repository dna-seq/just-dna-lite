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
import re
from pathlib import Path
from typing import Annotated, Optional

import numpy as np
import polars as pl
import typer
from pyliftover import LiftOver

from just_dna_pipelines.ancestry import artefacts, european
from just_dna_pipelines.ancestry.models import EASTERN_EUROPEAN, EUROPEAN_CLASS_LABELS, EUROPEAN_POPULATION, group_short_name
from just_dna_pipelines.annotation.liftover import default_liftover_inputs
from just_dna_pipelines.runtime import load_env

#: The groups scored, by how the filesets name their people (the identifier's start, case ignored).
GROUPS: dict[str, str] = {
    r"russia_smol": "Russian, Smolensk", r"russianorjol": "Russian, Orjol", r"russia_kostr": "Russian, Kostroma",
    r"russia_tver": "Russian, Tver", r"russianvoron": "Russian, Voronezh", r"russiankursk": "Russian, Kursk",
    r"ruspinega": "Russian, Pinega", r"rusarch": "Russian, Arkhangelsk", r"slovakia": "Slovak",
    r"belarusian": "Belarusian", r"latvian": "Latvian", r"ee\d": "Estonian", r"gagauz": "Gagauz",
    r"slovenian": "Slovenian", r"greecemaced": "Greek, Macedonia", r"greecepelop": "Greek, Peloponnese",
    r"german": "German", r"karelia": "Karelian", r"vepsa": "Veps", r"komi": "Komi",
}
COMPLEMENT = {"A": "T", "T": "A", "C": "G", "G": "C"}
#: plink's two-bit genotype codes as copies of the .bim file's first allele (-1 unknown).
BED_COPIES = np.array([2, -1, 1, 0], dtype=np.int8)


def read_fileset(prefix: Path) -> tuple[np.ndarray, pl.DataFrame, list[str]]:
    """Copies of each marker's first allele, markers by people, with the marker table and the people's ids."""
    bim = pl.read_csv(f"{prefix}.bim", separator="\t", has_header=False, schema_overrides={"column_1": pl.String},
                      new_columns=["chrom", "id", "cm", "pos37", "a1", "a2"]).with_columns(pl.col("chrom").cast(pl.String))
    people = [line.split()[1] for line in Path(f"{prefix}.fam").read_text(encoding="utf-8").splitlines() if line.strip()]
    per_marker = (len(people) + 3) // 4
    raw = np.fromfile(f"{prefix}.bed", dtype=np.uint8)
    if raw[:3].tolist() != [0x6C, 0x1B, 0x01] or raw.size != 3 + bim.height * per_marker:
        raise ValueError(f"{prefix}.bed is not a variant-major PLINK file of {bim.height} markers and {len(people)} people")
    packed = raw[3:].reshape(bim.height, per_marker)
    codes = np.stack([(packed >> shift) & 3 for shift in (0, 2, 4, 6)], axis=2).reshape(bim.height, -1)[:, :len(people)]
    return BED_COPIES[codes], bim, people


def at_model_sites(model: european.EuropeanModel, copies: np.ndarray, bim: pl.DataFrame, chain: LiftOver) -> tuple[np.ndarray, dict[str, int]]:
    """The people's copies of the model's alternate allele at the model's sites (model sites by people, -1 where
    the array has no usable marker), and what was dropped on the way."""
    autosomes = {str(c) for c in range(1, 23)}
    lifted: list[Optional[int]] = []
    for chrom, pos in zip(bim["chrom"].to_list(), bim["pos37"].to_list()):
        hit = chain.convert_coordinate(chrom, pos - 1) if chrom in autosomes else None
        lifted.append(hit[0][1] + 1 if hit and len(hit) == 1 and hit[0][0] == chrom and hit[0][2] == "+" else None)
    table = bim.with_row_index("marker").with_columns(pos=pl.Series(lifted, dtype=pl.Int64))
    counts = {"markers": bim.height, "lifted": table["pos"].drop_nulls().len()}
    joined = model.sites.with_row_index("site").join(table.drop_nulls("pos"), on=["chrom", "pos"], how="inner")
    joined = joined.filter(pl.len().over("site") == 1)
    counts["at_model_sites"] = joined.height
    rows = []
    for site, marker, ref, alt, a1, a2 in joined.select("site", "marker", "ref", "alt", "a1", "a2").iter_rows():
        if COMPLEMENT.get(ref) == alt or a1 not in COMPLEMENT or a2 not in COMPLEMENT:
            continue  # strand cannot be told, or not a called pair of bases
        if {a1, a2} != {ref, alt}:
            a1, a2 = COMPLEMENT[a1], COMPLEMENT[a2]
            if {a1, a2} != {ref, alt}:
                continue
        rows.append((site, marker, a1 == alt))
    counts["same_alleles"] = len(rows)
    out = np.full((model.n_sites, copies.shape[1]), -1, dtype=np.int8)
    sites = np.array([r[0] for r in rows])
    block = copies[np.array([r[1] for r in rows])]
    first_is_alt = np.array([r[2] for r in rows])[:, None]
    out[sites] = np.where(block < 0, -1, np.where(first_is_alt, block, 2 - block))
    return out, counts


def group_of(person: str) -> Optional[str]:
    return next((name for pattern, name in GROUPS.items() if re.match(pattern, person, flags=re.IGNORECASE)), None)


def main(
    filesets: Annotated[list[Path], typer.Argument(help="PLINK fileset prefixes (GRCh37).")],
    out: Annotated[Optional[Path], typer.Option(help="Write the per-group result as JSON here.")] = None,
) -> None:
    load_env()
    model = european.load_model(artefacts.verified_path(EUROPEAN_POPULATION, EUROPEAN_POPULATION.artefacts[0]))
    tables = european.model_tables(model)
    chain = LiftOver(str(default_liftover_inputs().chain))
    eastern = next(i for i, name in enumerate(model.classes) if EUROPEAN_CLASS_LABELS.get(name, name) == EASTERN_EUROPEAN)
    result: dict[str, dict] = {}
    for prefix in filesets:
        copies, bim, people = read_fileset(prefix)
        placed, counts = at_model_sites(model, copies, bim, chain)
        # The orientation check: the fileset's own frequency of the model's alternate allele against the model's.
        known = placed >= 0
        covered = known.any(axis=1)
        frequency = np.where(known, placed, 0).sum(axis=1)[covered] / (2 * known.sum(axis=1)[covered])
        counts["frequency_correlation_with_the_model"] = round(float(np.corrcoef(frequency, model.prior_mean[covered])[0, 1]), 4)
        typer.echo(f"{prefix.name}: {counts}")
        for column, person in enumerate(people):
            group = group_of(person)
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
