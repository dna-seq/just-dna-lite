"""The app's own scorer on just-prs 0.12.15, with or without the table of counted rows: argv genome, way, output."""
import json,sys,time
from pathlib import Path
from just_dna_pipelines.runtime import load_env
load_env()
import polars as pl, just_prs, importlib.metadata as md
from just_prs.scoring import resolve_cache_dir
from just_dna_pipelines.annotation import module_prs as M
who,way,out=sys.argv[1:]; P=Path("WORK_DIR")
f={"anton":P/"me/user_vcf_normalized.parquet","livia":Path("WORK_DIR/public-genomes/SIMHIFQTILQ.hard-filtered/user_vcf_normalized.parquet")}[who].resolve()
has=(Path(resolve_cache_dir())/M.PANEL_ROWS).exists(); assert has==(way=="with"),(has,way)
print(just_prs.__file__,resolve_cache_dir(),M.__file__,flush=True)
ids=[i for i in pl.read_csv(P/"plink.csv")["pgs_id"] if i!="PGS000039"]; t=time.time()
M.fetch_panel_rows(); assert (Path(resolve_cache_dir())/M.PANEL_ROWS).exists()==has
rows=M.just_prs_scorer(f,ids,"EUR"); print(len(rows),round(time.time()-t),flush=True)
Path(out).write_text(json.dumps({r["pgs_id"]:{"percentile":r.get("percentile"),"why":r.get(M.UNSCORED_KEY)} for r in rows}))
