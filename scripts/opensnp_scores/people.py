"""Distinct openSNP people with a numeric IQ or a stated education, and the genotype files they have."""
import csv,sys,re,collections,json,os
csv.field_size_limit(10**9)
B=os.environ["OPENSNP_DUMP"].rstrip("/")+"/"; G=B+"genotypes/opensnp_datadump.20250407/"
r=csv.reader(open(B+"phenotypes_202504070100.csv",encoding="utf-8",errors="replace"),delimiter=";"); h=next(r)
ix={c:i for i,c in enumerate(h)}
IQ=[c for c in h if c=="IQ" or c.startswith("IQ score")]
def iq(t):
    m=re.fullmatch(r"\s*(\d{2,3})(?:\s*(?:wais|sb|sd|\().*)?\s*",t,re.I); return int(m[1]) if m and 60<=int(m[1])<=200 else None
def edu(t):
    s=t.lower()
    for v,p in ((21,r"ph\.?d|doctor|\bmd\b|\bjd\b|dphil"),(18,r"\bma\b|\bms\b|master|msc|mba|graduate|\bm\.s"),(16,r"bachelor|\bba\b|\bbs\b|\bbsc\b"),(14,r"some (college|university)|associate|still in college|\ba\.s"),(12,r"high ?school|\bged\b|vocational")):
        if re.search(p,s): return v
P=collections.defaultdict(lambda:dict(files=[],iq=[],edu=[],raw=[],birth="",sex=""))
for x in r:
    p=P[x[0]]; p["files"].append(x[1]); p["birth"]=x[2]; p["sex"]=x[3]
    for c in IQ:
        v=iq(x[ix[c]]); 
        if v: p["iq"].append(v)
        elif x[ix[c]].strip() not in("","-"): p["raw"].append(x[ix[c]])
    for c in ("Academic degree","Highest Education"):
        v=edu(x[ix[c]])
        if v: p["edu"].append(v)
        elif x[ix[c]].strip() not in("","-"): p["raw"].append(x[ix[c]])
files=set(os.listdir(G)); out={}
for u,p in P.items():
    if not(p["iq"] or p["edu"]): continue
    have=[f for f in p["files"] if f in files] or [f for f in files if f.startswith(f"user{u}_")]
    out[u]=dict(iq=sorted(set(p["iq"])),edu=sorted(set(p["edu"])),sex=p["sex"],birth=p["birth"],files=sorted(set(have)))
json.dump(out,open(os.environ["OPENSNP_RUN"]+"/people.json","w"),indent=1)
n=[o for o in out.values() if o["files"]]
print("all users",len(P),"with answer",len(out),"with file",len(n),"IQ",sum(bool(o["iq"]) for o in n),"edu",sum(bool(o["edu"]) for o in n),"both",sum(bool(o["iq"] and o["edu"]) for o in n))
print("conflicting IQ",sum(len(o["iq"])>1 for o in n),"conflicting edu",sum(len(o["edu"])>1 for o in n))
print("IQ values",sorted(collections.Counter(max(o["iq"]) for o in n if o["iq"]).items()))
print("edu",sorted(collections.Counter(max(o["edu"]) for o in n if o["edu"]).items()))
print("vendors",collections.Counter(re.split(r"[._]",f)[-2] if "." in f else f for o in n for f in o["files"]).most_common(12))
print("unread answers",collections.Counter(a for p in P.values() for a in p["raw"]).most_common(45))
i=h.index("Height"); H={}
for x in csv.reader(open(B+"phenotypes_202504070100.csv",encoding="utf-8",errors="replace"),delimiter=";"):
    if x[0] in out and x[i].strip() not in("","-"): H[x[0]]=x[i]
json.dump(H,open(os.environ["OPENSNP_RUN"]+"/height_raw.json","w"))
