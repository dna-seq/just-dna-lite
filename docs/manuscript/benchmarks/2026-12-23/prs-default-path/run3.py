"""Why eight genome-wide LDL models returned nothing on the default path (the writer, 2026-12-23)."""
from pathlib import Path
from just_dna_pipelines.runtime import load_env
load_env()
from just_prs import resolve_cache_dir
from just_prs.prs_catalog import PRSCatalog
from just_dna_pipelines.annotation.module_prs import _genotypes
ids = ["PGS002150", "PGS003492", "PGS003787", "PGS003792", "PGS003795", "PGS003869", "PGS003974", "PGS004981"]
norm = Path("<checkout>/data/output/users/public/antonkulaga/user_vcf_normalized.parquet")
cat = PRSCatalog(cache_dir=resolve_cache_dir())
for label, kw in (("default", dict(reference_restoration=True)), ("present_only", dict(reference_restoration=False, genotype_input_mode="plink_present_only"))):
    b = cat.compute_prs_batch(norm, ids, genome_build="GRCh38", genotypes_lf=_genotypes(norm), sample_build="GRCh38", precomputed_policy="off", **kw)
    got = {r.pgs_id for r in b.results}
    for o in b.outcomes:
        print(label, o.pgs_id, o.status, (o.error or "")[:300], "result" if o.pgs_id in got else "no result", flush=True)
