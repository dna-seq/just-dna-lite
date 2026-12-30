"""The same scoring, with the reader's call left out where its REF is another than the record the curve counted (another event at that place), so it reads as the reference there."""
import json,time,sys
from pathlib import Path
from just_dna_pipelines.runtime import load_env
load_env()
import polars as pl
from just_prs.prs_catalog import PRSCatalog
from just_prs.scoring import resolve_cache_dir
from just_dna_pipelines.annotation import module_prs as M
P=Path("RUNS"); c=PRSCatalog(resolve_cache_dir()); N=json.load(open("new.json")); o={}
for who,n in (("anton",P/"me/user_vcf_normalized.parquet"),("livia",Path("RUNS/output/public-genomes/SIMHIFQTILQ.hard-filtered/user_vcf_normalized.parquet"))):
    n=n.resolve(); g=M._genotypes(n).select(M.SCORED_COLUMNS).collect(); o[who]={}; t=time.time()
    for i in N[who]:
        k=pl.read_parquet(P/f"manifests/{i}_matched_rows.parquet").select(chrom=pl.col("hm_chr").cast(pl.String).str.replace("chr",""),pos=pl.col("hm_pos").cast(g.schema["pos"]),panel_ref=pl.col("panel_ref").cast(pl.String)).unique()
        k=k.filter(pl.len().over("chrom","pos")==1)
        b=g.join(k,on=["chrom","pos"],how="inner").filter(pl.col("ref").cast(pl.String)!=pl.col("panel_ref")).select("chrom","pos").unique()
        if b.height==0: o[who][i]=N[who][i]|{"left_out":0}; continue
        x=c.compute_prs_batch(n,[i],genome_build="GRCh38",genotypes_lf=g.join(b,on=["chrom","pos"],how="anti").lazy(),reference_restoration=True,sample_build="GRCh38",precomputed_policy="off").results[0]
        o[who][i]={"score":x.score,"panel_score":x.panel_score,"left_out":b.height,"percentile":c.percentile_full(x.score,i,ancestry="EUR",weight_mass_coverage=x.weight_mass_coverage,karyotype=x.karyotype,x_coding=x.x_coding,panel_score=x.panel_score).percentile}
        json.dump(o,open("same.json","w"))
    print(who,len(o[who]),"models with a call left out",sum(v["left_out"]>0 for v in o[who].values()),round(time.time()-t),flush=True); json.dump(o,open("same.json","w"))
