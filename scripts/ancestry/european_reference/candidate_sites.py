# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy>=2", "polars>=1.30"]
# ///
"""Candidate sites: common in the panel's unrelated Europeans, well called there and in the Ukrainian cohort.

Writes ``cand.snplist``, ``preferred.snplist`` (the candidates the genotyping arrays hold) and
``site_filter.json`` into the work folder.

usage: candidate_sites.py WORK_DIR ARRAY_SITES.parquet N_PANEL_EUROPEANS
"""
import json
import sys
from pathlib import Path

import polars as pl

W = Path(sys.argv[1])
ARRAY_SITES = Path(sys.argv[2])
N_EUROPEANS = int(sys.argv[3])

#: Long-range linkage and structurally difficult stretches (GRCh38), dropped before pruning.
MASK = [("6", 25_000_000, 35_000_000), ("8", 7_000_000, 13_000_000), ("17", 45_000_000, 48_000_000),
        ("2", 134_000_000, 138_000_000), ("11", 46_000_000, 57_000_000), ("5", 44_000_000, 51_000_000)]


def table(name: str) -> pl.DataFrame:
    return pl.read_csv(W / name, separator="\t", schema_overrides={"#CHROM": pl.String}, null_values=["nan", "NA"])


def main() -> None:
    panel = (pl.scan_csv(W / "panel_eur.afreq", separator="\t", schema_overrides={"#CHROM": pl.String})
             .filter(pl.col("ALT_FREQS").is_between(0.05, 0.95) & (pl.col("OBS_CT") >= 0.98 * 2 * N_EUROPEANS))
             .select("#CHROM", "ID", "REF", "ALT", p_eur="ALT_FREQS").collect())
    panel_hardy = pl.scan_csv(W / "panel_eur.hardy", separator="\t", schema_overrides={"#CHROM": pl.String}).select(
        "ID", p_hwe="MIDP").collect()
    cohort_freq = table("cohort.afreq").select("ID", p_ukr="ALT_FREQS", ukr_obs="OBS_CT")
    cohort_missing = table("cohort.vmiss").select("ID", "F_MISS")
    cohort_hardy = table("cohort.hardy").select("ID", o_het="O(HET_A1)", e_het="E(HET_A1)", c_hwe="MIDP")
    counts = {"panel_eur_common_snps": panel.height, "cohort_pass_biallelic_snps": cohort_freq.height}
    t = panel.with_columns(pos=pl.col("ID").str.split(":").list.get(1).cast(pl.Int64)).join(panel_hardy, on="ID")
    t = t.filter(pl.len().over("#CHROM", "pos") == 1)
    counts["panel_one_record_per_position"] = t.height
    t = t.filter(pl.col("p_hwe") >= 1e-6)
    counts["panel_hwe_kept"] = t.height
    t = t.join(cohort_freq, on="ID").join(cohort_missing, on="ID").join(cohort_hardy, on="ID")
    counts["shared_with_cohort"] = t.height
    t = t.filter(pl.col("F_MISS") <= 0.10)
    counts["cohort_unknown_at_most_10pct"] = t.height
    deficit = (pl.col("o_het") < pl.col("e_het")) & (pl.col("c_hwe") < 0.01)
    excess = (pl.col("o_het") > pl.col("e_het")) & (pl.col("c_hwe") < 1e-4)
    counts["cohort_het_deficit_dropped"] = t.filter(deficit).height
    counts["cohort_het_excess_dropped"] = t.filter(excess).height
    t = t.filter(~deficit & ~excess)
    masked = pl.lit(False)
    for chrom, start, end in MASK:
        masked = masked | ((pl.col("#CHROM") == chrom) & pl.col("pos").is_between(start, end))
    t = t.filter(~masked)
    counts["after_region_mask"] = t.height
    arrays = pl.read_parquet(ARRAY_SITES).select(pl.col("chrom").alias("#CHROM"), "pos", a_ref="ref", a_alt="alt")
    j = t.join(arrays, on=["#CHROM", "pos"], how="left")
    same = ((pl.col("a_ref") == pl.col("REF")) & (pl.col("a_alt") == pl.col("ALT"))) | (
        (pl.col("a_ref") == pl.col("ALT")) & (pl.col("a_alt") == pl.col("REF")))
    j = j.with_columns(on_array=same.fill_null(False))
    counts["candidates"] = j.height
    counts["candidates_on_arrays"] = int(j["on_array"].sum())
    j.select("ID").write_csv(W / "cand.snplist", include_header=False)
    j.filter("on_array").select("ID").write_csv(W / "preferred.snplist", include_header=False)
    j.write_parquet(W / "cand.parquet")
    (W / "site_filter.json").write_text(json.dumps(counts, indent=1))
    print(json.dumps(counts, indent=1))


if __name__ == "__main__":
    main()
