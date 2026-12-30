"""Are the calls the quality filter dropped real? Each is set against a neighbour inherited with it (r2 >= 0.98 among 633 Europeans) that the file calls plainly."""
import polars as pl,subprocess,random
from pathlib import Path
L=Path("ld"); random.seed(7)
def pv(p):
    n=sum(1 for l in open(p) if l.startswith("##")); return pl.read_csv(p,separator="\t",skip_rows=n,infer_schema=False).select(ID="ID",c="#CHROM",p=pl.col("POS").cast(pl.Int64),R="REF",A="ALT")
V=pv("v2/sub.pvar"); V=V.filter(~pl.col("ID").is_duplicated())
def calls(path):
    return pl.scan_parquet(path).select(c=pl.col("chrom").cast(pl.String),p=pl.col("start").cast(pl.Int64),R=pl.col("ref").cast(pl.String),A=pl.col("alt").cast(pl.String),GT=pl.col("GT").cast(pl.String),DP=pl.col("DP").cast(pl.Float64),Q=pl.col("qual").cast(pl.Float64),F=pl.col("filter").cast(pl.String))
F=calls("me/user_vcf_filtered_out_calls.parquet").collect(); K=calls("me/user_vcf_normalized.parquet").collect()
def dose(g): return pl.when(g.is_in(["0/1","1/0","0|1","1|0"])).then(1).when(g.is_in(["1/1","1|1"])).then(2).when(g.is_in(["0/0","0|0"])).then(0)
P=V.join(F.filter(pl.col("F")=="PASS"),on=["c","p","R","A"]).with_columns(d=dose(pl.col("GT")),kind=pl.lit("dropped PASS "))
RC=V.join(F.filter(pl.col("F")=="RefCall").drop("R","A"),on=["c","p"]).with_columns(d=pl.lit(0),kind=pl.lit("RefCall "))
N=V.join(K,on=["c","p","R","A"]).with_columns(d=dose(pl.col("GT")),kind=pl.lit("kept "))
cols=["ID","c","p","kind","GT","DP","Q","d"]; print("at panel places:",P.height,RC.height,N.height,flush=True)
S=pl.concat([x.drop_nulls("d").select(cols).sample(min(4000,x.drop_nulls("d").height),seed=7) for x in (P,RC.filter(pl.col("GT")=="0/0"),RC.filter(pl.col("GT")!="0/0"),N)])
S.select("ID").write_csv(L/"t.txt",include_header=False)
subprocess.run(["bin/p2","--pfile","v2/sub","--keep","v2/eur.txt","--maf","0.02","--ld-snp-list",str(L/"t.txt"),"--r2-unphased","--ld-window-kb","150","--ld-window-r2","0.98","--threads","3","--memory","9000","--out",str(L/"r")],check=True,stdout=subprocess.DEVNULL)
r=pl.read_csv(L/"r.vcor",separator="\t",infer_schema_length=0); r=r.rename({c:c.lstrip("#") for c in r.columns})
a=pl.read_csv("v2/eur.afreq",separator="\t",infer_schema_length=0).select(ID="ID",f=pl.col("ALT_FREQS").cast(pl.Float64,strict=False)); fr=dict(a.iter_rows())
bad=set(zip(F["c"],F["p"])); kept={(c,p,x,y):d for c,p,x,y,d in N.select("c","p","R","A","d").iter_rows()}; keptpos=set(zip(K["c"],K["p"])); info={i:(c,p,x,y) for i,c,p,x,y in V.iter_rows()}
near={}
want=set(S["ID"])
for x,y in r.select("ID_A","ID_B").iter_rows():
    for s,t in ((x,y),(y,x)):
        if s in want: near.setdefault(s,[]).append(t)
out=[]
for i,c,p,k,g,dp,q,d in S.iter_rows():
    if fr.get(i) is None or abs(fr[i]-.5)<.06: continue
    votes=[]
    for t in near.get(i,()):
        u=info.get(t)
        if not u or (u[0],u[1]) in bad or fr.get(t) is None or abs(fr[t]-.5)<.03: continue
        # only a neighbour the file calls: an absent one is itself an assumption
        e=kept.get(u)
        if e is None:
            if (u[0],u[1]) in keptpos: continue
            e=0; plain=False
        else: plain=True
        votes.append((plain,e if (fr[i]>.5)==(fr[t]>.5) else 2-e))
    if votes: 
        pl_=[v for a,v in votes if a]; use=pl_ or [v for _,v in votes]; m=max(set(use),key=use.count); out.append((k+g,dp,q,d,m,bool(pl_)))
o=pl.DataFrame(out,schema=["kind","DP","Q","read","neighbour","plain"],orient="row"); o.write_parquet(L/"ld.parquet")
print(o.group_by("kind").agg(n=pl.len(),as_read=(pl.col("read")==pl.col("neighbour")).mean().round(3),two_ref=(pl.col("neighbour")==0).mean().round(3),one=(pl.col("neighbour")==1).mean().round(3),two_alt=(pl.col("neighbour")==2).mean().round(3)).sort("n",descending=True))
q=o.filter(pl.col("kind").str.starts_with("dropped")).with_columns(depth=pl.col("DP").cut([4,7,10]),qual=pl.col("Q").cut([5,10,15,20]))
print(q.group_by("depth").agg(n=pl.len(),as_read=(pl.col("read")==pl.col("neighbour")).mean().round(3),two_ref=(pl.col("neighbour")==0).mean().round(3)).sort("depth")); print(q.group_by("qual").agg(n=pl.len(),as_read=(pl.col("read")==pl.col("neighbour")).mean().round(3),two_ref=(pl.col("neighbour")==0).mean().round(3)).sort("qual"))
