import sys, polars as pl
from pathlib import Path
out = Path(sys.argv[1]); print("@", (out / "flip_meta.json").read_text())
p = pl.read_csv(out / "benchmark_per_pgs.csv", infer_schema_length=None).select("pgs_id", "score_plink2", "score_duckdb", om="variants_matched_duckdb")
a = pl.read_csv(out / "app_scores.csv", infer_schema_length=None)
for (inp, fl), g in a.group_by("input", "strand_corrected", maintain_order=True):
    g = g.join(p, on="pgs_id", validate="1:1").with_columns(d=(pl.col("score") - pl.col("score_plink2")).abs(), o=(pl.col("score") - pl.col("score_duckdb")).abs())
    u = g.filter(pl.col("flipped") == 0)
    print("@", inp, "corrected" if fl else "uncorrected", "n", g.height, "r", g.select(pl.corr("score", "score_plink2")).item(), "max", g["d"].max(), "n<1e-3", (g["d"] < 1e-3).sum(),
          "| vs 0.10.2 n<1e-9", (g["o"] < 1e-9).sum(), "max", g["o"].max(), "| scores with flipped rows", (g["flipped"] > 0).sum(), "rows", g["flipped"].sum(),
          "| without flipped rows n", u.height, "max d", u["d"].max(), "| matched differs", (g["variants_matched"] != g["om"]).sum())
