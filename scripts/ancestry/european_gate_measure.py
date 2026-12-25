"""Measure two gates for the ancient mixture on present-day reference people and synthetic children:
the gnomAD mixture's shares, and heterozygosity against the fitted mixture. Writes one row per person."""
import sys
from pathlib import Path

import numpy as np
import polars as pl

from just_dna_pipelines.ancestry import ancient, mixture
from just_dna_pipelines.ancestry.models import GNOMAD_MIXTURE

R, CACHE, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])  # extracted genotypes, the ancestry cache folder, the table to write
GROUPS = tuple(g.id for g in GNOMAD_MIXTURE.groups)
EUROPE = ["CEU.DG", "GBR.DG", "FIN.DG", "IBS.DG", "TSI.DG", "Sardinian.DG", "French.DG", "Russian.DG", "Basque.DG",
          "Italian_North.DG", "Orcadian.DG"]
rng = np.random.default_rng(20261225)

panel = ancient.read_panel(CACHE / "ancient_mixture" / "ancient_panel.parquet")
z = np.load(R / "moderns_dg.npz")
sites = pl.read_parquet(R / "sites_1240k_grch38.parquet").select(
    pl.col("chrom").cast(pl.String), pl.col("pos").cast(pl.Int64), "ref", "alt")
idx = pl.DataFrame({"chrom": z["chrom"], "pos": z["pos"]}).with_columns(
    pl.col("chrom").cast(pl.String), pl.col("pos").cast(pl.Int64)).with_row_index("i")
s2 = sites.join(idx, on=["chrom", "pos"])

j = panel.sites.with_row_index("p").join(s2, on=["chrom", "pos"], how="inner", suffix="_s")
j = j.filter((pl.col("ref") == pl.col("ref_s")) & (pl.col("alt") == pl.col("alt_s"))).sort("p")
pi, gi = j["p"].to_numpy(), j["i"].to_numpy()

markers = mixture.read_markers(CACHE / "gnomad_mixture" / "gnomad_aims.parquet", GROUPS)
m = markers.with_row_index("m").with_columns(pl.col("chrom").cast(pl.String), pl.col("pos").cast(pl.Int64)).join(
    s2, on=["chrom", "pos"], how="inner", suffix="_s")
same = m.filter((pl.col("ref") == pl.col("ref_s")) & (pl.col("alt") == pl.col("alt_s")))
flip = m.filter((pl.col("ref") == pl.col("alt_s")) & (pl.col("alt") == pl.col("ref_s")))
print("gnomAD markers", markers.height, "on the 1240K sites", m.height, "same alleles", same.height, "swapped", flip.height, flush=True)
freqs_all = mixture.frequency_matrix(markers, GROUPS)
mi = np.concatenate([same["m"].to_numpy(), flip["m"].to_numpy()])
mg = np.concatenate([same["i"].to_numpy(), flip["i"].to_numpy()])
swapped = np.concatenate([np.zeros(same.height, bool), np.ones(flip.height, bool)])
freqs = freqs_all[mi]

people = pl.read_csv(R / "moderns_dg.tsv", separator="\t")
groups = people["Group_Name"].to_numpy()
C = z["copies"]
union = np.unique(np.concatenate([gi, mg]))
pos_in_union = {int(v): k for k, v in enumerate(union)}
G = C[union]  # sites (union) by people
del C
gi_u = np.array([pos_in_union[int(v)] for v in gi])
mg_u = np.array([pos_in_union[int(v)] for v in mg])
blocks = ancient.genome_blocks(panel.sites)


def measure(col: np.ndarray) -> dict:
    c = np.full(panel.sites.height, -1, dtype=np.int8)
    c[pi] = col[gi_u]
    seen = c >= 0
    f, v = panel.frequencies[seen], panel.noise[seen]
    fit = ancient.moment_fit(c[seen], f, v, blocks[seen])
    p = f @ fit.q
    het = (c[seen] == 1).astype(np.float64)
    expected = 2 * p * (1 - p) + 2 * (v @ (fit.q ** 2))
    het_excess = float((het - expected).sum() / expected.sum())
    g = col[mg_u].astype(np.int16)
    g = np.where(swapped & (g >= 0), 2 - g, g)
    ok = g >= 0
    q = mixture.fit_admixture(g[ok].astype(np.float64), freqs[ok]).q
    row = {"sites": int(seen.sum()), "whg": fit.q[0], "farmer": fit.q[1], "steppe": fit.q[2], "distance": fit.distance,
           "het_excess": het_excess, "gnomad_markers": int(ok.sum())}
    row.update({f"g_{name}": float(x) for name, x in zip(GROUPS, q)})
    return row


def gamete(c: np.ndarray) -> np.ndarray:
    c = c.astype(np.int16)
    h = np.where(c == 1, rng.integers(0, 2, c.shape), c // 2)
    return np.where(c < 0, -9, h)


def child(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    s = gamete(a) + gamete(b)
    return np.where(s < 0, -1, s).astype(np.int8)


def pick(group: str) -> np.ndarray:
    return G[:, rng.choice(np.flatnonzero(groups == group))]


rows = []
for k in range(G.shape[1]):
    rows.append({"kind": "reference", "group": groups[k], "other": "", "european": groups[k] in EUROPE, **measure(G[:, k])})
print("reference people done", len(rows), flush=True)
others = sorted(set(groups) - set(EUROPE))
for other in others:
    for _ in range(6):
        e1, e2, e3 = (pick(rng.choice(EUROPE)) for _ in range(3))
        f1 = child(e1, pick(other))
        quarter = child(f1, e2)
        eighth = child(quarter, e3)
        for kind, person in (("half", f1), ("quarter", quarter), ("eighth", eighth)):
            rows.append({"kind": kind, "group": "synthetic", "other": other, "european": False, **measure(person)})
print("children done", len(rows), flush=True)
for _ in range(120):  # children of two Europeans of different groups: they must be kept
    a, b = rng.choice(EUROPE, 2, replace=False)
    rows.append({"kind": "european_child", "group": "synthetic", "other": f"{a}x{b}", "european": True,
                 **measure(child(pick(a), pick(b)))})
# A European with related parents (1/16 of 5 Mb blocks autozygous) and one with 5 % of heterozygous sites read as reference.
u_blocks = np.zeros(len(union), dtype=np.int64)
for _ in range(20):
    c = pick(rng.choice(EUROPE)).copy()
    auto = rng.random(len(c) // 2000 + 1) < 0.0625
    g = gamete(c)
    inbred = np.where(auto[np.arange(len(c)) // 2000] & (c >= 0), 2 * g, c).astype(np.int8)
    rows.append({"kind": "related_parents", "group": "synthetic", "other": "", "european": True, **measure(inbred)})
    drop = (c == 1) & (rng.random(c.shape) < 0.05)
    rows.append({"kind": "hets_missed", "group": "synthetic", "other": "", "european": True, **measure(np.where(drop, 0, c).astype(np.int8))})
pl.DataFrame(rows).write_csv(OUT, separator="\t")
print("written", OUT, len(rows))
