"""PLINK2 on exactly the rows each published curve counted (just-prs's matched-row lists): both public genomes and the 633 Europeans."""
import math,os,subprocess,sys
from pathlib import Path
import polars as pl
R=Path("."); W=Path("v3"); (W/"in").mkdir(parents=True,exist_ok=True); (W/"out").mkdir(exist_ok=True)
def run(*a):
    r=subprocess.run(["bin/p2",*map(str,a),"--threads","3","--memory","9000"],capture_output=True,text=True)
    if r.returncode: raise SystemExit(r.stdout[-1200:]+r.stderr[-800:])
def score(pf,i,tag,*x):
    s=W/"out"/f"{i}.{tag}.sscore"
    if not s.exists(): run("--pfile",pf,"--score",W/"in"/f"{i}.txt",1,2,3,"header","cols=scoresums","--out",str(s)[:-7],*x)
    d=pl.read_csv(s,separator="\t",infer_schema=False); d=d.rename({c:c.lstrip("#") for c in d.columns}); return d.select("IID",pl.col(next(c for c in d.columns if c.endswith("_SUM"))).cast(pl.Float64).alias("s"))
n=sum(1 for l in open("v2/sub.pvar") if l.startswith("##")); V=pl.read_csv("v2/sub.pvar",separator="\t",skip_rows=n,infer_schema=False).select(ID="ID",hm_chr="#CHROM",hm_pos=pl.col("POS").cast(pl.Int64),panel_ref="REF",panel_alt="ALT"); V=V.filter(~pl.col("ID").is_duplicated())
eur=pl.read_csv("v2/eur.txt",has_header=False,new_columns=["IID"]); phi=lambda z:50*(1+math.erf(z/math.sqrt(2))); res=[]
for i in pl.read_csv("plink.csv")["pgs_id"]:
    m=pl.read_parquet(f"manifests/{i}_matched_rows.parquet"); k=m.with_columns(pl.col("hm_chr").cast(pl.String).str.replace("chr","")).join(V,on=["hm_chr","hm_pos","panel_ref","panel_alt"],how="inner").with_columns(a=pl.when("effect_is_alt").then("panel_alt").otherwise("panel_ref"))
    k.group_by("ID","a").agg(pl.col("effect_weight").sum()).write_csv(W/"in"/f"{i}.txt",separator="\t")
    p=score("v2/sub",i,"panel").join(eur,on="IID",how="semi")["s"]; mu,sd=p.mean(),p.std(); row={"pgs_id":i,"rows":m.height,"found":k.height,"mean":mu,"sd":sd}
    for who,pf in (("anton","v2/me"),("livia","v2b/me")):
        if not Path(pf+".pgen").exists(): continue
        s=score(pf,i,who,"--read-freq","v2/eur.afreq")["s"][0]; row|={who:s,f"pct_{who}":phi((s-mu)/sd)}
    res.append(row)
    pl.DataFrame(res,infer_schema_length=None).write_csv("plink_v3.csv")
print("scored",len(res))
