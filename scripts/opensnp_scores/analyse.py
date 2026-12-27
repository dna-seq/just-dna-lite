# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy", "polars"]
# ///
"""openSNP: scores against reported IQ, education and height, as PLAN.md fixed it."""
import json
import os
import re
from pathlib import Path

import numpy as np
import polars as pl
from scipy import stats

R = Path(os.environ["OPENSNP_RUN"])
P, H = json.load(open(R / "people.json")), json.load(open(R / "height_raw.json"))
FAMILY = {"intelligence": ["PGS004427", "PGS003510", "PGS002135"], "education": ["PGS003573", "PGS002231", "PGS002685"],
          "height": ["PGS004407", "PGS002146"]}
MAIN = [("PGS004427", "iq"), ("PGS003573", "edu"), ("PGS004407", "height")]


def height_cm(text: str) -> float | None:
    if "<" in text or ">" in text:
        return None
    if m := re.search(r"(\d{3}(?:\.\d+)?)\s*cm", text, re.I):
        return float(m[1])
    if m := re.match(r"\s*([4-7])\s*(?:'|’|ft|feet)\s*(\d{1,2}(?:\.\d+)?)?", text, re.I):
        return 30.48 * int(m[1]) + 2.54 * float(m[2] or 0)
    return None


def load() -> pl.DataFrame:
    rows = []
    for path in sorted((R / "rows").glob("*.json"), key=lambda p: int(p.stem)):
        d = json.load(open(path))
        if "scores" not in d:
            continue
        u, person, chip = d["user"], P[d["user"]], d["norm"]["chip"]
        h = height_cm(H.get(u, ""))
        row = {"user": u, "chip": chip.get("chip") or chip.get("vendor") or d["norm"]["input_format"], "sex": person["sex"],
               "iq": float(np.mean(person["iq"])) if person["iq"] else None,
               "edu": float(max(person["edu"])) if person["edu"] else None, "height": h if h and 130 < h < 215 else None}
        for s in d["scores"]:
            v = s.get("partial_score")
            row[s["pgs_id"]] = v if v is not None else s.get("score")
            row["match_" + s["pgs_id"]] = s.get("match_rate")
        rows.append(row)
    return pl.DataFrame(rows, infer_schema_length=None)


def structure(users: list[str]) -> tuple[np.ndarray, np.ndarray, int]:
    """Genotypes at autosomal sites every person's chip lists: principal components and pairwise agreement."""
    common = None
    frames = {}
    for u in users:
        f = pl.read_parquet(R / "thin" / f"{u}.parquet").filter(
            ~((pl.col("chrom") == 6) & pl.col("start").is_between(25_000_000, 35_000_000))
            & ~((pl.col("chrom") == 8) & pl.col("start").is_between(7_000_000, 13_000_000)))
        frames[u] = f
    count = pl.concat([f.select("chrom", "start") for f in frames.values()]).group_by("chrom", "start").len()
    # Listed by at least 95 % of people; a gap is filled with the site's mean.
    common = count.filter(pl.col("len") >= 0.95 * len(users)).sort("chrom", "start").select("chrom", "start")
    m = np.column_stack([common.join(frames[u], on=["chrom", "start"], how="left", maintain_order="left")["d"]
                         .cast(pl.Float64).fill_null(float("nan")).to_numpy() for u in users]).T
    same = np.full((len(users), len(users)), np.nan)
    for i in range(len(users)):
        for j in range(i):
            ok = ~np.isnan(m[i]) & ~np.isnan(m[j])
            same[i, j] = same[j, i] = np.mean(m[i, ok] == m[j, ok])
    mean = np.nanmean(m, axis=0)
    freq = mean / 2
    keep = (freq > 0.05) & (freq < 0.95)
    x = np.where(np.isnan(m), mean, m)[:, keep]
    z = (x - mean[keep]) / np.sqrt(2 * freq[keep] * (1 - freq[keep]))
    u_, s_, _ = np.linalg.svd(z, full_matrices=False)
    return u_[:, :10] * s_[:10], same, int(keep.sum())


def rank_within(values: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Values standardised within a group (chip): a partial score sums other variants on another chip."""
    out = np.full(len(values), np.nan)
    for g in set(groups):
        i = groups == g
        if i.sum() >= 5:
            out[i] = (values[i] - values[i].mean()) / values[i].std()
    return out


def residual(y: np.ndarray, covariates: np.ndarray) -> np.ndarray:
    a = np.column_stack([np.ones(len(y)), covariates])
    return y - a @ np.linalg.lstsq(a, y, rcond=None)[0]


def compare(d: pl.DataFrame, pgs: str, trait: str) -> dict:
    d = d.filter(pl.col(trait).is_not_null() & pl.col(pgs).is_not_null())
    raw = stats.spearmanr(d[pgs].to_numpy(), d[trait].to_numpy())
    z = rank_within(d[pgs].to_numpy(), d["chip"].to_numpy())
    ok = ~np.isnan(z)
    d, z = d.filter(pl.Series(ok)), z[ok]
    y = stats.rankdata(d[trait].to_numpy())
    cov = [d[f"pc{i}"].to_numpy() for i in range(1, 5)]
    if trait == "height":
        cov.append((d["sex"] == "XY").to_numpy().astype(float))
        cov.append((d["sex"] == "XX").to_numpy().astype(float))
    c = np.column_stack(cov)
    c = c[:, c.std(axis=0) > 0]
    r, _ = stats.pearsonr(residual(stats.rankdata(z), c), residual(y, c))
    n, k = len(y), c.shape[1]
    se = 1 / np.sqrt(n - k - 3)
    p = 2 * stats.norm.sf(abs(np.arctanh(r)) / se)
    lo, hi = np.tanh(np.arctanh(r) - 1.96 * se), np.tanh(np.arctanh(r) + 1.96 * se)
    return {"pgs": pgs, "trait": trait, "n": n, "rho": round(float(r), 3), "low": round(float(lo), 3), "high": round(float(hi), 3),
            "p": float(f"{p:.3g}"), "raw_rho": round(float(raw.statistic), 3)}


def main() -> None:
    d = load()
    print("people scored", d.height, "chips", d["chip"].value_counts(sort=True).rows())
    pcs, same, sites = structure(d["user"].to_list())
    upper = np.tril(np.nan_to_num(same), -1)
    print("sites in the grouping", sites, "| agreement quantiles", np.round(np.nanquantile(same, [0.01, 0.5, 0.99, 0.999]), 3))
    drop = {int(max(i, j)) for i, j in zip(*np.where(upper > 0.9))}
    close = [(d["user"][int(i)], d["user"][int(j)], round(float(upper[i, j]), 3)) for i, j in zip(*np.where(upper > np.nanmedian(same) + 0.08))]
    print("same person under two accounts", len(drop), "| unusually alike pairs", len(close))
    main_cluster = np.ones(d.height, bool)
    for k in range(4):
        v = pcs[:, k]
        mad = np.median(np.abs(v - np.median(v)))
        main_cluster &= np.abs(v - np.median(v)) <= 5 * mad
    d = d.with_columns([pl.Series(f"pc{k + 1}", pcs[:, k] / pcs[:, k].std()) for k in range(4)]).with_columns(
        pl.Series("main", main_cluster), pl.Series("dup", [i in drop for i in range(d.height)]))
    print("in the main cluster", int(main_cluster.sum()))
    kept = d.filter(~pl.col("dup"))
    print("match rate", {p: round(float(kept["match_" + p].median()), 2) for p in sum(FAMILY.values(), [])})
    for t in ("iq", "edu", "height"):
        v = kept.filter(pl.col("main"))[t].drop_nulls()
        print(t, "n", len(v), "median", v.median(), "sd", round(float(v.std()), 1))
    out = {}
    for name, frame in (("main cluster", kept.filter(pl.col("main"))), ("everyone", kept)):
        out[name] = [compare(frame, p, t) for t in ("iq", "edu", "height") for p in sum(FAMILY.values(), [])]
        print(f"\n## {name}")
        for r in out[name]:
            print("MAIN " if (r["pgs"], r["trait"]) in MAIN else "     ", r)
    fr = kept.filter(pl.col("main"))
    print("\nIQ against education, same people:", stats.spearmanr(*[fr.filter(pl.col("iq").is_not_null() & pl.col("edu").is_not_null())[c] for c in ("iq", "edu")]),
          fr.filter(pl.col("iq").is_not_null() & pl.col("edu").is_not_null()).height)
    (R / "result.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
