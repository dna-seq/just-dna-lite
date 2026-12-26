"""Reference people kept as PLINK binary filesets, read at a model's sites (for measuring a model, never by a run).

`read_fileset` gives copies of each marker's first allele; `place_at_sites` turns them into copies of a site
table's alternate allele, matching markers to sites by position and by their two alleles on either strand.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable, Optional

import numpy as np
import polars as pl
from pyliftover import LiftOver

COMPLEMENT = {"A": "T", "T": "A", "C": "G", "G": "C"}
#: plink's two-bit genotype codes as copies of the .bim file's first allele (-1 unknown).
BED_COPIES = np.array([2, -1, 1, 0], dtype=np.int8)


def read_fileset(prefix: Path) -> tuple[np.ndarray, pl.DataFrame, list[str]]:
    """Copies of each marker's first allele, markers by people (int8, -1 unknown), with the marker table
    (``chrom``, ``id``, ``pos``, ``a1``, ``a2``) and the people's ids."""
    bim = pl.read_csv(f"{prefix}.bim", separator="\t", has_header=False,
                      new_columns=["chrom", "id", "cm", "pos", "a1", "a2"]).with_columns(pl.col("chrom").cast(pl.String))
    people = [line.split()[1] for line in Path(f"{prefix}.fam").read_text(encoding="utf-8").splitlines() if line.strip()]
    per_marker = (len(people) + 3) // 4
    raw = np.fromfile(f"{prefix}.bed", dtype=np.uint8)
    if raw[:3].tolist() != [0x6C, 0x1B, 0x01] or raw.size != 3 + bim.height * per_marker:
        raise ValueError(f"{prefix}.bed is not a variant-major PLINK file of {bim.height} markers and {len(people)} people")
    packed = raw[3:].reshape(bim.height, per_marker)
    out = np.empty((bim.height, len(people)), dtype=np.int8)
    for start in range(0, bim.height, 100_000):
        block = packed[start:start + 100_000]
        codes = np.stack([(block >> shift) & 3 for shift in (0, 2, 4, 6)], axis=2).reshape(block.shape[0], -1)
        out[start:start + 100_000] = BED_COPIES[codes[:, :len(people)]]
    return out, bim, people


def place_at_sites(
    sites: pl.DataFrame, copies: np.ndarray, bim: pl.DataFrame, lift: Optional[Callable[[str, int], Optional[int]]] = None
) -> tuple[np.ndarray, dict[str, int]]:
    """The people's copies of `sites`' alternate allele (sites by people, -1 where the fileset has no usable
    marker), and what was dropped on the way.

    `sites` has ``chrom``, ``pos``, ``ref``, ``alt``. `lift` carries a marker's position to the sites' assembly
    (None where it cannot); left out, the positions are the sites' own. A marker is used when its two alleles
    are the site's on either strand; a site whose alleles are each other's complement is left out, since the
    strand cannot be told there.
    """
    table = bim.with_row_index("marker")
    if lift is not None:
        table = table.with_columns(pos=pl.Series(
            [lift(chrom, pos) for chrom, pos in zip(bim["chrom"].to_list(), bim["pos"].to_list())], dtype=pl.Int64))
    table = table.with_columns(pl.col("pos").cast(pl.Int64)).drop_nulls("pos")
    counts = {"markers": bim.height, "placed": table.height}
    joined = sites.select(pl.col("chrom").cast(pl.String), pl.col("pos").cast(pl.Int64), "ref", "alt").with_row_index(
        "site").join(table, on=["chrom", "pos"], how="inner")
    joined = joined.filter((pl.len().over("site") == 1) & (pl.len().over("marker") == 1))
    counts["at_sites"] = joined.height
    rows = []
    for site, marker, ref, alt, a1, a2 in joined.select("site", "marker", "ref", "alt", "a1", "a2").iter_rows():
        if COMPLEMENT.get(ref) == alt or a1 not in COMPLEMENT or a2 not in COMPLEMENT:
            continue
        if {a1, a2} != {ref, alt}:
            a1, a2 = COMPLEMENT[a1], COMPLEMENT[a2]
            if {a1, a2} != {ref, alt}:
                continue
        rows.append((site, marker, a1 == alt))
    counts["same_alleles"] = len(rows)
    out = np.full((sites.height, copies.shape[1]), -1, dtype=np.int8)
    if rows:
        block = copies[np.array([r[1] for r in rows])]
        first_is_alt = np.array([r[2] for r in rows])[:, None]
        out[np.array([r[0] for r in rows])] = np.where(block < 0, -1, np.where(first_is_alt, block, 2 - block))
    return out, counts


#: The Estonian Biocentre's public filesets name a person by their group and a number: the groups a measurement
#: reads, by the identifier's start (case ignored).
ESTONIAN_BIOCENTRE_GROUPS: dict[str, str] = {
    r"russia_smol": "Russian, Smolensk", r"russianorjol": "Russian, Orjol", r"russia_kostr": "Russian, Kostroma",
    r"russia_tver": "Russian, Tver", r"russianvoron": "Russian, Voronezh", r"russiankursk": "Russian, Kursk",
    r"ruspinega": "Russian, Pinega", r"rusarch": "Russian, Arkhangelsk", r"slovakia": "Slovak",
    r"belarusian": "Belarusian", r"latvian": "Latvian", r"ee\d": "Estonian", r"gagauz": "Gagauz",
    r"slovenian": "Slovenian", r"greecemaced": "Greek, Macedonia", r"greecepelop": "Greek, Peloponnese",
    r"german": "German", r"karelia": "Karelian", r"vepsa": "Veps", r"komi": "Komi",
}


def estonian_biocentre_group(person: str) -> Optional[str]:
    """The group of a person of the Estonian Biocentre's filesets, or None for one no measurement reads."""
    return next((name for pattern, name in ESTONIAN_BIOCENTRE_GROUPS.items()
                 if re.match(pattern, person, flags=re.IGNORECASE)), None)


def grch37_to_grch38(chain: LiftOver) -> Callable[[str, int], Optional[int]]:
    """A marker's GRCh38 position from its GRCh37 one, autosomes only; None where the chain does not carry it
    to the same chromosome and strand."""
    autosomes = {str(c) for c in range(1, 23)}

    def lift(chrom: str, pos: int) -> Optional[int]:
        hit = chain.convert_coordinate(chrom, pos - 1) if chrom in autosomes else None
        return hit[0][1] + 1 if hit and len(hit) == 1 and hit[0][0] == chrom and hit[0][2] == "+" else None

    return lift
