"""Percentiles from PLINK2, second build. Score rows are matched to the 1000 Genomes panel by position and both letters (the panel's own
names), with just-prs's published strand corrections applied as it defines them (key: position, effect letter, other letter, empty allowed).
A row that fits two panel variants (an insertion and a deletion of the same letters at one place) is left out for the person and the people alike.
The person: the file's genotype; no record or a record of another variant there: two reference copies; a call the quality filter
rejected: missing, which PLINK2 fills with twice the European frequency."""
import gzip,json,math,os,subprocess,sys
from pathlib import Path
import polars as pl
from just_prs.scoring import parse_scoring_file
R=Path("WORK_DIR"); W=R/os.environ.get("WORK","v2"); W.mkdir(exist_ok=True); (W/"in").mkdir(exist_ok=True); (W/"out").mkdir(exist_ok=True)
PL=sys.argv[1]; T=os.environ["SLURM_CPUS_PER_TASK"]; S=R/"scores"; C=dict(zip("ACGT","TGCA"))
pre=str(next(p for p in (R/"panel/x").rglob("*GRCh38*.pgen") if not p.name.startswith("._")))[:-5]
def run(*a):
    r=subprocess.run([PL,*map(str,a),"--threads",T,"--memory","12000"],capture_output=True,text=True)
    if r.returncode: raise SystemExit(r.stdout[-1500:]+r.stderr[-1500:])
ids=pl.read_csv(R/"plink.csv")["pgs_id"].to_list(); ONLY=sys.argv[2].split(",") if len(sys.argv)>2 else None; FL=pl.read_parquet("JUST_PRS_CACHE/reference/strand_flips.parquet").select("pgs_id",pl.col("chrom").cast(pl.String).alias("c"),pl.col("pos").cast(pl.Int64).alias("p"),pl.col("effect_allele").alias("e"),pl.col("other_allele").alias("o"),pl.col("flipped_effect_allele").alias("fe"),pl.col("flipped_other_allele").alias("fo"))
def model(i,flip):
    f=sorted(S.glob(f"{i}*GRCh38*")); f=next((x for x in f if x.suffix==".parquet"),f[0]); d=parse_scoring_file(f).collect() if f.suffix!=".parquet" else pl.read_parquet(f)
    d=d.rename({c:c.lstrip("#") for c in d.columns}); cc="hm_chr" if "hm_chr" in d.columns else "chr_name"; pc="hm_pos" if "hm_pos" in d.columns else "chr_position"
    o=pl.col("other_allele").cast(pl.String).str.to_uppercase() if "other_allele" in d.columns else pl.lit(None,dtype=pl.String)
    d=d.select(pl.col(cc).cast(pl.String).str.replace("(?i)^chr","").alias("c"),pl.col(pc).cast(pl.Int64,strict=False).alias("p"),pl.col("effect_allele").cast(pl.String).str.to_uppercase().alias("e"),o.alias("o"),pl.col("effect_weight").cast(pl.Float64).alias("w"))
    d=d.with_columns(o=pl.when(pl.col("o")=="").then(None).otherwise(pl.col("o")))
    if flip:
        x=FL.filter(pl.col("pgs_id")==i).drop("pgs_id").unique(["c","p","e","o"]); d=d.join(x,on=["c","p","e","o"],how="left",nulls_equal=True); n=d["fe"].is_not_null().sum()
        d=d.with_columns(o=pl.when(pl.col("fe").is_not_null()).then(pl.col("fo")).otherwise(pl.col("o")),e=pl.coalesce("fe","e")).drop("fe","fo")
    else: n=0
    return d.with_row_index("r"),n
if not (W/"sub.done").exists():
    pl.concat([model(i,False)[0].select("c","p").drop_nulls() for i in ids]).unique().sort("c","p").with_columns(q=pl.col("p")).write_csv(W/"pos.bed",separator="\t",include_header=False)
    run("--pfile",pre,"vzs","--chr","1-22","--extract","bed1",W/"pos.bed","--make-pgen","--out",W/"sub"); (W/"sub.done").touch(); print("panel cut",flush=True)
n=sum(1 for l in open(W/"sub.pvar") if l.startswith("##")); V=pl.read_csv(W/"sub.pvar",separator="\t",skip_rows=n,infer_schema=False).select(c=pl.col("#CHROM"),p=pl.col("POS").cast(pl.Int64),ID="ID",R="REF",A="ALT")
dup=V.filter(V["ID"].is_duplicated())["ID"].unique(); print("names the panel holds twice, left out",len(dup),flush=True); V=V.filter(~pl.col("ID").is_in(dup.implode()))
psam=pl.read_csv(W/"sub.psam",separator="\t",comment_prefix="##",infer_schema=False); psam=psam.rename({c:c.lstrip("#") for c in psam.columns}); pop=next(c for c in psam.columns if c.lower()=="superpop"); eur=psam.filter(pl.col(pop)=="EUR").select("IID"); (W/"eur.txt").exists() or eur.write_csv(W/"eur.txt",include_header=False)
if not (W/"eur.afreq").exists(): run("--pfile",W/"sub","--keep",W/"eur.txt","--freq","--out",W/"eur")
if not (W/"me.done").exists():
    want=set(zip(V["c"],V["p"])); calls={}; bad=set()
    for l in gzip.open(os.environ["VCF"],"rt") if os.environ["VCF"].endswith("gz") else open(os.environ["VCF"]):
        if l[0]=="#": continue
        f=l.split("\t",10); k=(f[0].removeprefix("chr"),int(f[1]))
        if k in want: calls.setdefault(k,[]).append((f[3],f[4].split(","),f[9].split(":")[0].replace("|","/").split("/"))) if f[6] in("PASS",".") else bad.add(k)
    st=dict.fromkeys(("file","another variant","assumed","filtered"),0)
    with open(W/"me.vcf","w") as o:
        o.write('##fileformat=VCFv4.2\n##FORMAT=<ID=GT,Number=1,Type=String,Description="G">\n'+"".join(f"##contig=<ID={c}>\n" for c in V["c"].unique(maintain_order=True))+"#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tME\n")
        for c,p,i,r,a in V.iter_rows():
            k=(c,p); g="0/0"; m=[(al,gt) for ref,al,gt in calls.get(k,()) if ref==r]
            if m and "." not in m[0][1]: g="/".join("1" if x!="0" and m[0][0][int(x)-1]==a else "0" for x in m[0][1]); g=g if "/" in g else g+"/"+g; st["file"]+=1
            elif k in calls: st["another variant"]+=1
            elif k in bad: g="./."; st["filtered"]+=1
            else: st["assumed"]+=1
            o.write(f"{c}\t{p}\t{i}\t{r}\t{a}\t.\t.\t.\tGT\t{g}\n")
    print("person",st,flush=True); run("--vcf",W/"me.vcf","--make-pgen","--sort-vars","--out",W/"me"); (W/"me.done").touch()
def score(pf,i,tag,src,*x):
    out=W/"out"/f"{i}.{tag}"; s=Path(f"{out}.sscore")
    if not s.exists(): run("--pfile",pf,"--score",src,1,2,3,"header","cols=scoresums","--out",out,*x)
    d=pl.read_csv(s,separator="\t",infer_schema=False); d=d.rename({c:c.lstrip("#") for c in d.columns}); return d.select("IID",pl.col(next(c for c in d.columns if c.endswith("_SUM"))).cast(pl.Float64).alias("s"))
phi=lambda z:50*(1+math.erf(z/math.sqrt(2))); res=[]; D={r["pgs_id"]:r for r in pl.read_csv(R/"plink.csv").iter_rows(named=True)}
for i in (ONLY or ids):
    row={"pgs_id":i,"mean_app":D[i]["mean_app"],"sd_app":D[i]["sd_app"]}
    for tag in ("fixed","raw"):
        d,nf=model(i,tag=="fixed")
        if tag=="raw" and not row["corrected"]:
            for k in ("mean","sd","me","pct","rank"): row[k+"_raw"]=row[k+"_fixed"]
            continue
        j=d.join(V,on=["c","p"],how="inner").filter(((pl.col("e")==pl.col("R"))&(pl.col("o").is_null()|(pl.col("o")==pl.col("A"))))|((pl.col("e")==pl.col("A"))&(pl.col("o").is_null()|(pl.col("o")==pl.col("R")))))
        many=j.group_by("r").len().filter(pl.col("len")>1); k=j.join(many,on="r",how="anti"); f=W/"in"/f"{i}.{tag}.txt"; tot=d["w"].abs().sum()
        k.group_by("ID","e").agg(pl.col("w").sum(),pl.col("c").first(),pl.col("p").first()).sort(pl.col("c").cast(pl.Int32),"p","ID").select("ID","e","w").write_csv(f,separator="\t")
        if tag=="fixed": row|={"rows":d.height,"used":k.height,"two_spellings":many.height,"corrected":nf,"weight_used":k["w"].abs().sum()/tot}
        p=score(W/"sub",i,"panel."+tag,f).join(eur,on="IID",how="semi")["s"]; me=score(W/"me",i,"me."+tag,f,"--read-freq",W/"eur.afreq")["s"][0]; m,s=p.mean(),p.std()
        row|={f"mean_{tag}":m,f"sd_{tag}":s,f"me_{tag}":me,f"pct_{tag}":phi((me-m)/s),f"rank_{tag}":100*(p<me).mean()}
    res.append(row); pl.DataFrame(res,infer_schema_length=None).write_csv(R/("plink_v2_try.csv" if ONLY else os.environ.get("OUT","plink_v2.csv")))
print("scored",len(res),"of",len(ids))
