import csv,json,statistics as st,math
from collections import defaultdict
out=[]; unscored=defaultdict(int)
for n in range(1,24):
    P={r["pgs_id"]:r for r in csv.DictReader(open(f"WORK_DIR/plink/plink_PGA{n}.csv"))}
    d=json.load(open(f"app_scores/PGA{n}.json"))
    for r in d:
        p=P.get(r["pgs_id"]); a=r.get("pct_EUR") if r.get("pct_EUR") is not None else None
        if r.get("percentile") is None or p is None or not p["pct_fixed"]: unscored[r["pgs_id"]]+=1; continue
        out.append(dict(person=f"PGA{n}",pgs_id=r["pgs_id"],panel=r["reference_panel_ancestry"],app=r["percentile"],plink2=round(float(p["pct_fixed"]),2),diff=round(r["percentile"]-float(p["pct_fixed"]),2),rows=int(p["rows"]),used=int(p["used"]),app_match=r["match_rate"],two=int(p["two_spellings"])))
print("results",len(out),"unscored",dict(unscored)); print("panels",{x:sum(o["panel"]==x for o in out) for x in {o["panel"] for o in out}})
w=csv.DictWriter(open("app_against_plink2.csv","w"),fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
def s(q): a=sorted(abs(o["diff"]) for o in q); return f"n {len(a)} median {st.median(a):.2f} within1 {sum(x<=1 for x in a)} ({sum(x<=1 for x in a)/len(a):.1%}) within5 {sum(x<=5 for x in a)} ({sum(x<=5 for x in a)/len(a):.1%}) max {a[-1]:.1f} mean signed {st.mean(o['diff'] for o in q):+.2f}"
print("all",s(out))
by=defaultdict(list); pe=defaultdict(list)
for o in out: by[o["pgs_id"]].append(o); pe[o["person"]].append(o)
for p in pe: print(p,s(pe[p]))
R=sorted(by.items(),key=lambda k:-st.median(abs(o["diff"]) for o in k[1])); print("models with median gap <=1:",sum(st.median(abs(o["diff"]) for o in v)<=1 for _,v in R),"of",len(R))
for i,v in R[:16]: print(i,s(v),"rows",v[0]["rows"],"used med",st.median(o["used"] for o in v),"match",round(st.median(o["app_match"] for o in v),3))
