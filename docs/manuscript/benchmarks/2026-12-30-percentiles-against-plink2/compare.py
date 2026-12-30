import csv,json,statistics as st
from just_dna_pipelines.runtime import load_env
load_env()
import polars as pl
from just_prs.scoring import resolve_cache_dir
P={r["pgs_id"]:r for r in csv.DictReader(open("plink_v3.csv")) if r["rows"]==r["found"]}
F=json.load(open("filled.json")); N={"anton":{i:{"percentile":r["panel_pct"]} for i,r in json.load(open("ways_app.json")).items()},"livia":json.load(open("livia_new.json"))}
O={"anton":{i:{"percentile":r["panel_pct"]} for i,r in json.load(open("ways_now.json")).items()},"livia":json.load(open("livia_old.json"))}
H=json.load(open("livia_old.json"))
raw=json.load(open("ways_now.json")); print(list(raw.values())[0].keys())
U=pl.scan_parquet(resolve_cache_dir()/"reference"/"reference_allele_universe.parquet").select(hm_chr="chrom",hm_pos="pos",src="ref_source")
M=pl.concat([pl.read_parquet(f"manifests/{i}_matched_rows.parquet",columns=["pgs_id","hm_chr","hm_pos","panel_ref","panel_alt"]) for i in P])
m=U.join(M.lazy(),on=["hm_chr","hm_pos"],how="right").with_columns(src=pl.col("src").fill_null("absent from the table")).collect(); print(m.group_by("src").agg(pl.len(),places=pl.struct("hm_chr","hm_pos").n_unique()).rows())
hit=set(m.filter(~pl.col("src").is_in(["panel","fasta"]))["pgs_id"]); print("models with blank places",len(hit),"of",len(P))
for w in ("anton","livia"):
    I=[i for i in P if all(s.get(i,{}).get("percentile") is not None for s in (O[w],N[w],F[w]))]
    for lab,J in (("all",I),("blank",[i for i in I if i in hit]),("none blank",[i for i in I if i not in hit])):
        for n,s in (("before",O[w]),("main",N[w]),("filled",F[w])):
            q=[abs(s[i]["percentile"]-float(P[i]["pct_"+w])) for i in J]; print(w,lab,n,len(q),"median",round(st.median(q),3),"w1",sum(x<=1 for x in q),"w5",sum(x<=5 for x in q),"max",round(max(q),1))
