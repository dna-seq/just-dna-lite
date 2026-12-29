"""The app's scoring call with just-prs's strand correction on (the app's default) and off, absent places not counted."""
import json, sys, time
from importlib.metadata import version
from pathlib import Path
import polars as pl
from just_dna_pipelines.runtime import load_env
load_env()
from just_prs import resolve_cache_dir
from just_prs.prs_catalog import PRSCatalog
from just_prs.strand import empty_strand_flips
from just_dna_pipelines.annotation import module_prs
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.module_config import QualityFilters
vcf, app_parquet, work, out = map(Path, sys.argv[1:5])
ids = (out / "pgs_ids.txt").read_text().split()
AUTO = [str(i) for i in range(1, 23)]
passdir = work / "passraw"; passdir.mkdir()
normalize_vcf(vcf, QualityFilters(pass_filters=["PASS", "."]), passdir, "p")
rows, records = [], {}
catalog = PRSCatalog(resolve_cache_dir())
for name, src in {"pass_records": passdir / "user_vcf_normalized.parquet", "app_filter": app_parquet}.items():
    parquet = work / f"{name}.parquet"
    pl.scan_parquet(src).filter(pl.col("chrom").is_in(AUTO)).sink_parquet(parquet)
    records[name] = pl.scan_parquet(parquet).select(pl.len()).collect().item()
    for flips in (True, False):
        left, errors = list(ids), {}
        for attempt in range(6):
            batch = catalog.compute_prs_batch(
                parquet, left, genome_build="GRCh38", genotypes_lf=module_prs._genotypes(parquet), sample_build="GRCh38",
                reference_restoration=False, precomputed_policy="off", strand_flips=None if flips else empty_strand_flips())
            for r in batch.results:
                rows.append({"input": name, "strand_corrected": flips, "pgs_id": r.pgs_id, "score": r.score,
                             "variants_matched": r.variants_matched, "variants_total": r.variants_total,
                             "flipped": r.variants_strand_flipped})
            done = {r.pgs_id for r in batch.results}
            errors = {o.pgs_id: o.error for o in batch.outcomes if o.status == "failed"}
            left = [i for i in left if i not in done]
            if not left:
                break
            print("retry", left, flush=True); time.sleep(30 * (attempt + 1))
        print("@", name, flips, "scored", len(ids) - len(left), "left", {i: errors.get(i) for i in left}, flush=True)
        pl.DataFrame(rows, infer_schema_length=None).write_csv(out / "app_scores.csv")
(out / "flip_meta.json").write_text(json.dumps({"just_prs": version("just-prs"), "records": records}))
