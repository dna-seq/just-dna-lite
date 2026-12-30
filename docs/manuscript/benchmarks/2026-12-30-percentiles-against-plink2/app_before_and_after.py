"""The app's scorer as it stands, and as it was (our filter's calls left out, every place counted), on one genome."""
import json,sys,time
from just_dna_pipelines.runtime import load_env
load_env()
from pathlib import Path
import polars as pl
from just_prs.prs_catalog import PRSCatalog
from just_prs.scoring import resolve_cache_dir
from just_dna_pipelines.annotation import module_prs as M
n=Path(sys.argv[1]).resolve(); ids=[i for i in pl.read_csv("plink.csv")["pgs_id"] if i!="PGS000039"]; t=time.time()
rows=M.just_prs_scorer(n,ids,"EUR"); json.dump({r["pgs_id"]:r for r in rows},open(f"{sys.argv[2]}_new.json","w")); print("new",round(time.time()-t),flush=True)
c=M.shared_catalog(PRSCatalog,resolve_cache_dir()); g=pl.scan_parquet(n).rename({"start":"pos"}).select(M.SCORED_COLUMNS).collect().lazy()
r=c.compute_prs_batch(n,ids,genome_build="GRCh38",genotypes_lf=g,reference_restoration=True,sample_build="GRCh38",precomputed_policy="off"); o={}
for x in r.results: o[x.pgs_id]={"score":x.score,"percentile":c.percentile_full(x.score,x.pgs_id,ancestry="EUR",weight_mass_coverage=x.weight_mass_coverage,karyotype=x.karyotype,x_coding=x.x_coding).percentile,"headline":x.percentile}
json.dump(o,open(f"{sys.argv[2]}_old.json","w")); print("old",round(time.time()-t))
