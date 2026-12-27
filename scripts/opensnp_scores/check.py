# /// script
# requires-python = ">=3.12"
# dependencies = ["numpy", "scipy", "polars"]
# ///
import numpy as np, polars as pl, analyse as a
from scipy import stats
d=a.load(); pcs,same,_=a.structure(d["user"].to_list())
m=np.ones(d.height,bool)
for k in range(4):
    v=pcs[:,k]; m&=np.abs(v-np.median(v))<=5*np.median(np.abs(v-np.median(v)))
d=d.with_columns([pl.Series(f"pc{k+1}",pcs[:,k]/pcs[:,k].std()) for k in range(4)]).filter(pl.Series(m))
ids=sum(a.FAMILY.values(),[]); C=np.column_stack([d[f"pc{i}"] for i in range(1,5)])
Z={}
for p in ids: Z[p]=a.rank_within(d[p].to_numpy(),d["chip"].to_numpy())
ok=~np.isnan(np.column_stack(list(Z.values()))).any(1)
R=np.corrcoef([a.residual(Z[p][ok],C[ok]) for p in ids]); print("score against score, n",ok.sum()); print(ids); print(np.round(R,2))
dd=d.filter(pl.Series(ok)); c=C[ok]
def r(p,t,mask): 
    return a.residual(stats.rankdata(Z[p][ok][mask]),c[mask]), a.residual(stats.rankdata(dd[t].to_numpy()[mask]),c[mask])
q=dd["iq"].is_not_null().to_numpy(); x,y=r("PGS004427","iq",q)
rng=np.random.default_rng(1); b=[np.corrcoef(x[i],y[i])[0,1] for i in rng.integers(0,len(x),(5000,len(x)))]; perm=[abs(np.corrcoef(rng.permutation(x),y)[0,1]) for _ in range(20000)]
print("IQ PGS004427 r",round(np.corrcoef(x,y)[0,1],3),"bootstrap 95%",np.round(np.quantile(b,[.025,.975]),3),"permutation p",(1+sum(v>=abs(np.corrcoef(x,y)[0,1]) for v in perm))/20001)
dif=[]
x2,_=r("PGS003510","iq",q)
for i in rng.integers(0,len(x),(5000,len(x))): dif.append(np.corrcoef(x[i],y[i])[0,1]-np.corrcoef(x2[i],y[i])[0,1])
print("difference PGS004427 - PGS003510 with IQ, 95%",np.round(np.quantile(dif,[.025,.975]),3))
for g in sorted(set(dd["chip"])):
    k=q&(dd["chip"]==g).to_numpy()
    if k.sum()>=8: print(g,k.sum(),"rho IQ",round(stats.spearmanr(Z["PGS004427"][ok][k],dd["iq"].to_numpy()[k])[0],2))
