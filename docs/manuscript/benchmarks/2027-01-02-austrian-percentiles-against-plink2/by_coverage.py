import polars as pl,glob,os
D=pl.read_csv("app_against_plink2.csv").with_columns(a=pl.col("diff").abs())
S=[]
for f in glob.glob("WORK_DIR/plink/scores/*.parquet"):
    i=os.path.basename(f).split("_")[0]; s=pl.read_parquet(f); w=s["effect_weight"].cast(pl.Float64).abs(); x=s["hm_chr"].cast(pl.String).is_in(["X","Y","XY","23"])
    S.append((i,int(x.sum()),float(w.filter(x).sum()/w.sum())))
S=pl.DataFrame(S,schema=["pgs_id","x_rows","x_weight"],orient="row"); D=D.join(S,on="pgs_id",how="left"); D.write_csv("app_against_plink2.csv")
print(S.filter(pl.col("x_rows")>0).sort("x_weight",descending=True))
U=pl.concat([pl.read_csv(f"WORK_DIR/plink/plink_PGA{n}.csv").select("pgs_id","weight_used",person=pl.lit(f"PGA{n}")) for n in range(1,24)],how="vertical_relaxed"); D=D.join(U,on=["pgs_id","person"],how="left")
def s(q,l): print(l,"models",q["pgs_id"].n_unique(),"n",q.height,"median",q["a"].median(),"w1",(q["a"]<=1).sum(),round((q["a"]<=1).mean()*100,1),"w2",round((q["a"]<=2).mean()*100,1),"w5",(q["a"]<=5).sum(),round((q["a"]<=5).mean()*100,1),"max",q["a"].max(),"corr",round(q.select(pl.corr("app","plink2")).item(),5))
s(D,"all"); A=D.filter(pl.col("x_rows")==0); s(A,"no X"); s(D.filter(pl.col("x_rows")>0),"with X")
full=A.filter(pl.col("weight_used")>0.9999); s(full,"no X, PLINK2 counts every weight"); s(A.filter(pl.col("weight_used")<=0.9999),"no X, PLINK2 lacks some weight")
print(A.sort("a",descending=True).head(8).select("person","pgs_id","app","plink2","diff","rows","used","weight_used"))
m=A.group_by("pgs_id").agg(pl.col("a").median()); print("no-X models with median<=1",(m["a"]<=1).sum(),"of",m.height)
