"""The app's scorer with the reference letters the table leaves blank taken from the curves' own lists."""
import json,sys,time
from just_dna_pipelines.runtime import load_env
load_env()
from pathlib import Path
import polars as pl
from just_prs.prs import prepare_reference_universe
from just_dna_pipelines.annotation import module_prs as M
ids=[i for i in pl.read_csv("plink.csv")["pgs_id"] if i!="PGS000039"]
m=pl.concat([pl.read_parquet(f"manifests/{i}_matched_rows.parquet",columns=["hm_chr","hm_pos","panel_ref"]) for i in ids]).unique().rename({"hm_chr":"chrom","hm_pos":"pos","panel_ref":"ref"}); amb=m.select(pl.struct("chrom","pos").is_duplicated().sum()).item(); print("places with two letters among lists",amb,flush=True)
m=m.unique(["chrom","pos"]).with_columns(genome_build=pl.lit("GRCh38"),ref_source=pl.lit("panel")); h=prepare_reference_universe(m.select("chrom","pos","ref","ref_source"),genome_build="GRCh38"); places=m.select("chrom","pos")
base=M._genotypes
M.panel_places=lambda c:h
def g(n,off=None):
    lf=base(n); s=lf.collect_schema(); return lf.join(places.lazy().with_columns(pl.col(c).cast(s[c]) for c in ("chrom","pos")),on=["chrom","pos"],how="semi")
M._genotypes=g; o={}
for who,n in (("anton","me/user_vcf_normalized.parquet"),("livia",sys.argv[1])):
    t=time.time(); M.partial_file=lambda n:""; o[who]={r["pgs_id"]:r for r in M.just_prs_scorer(Path(n).resolve(),ids,"EUR")}; print(who,round(time.time()-t),flush=True); json.dump(o,open("filled.json","w"))
