import os,sys
from just_dna_pipelines.runtime import load_env
load_env()
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import inspect,polars as pl
from just_prs.hf import pull_matched_rows
ids=pl.read_csv("plink.csv")["pgs_id"].to_list(); D=Path("manifests"); D.mkdir(exist_ok=True); print(inspect.signature(pull_matched_rows),flush=True)
def one(i):
    try: return i,str(pull_matched_rows(i,D))
    except Exception as e: return i,"ERR "+repr(e)[:150]
with ThreadPoolExecutor(6) as ex: r=dict(ex.map(one,ids))
print([(k,v) for k,v in r.items() if v.startswith("ERR") or v=="None"][:10],len(r)); f=r["PGS000006"]; print(f)
m=pl.read_parquet(f); pl.Config.set_tbl_cols(30); print(m.schema); print(m.filter(pl.col("scoring_row").is_duplicated()).head(8))
