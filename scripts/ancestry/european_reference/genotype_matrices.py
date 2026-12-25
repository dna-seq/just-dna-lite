# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2", "polars>=1.30"]
# ///
"""plink .bed files (written by ``plink2 --make-bed``) to int8 matrices, sites by people, of alternate copies
(-1 unknown): ``G_panel.npy``, ``G_cohort.npy``, ``sites.parquet``, ``panel.ids`` and ``cohort.ids``.

usage: genotype_matrices.py WORK_DIR
"""
import sys
from pathlib import Path

import numpy as np
import polars as pl


def read_bed(prefix: Path) -> tuple[np.ndarray, pl.DataFrame, list[str]]:
    bim = pl.read_csv(f"{prefix}.bim", separator="\t", has_header=False, schema_overrides={"column_1": pl.String},
                      new_columns=["chrom", "id", "cm", "pos", "a1", "a2"])
    fam = [line.split()[1] for line in Path(f"{prefix}.fam").read_text().splitlines()]
    n, m = len(fam), bim.height
    raw = np.fromfile(f"{prefix}.bed", dtype=np.uint8)
    assert raw[:3].tolist() == [0x6C, 0x1B, 0x01] and raw.size == 3 + m * ((n + 3) // 4)
    raw = raw[3:].reshape(m, (n + 3) // 4)
    lut = np.array([2, -1, 1, 0], dtype=np.int8)  # 00 two copies of A1 (the alternate), 01 unknown, 10 one, 11 none
    out = np.empty((m, n), dtype=np.int8)
    for start in range(0, m, 100_000):
        block = raw[start:start + 100_000]
        codes = np.stack([(block >> s) & 3 for s in (0, 2, 4, 6)], axis=2).reshape(block.shape[0], -1)[:, :n]
        out[start:start + 100_000] = lut[codes]
    return out, bim, fam


def main() -> None:
    work = Path(sys.argv[1])
    panel, bim, panel_people = read_bed(work / "panel_sites")
    cohort, cohort_bim, cohort_people = read_bed(work / "cohort_sites")
    assert bim["id"].to_list() == cohort_bim["id"].to_list(), "panel and cohort site order differ"
    assert all(i.split(":")[3] == a1 and i.split(":")[2] == a2
               for i, a1, a2 in list(zip(bim["id"], bim["a1"], bim["a2"]))[:5000]), "A1 is not the alternate allele"
    np.save(work / "G_panel.npy", panel)
    np.save(work / "G_cohort.npy", cohort)
    kept = {line.strip() for line in (work / "prune02.prune.in").read_text().splitlines()}
    preferred = {line.strip() for line in (work / "preferred.snplist").read_text().splitlines()}
    bim.with_columns(r2_02=pl.col("id").is_in(kept), on_array=pl.col("id").is_in(preferred)).write_parquet(work / "sites.parquet")
    (work / "panel.ids").write_text("\n".join(panel_people))
    (work / "cohort.ids").write_text("\n".join(cohort_people))
    print("sites", panel.shape, cohort.shape, "r2 < 0.2:", len(kept))


if __name__ == "__main__":
    main()
