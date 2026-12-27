import polars as pl
import json,sys,re,os,time,shutil,traceback
from pathlib import Path
from just_dna_pipelines.runtime import load_env; load_env()
from just_dna_pipelines.annotation.normalization import normalize_vcf
from just_dna_pipelines.annotation import module_prs, builds
from just_dna_pipelines import sample_ancestry
from just_dna_pipelines.module_config import MODULES_CONFIG
FILTERS=MODULES_CONFIG.quality_filters
from just_dna_pipelines.annotation.liftover import default_liftover_inputs
LIFT=default_liftover_inputs()
R=Path(os.environ["OPENSNP_RUN"]); G=Path(os.environ["OPENSNP_DUMP"])/"genotypes/opensnp_datadump.20250407"
IDS=["PGS004427","PGS003510","PGS002135","PGS003573","PGS002231","PGS002685","PGS004407","PGS002146"]
def files(p):
    f=[x for x in p["files"] if x.endswith((".23andme.txt",".ancestry.txt"))]
    return sorted(f,key=lambda x:(not x.endswith(".23andme.txt"),-(G/x).stat().st_size))
P=json.load(open(R/"people.json")); part,parts=int(sys.argv[1]),int(sys.argv[2]); only=sys.argv[3:]
todo=only or sorted(P,key=int)[part::parts]
for u in todo:
    out=R/"rows"/f"{u}.json"; out.parent.mkdir(exist_ok=True)
    if out.exists() and "error" not in json.load(open(out)): continue
    fs=files(P[u])
    if not fs: continue
    t=time.time(); w=Path(os.environ["TMPDIR"])/u; w.mkdir(parents=True,exist_ok=True); res={"user":u,"file":fs[0]}
    try:
        refused=[]
        for f in fs:
            try: n=normalize_vcf(G/f,FILTERS,w,u,liftover=LIFT); break
            except Exception as e: refused.append([f,f"{type(e).__name__}: {e}"[:400]])
        else: raise RuntimeError(f"no readable file: {refused}")
        res["file"]=f; res["refused"]=refused; q=w/"user_vcf_normalized.parquet"; res["norm"]=json.loads(n.model_dump_json())
        (R/"thin").mkdir(exist_ok=True)
        (pl.scan_parquet(q).filter(pl.col("chrom").cast(pl.String).is_in([str(i) for i in range(1,23)])&(pl.col("start")%5==0)&pl.col("GT").str.contains(r"^\d+[/|]\d+$"))
          .select(pl.col("chrom").cast(pl.String).cast(pl.Int8),pl.col("start").cast(pl.Int64),pl.col("ref").cast(pl.String),
                  (pl.col("GT").str.extract(r"^(\d+)",1).ne("0").cast(pl.Int8)+pl.col("GT").str.extract(r"(\d+)$",1).ne("0").cast(pl.Int8)).alias("d"))
          .unique(["chrom","start"],keep="any").sort("chrom","start").collect().write_parquet(R/"thin"/f"{u}.parquet"))
        res["t_norm"]=round(time.time()-t)
        res["scores"]=[{k:v for k,v in r.items() if isinstance(v,(int,float,str,bool,type(None)))} for r in module_prs.just_prs_scorer(q,IDS,"EUR")]
    except Exception as e: res["error"]=f"{type(e).__name__}: {e}"[:500]; traceback.print_exc()
    res["seconds"]=round(time.time()-t); out.write_text(json.dumps(res,default=str)); shutil.rmtree(w); print(u,res["file"],res["seconds"],res.get("error","ok"),flush=True)
