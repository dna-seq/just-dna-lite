"""Is Anton's LDL median (~1.5th percentile on both paths) his, or an offset? Livia on LDL, Anton on height."""
import statistics, time
from pathlib import Path
from just_dna_pipelines.runtime import load_env
load_env()
from just_prs import resolve_cache_dir
from just_prs.prs_catalog import PRSCatalog
from just_prs.enrich import enrich_prs_result
from just_dna_pipelines.annotation.module_prs import _genotypes
from just_dna_pipelines.lite_mcp import prs_catalog as pc
base = Path("<checkout>/data/output/users/public")
genomes = {"anton": base / "antonkulaga/user_vcf_normalized.parquet",
           "livia": base / "SIMHIFQTILQ.hard-filtered/user_vcf_normalized.parquet"}
def group(name):
    return next(t for t in pc.search_traits(name, "concept", 50, 0).traits if t.trait.lower().startswith(name.lower()))
cat = PRSCatalog(cache_dir=resolve_cache_dir()); best = cat.best_performance().collect()
for who, trait in (("livia", "LDL cholesterol"), ("anton", "Height"), ("livia", "Height")):
    g = group(trait); norm = genomes[who]; t = time.time()
    batch = cat.compute_prs_batch(norm, g.pgs_ids, genome_build="GRCh38", genotypes_lf=_genotypes(norm),
                                  sample_build="GRCh38", precomputed_policy="off", reference_restoration=False,
                                  genotype_input_mode="plink_present_only")
    rows = [enrich_prs_result(r, cat, best, genome_build="GRCh38", selected_ancestry="EUR") for r in batch.results]
    hm = [e.percentile for e in rows if e.percentile is not None and e.quality_label in ("High", "Moderate")]
    zs = [e.z_score for e in rows if e.z_score is not None]
    print(who, g.trait, "models", len(g.pgs_ids), "median pct", round(statistics.median(hm), 2) if hm else None,
          "n", len(hm), "mean z", round(statistics.mean(zs), 2) if zs else None,
          "sd z", round(statistics.pstdev(zs), 2) if zs else None, "s", round(time.time() - t), flush=True)
