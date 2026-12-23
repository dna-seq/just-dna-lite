"""Writer's item 3: Anton's LDL percentiles on the web UI's default path (absent loci as hom-ref) vs present-only."""
import json, statistics, sys, time
from pathlib import Path
from just_dna_pipelines.runtime import load_env
load_env()
from just_prs import resolve_cache_dir
from just_prs.prs_catalog import PRSCatalog
from just_prs.enrich import enrich_prs_result
from just_dna_pipelines.annotation.module_prs import _genotypes
from just_dna_pipelines.lite_mcp import prs_catalog as pc

normalized = Path("<checkout>/data/output/users/public/antonkulaga/user_vcf_normalized.parquet")
group = next(t for t in pc.search_traits("LDL cholesterol", "concept", 50, 0).traits if t.trait == "LDL cholesterol")
ids = group.pgs_ids
print("LDL ids", len(ids), flush=True)
cat = PRSCatalog(cache_dir=resolve_cache_dir()); best = cat.best_performance().collect()
out = {}
for label, kwargs in (("default_restored", dict(reference_restoration=True)),
                      ("present_only", dict(reference_restoration=False, genotype_input_mode="plink_present_only"))):
    t = time.time()
    batch = cat.compute_prs_batch(normalized, ids, genome_build="GRCh38", genotypes_lf=_genotypes(normalized),
                                  sample_build="GRCh38", precomputed_policy="off", **kwargs)
    rows = []
    for r in batch.results:
        e = enrich_prs_result(r, cat, best, genome_build="GRCh38", selected_ancestry="EUR")
        rows.append({"pgs_id": r.pgs_id, "percentile": e.percentile, "z": e.z_score, "match_rate": r.match_rate,
                     "n_variants": r.variants_total, "quality": e.quality_label, "score": r.score})
    out[label] = rows
    hm = [x["percentile"] for x in rows if x["percentile"] is not None and x["quality"] in ("High", "Moderate")]
    zs = [x["z"] for x in rows if x["z"] is not None]
    print(label, "scored", len(rows), "median pct (High/Moderate)", statistics.median(hm) if hm else None, "n", len(hm),
          "mean z", round(statistics.mean(zs), 2) if zs else None, "seconds", round(time.time() - t), flush=True)
Path("<data>/prs-default-test/results.json").write_text(json.dumps(out, indent=1, default=str))
