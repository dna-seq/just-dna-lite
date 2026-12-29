# /// script
# requires-python = ">=3.12"
# dependencies = ["cairosvg>=2.8", "fonttools>=4.60", "typer>=0.15"]
# ///
"""Draw the paper's graphical abstract.

    uv run --script docs/manuscript/v0.8/figures/graphical_abstract.py [OUT.svg]

Text is set in Inter 4.1 and written as outlines, with the drawing class of scripts/manuscript_system_figure.py,
so the SVG looks the same in every viewer. The pictures are schematic: they show no one's data. The counts on it
(35 modules in the registry, 19 installed by default, 16 further model outputs) are those of 25 December 2026.
"""
import sys, math
from pathlib import Path
import cairosvg
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "scripts"))
from manuscript_system_figure import Drawing, load_fonts  # noqa: E402
W, H = 1400, 850
INK, MUTED, LINE = "#1B2733", "#52616E", "#8795A1"
PIPE, FILE, MOD, SCORE, ANC, MODEL, OUT, RUN = "#3B5BA9", "#0B7A75", "#6A4C93", "#1F6FB2", "#B3541E", "#A3245B", "#2F6B3A", "#555E68"
TINT = {PIPE:"#EAF0FB", FILE:"#E6F3F2", MOD:"#F3EFF8", SCORE:"#E9F1F9", ANC:"#FBEFE7", MODEL:"#FAEAF1", OUT:"#EBF4EC", RUN:"#EEF0F2"}
D = Drawing(load_fonts(Path.home() / ".cache" / "just-dna-lite" / "fonts"))
P = D.parts
def a(s): P.append(s)
def text(x,y,s,size=15,fill=INK,w="400",anchor="start",italic=False):
    D.text(x, y, s, size, {"400": "r", "700": "b"}[w], fill, {"start": "l", "middle": "m", "end": "r"}[anchor])
def lines(x,y,ls,size=13,fill=MUTED,anchor="start",gap=None,w="400"):
    gap = gap or size*1.3
    for i,l in enumerate(ls): text(x,y+i*gap,l,size,fill,w,anchor)
def panel(x,y,w,h,c,r=14,dash=False):
    d=' stroke-dasharray="7 5"' if dash else ''
    a(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{TINT[c]}" stroke="{c}" stroke-width="1.6"{d}/>')
def arrow(d,c=LINE,dash=False,wd=2.2):
    ds=' stroke-dasharray="6 5"' if dash else ''
    a(f'<path d="{d}" fill="none" stroke="{c}" stroke-width="{wd}"{ds} marker-end="url(#m{c[1:]})" stroke-linecap="round"/>')
def hexagon(cx,cy,r,c,fill=None):
    pts=" ".join(f"{cx+r*math.cos(math.radians(60*i+30)):.1f},{cy+r*math.sin(math.radians(60*i+30)):.1f}" for i in range(6))
    a(f'<polygon points="{pts}" fill="{fill or "#fff"}" stroke="{c}" stroke-width="1.8"/>')
def cylinder(x,y,w,h,c):
    a(f'<path d="M{x},{y+8} v{h-16} a{w/2},8 0 0 0 {w},0 v{-(h-16)}" fill="#fff" stroke="{c}" stroke-width="1.8"/>')
    a(f'<ellipse cx="{x+w/2}" cy="{y+8}" rx="{w/2}" ry="8" fill="{TINT[c]}" stroke="{c}" stroke-width="1.8"/>')
def doc(x,y,w,h,c,label=None,fold=10):
    a(f'<path d="M{x},{y} h{w-fold} l{fold},{fold} v{h-fold} h{-w} z" fill="#fff" stroke="{c}" stroke-width="1.8" stroke-linejoin="round"/>')
    a(f'<path d="M{x+w-fold},{y} v{fold} h{fold}" fill="none" stroke="{c}" stroke-width="1.4"/>')
    if label: text(x+w/2,y+h/2+5,label,12,c,"700","middle")
def person(cx,cy,s,c):
    a(f'<circle cx="{cx}" cy="{cy}" r="{6*s}" fill="{c}"/><path d="M{cx-10*s},{cy+26*s} q0,-18 {10*s},-18 q{10*s},0 {10*s},18 z" fill="{c}"/>')
def animal(cx,cy,c,kind):
    # body, head, ears, tail: simple pictograms
    if kind=="dog":
        a(f'<ellipse cx="{cx}" cy="{cy}" rx="15" ry="8" fill="{c}"/><circle cx="{cx+16}" cy="{cy-8}" r="7" fill="{c}"/><path d="M{cx+12},{cy-13} l-5,8 l8,-2 z" fill="{c}"/><path d="M{cx+21},{cy-7} l8,2 l-7,4 z" fill="{c}"/><path d="M{cx-14},{cy-3} q-8,-10 -2,-14" stroke="{c}" stroke-width="3" fill="none" stroke-linecap="round"/><path d="M{cx-9},{cy+5} v10 M{cx+9},{cy+5} v10" stroke="{c}" stroke-width="3.4" stroke-linecap="round"/>')
    if kind=="cat":
        a(f'<ellipse cx="{cx}" cy="{cy+2}" rx="12" ry="9" fill="{c}"/><circle cx="{cx+12}" cy="{cy-9}" r="7" fill="{c}"/><path d="M{cx+6},{cy-13} l1,-9 l6,6 z M{cx+13},{cy-16} l6,-6 l1,9 z" fill="{c}"/><path d="M{cx-11},{cy+4} q-12,2 -9,-14" stroke="{c}" stroke-width="3" fill="none" stroke-linecap="round"/><path d="M{cx-6},{cy+8} v8 M{cx+7},{cy+8} v8" stroke="{c}" stroke-width="3.2" stroke-linecap="round"/>')
    if kind=="mouse":
        a(f'<ellipse cx="{cx}" cy="{cy+4}" rx="13" ry="8" fill="{c}"/><path d="M{cx+8},{cy+1} l14,5 l-12,5 z" fill="{c}"/><circle cx="{cx+7}" cy="{cy-5}" r="5.5" fill="{c}"/><path d="M{cx-12},{cy+6} q-14,4 -16,-8" stroke="{c}" stroke-width="2" fill="none" stroke-linecap="round"/>')
def helix(x,y,w,h,c):
    n=24; up=[];dn=[]
    for i in range(n+1):
        t=i/n; xx=x+w*t; up.append(f"{xx:.1f},{y+h/2+h/2*math.sin(t*4*math.pi):.1f}"); dn.append(f"{xx:.1f},{y+h/2-h/2*math.sin(t*4*math.pi):.1f}")
    for i in range(1,n,2):
        t=i/n; xx=x+w*t; s=h/2*math.sin(t*4*math.pi)
        a(f'<line x1="{xx:.1f}" y1="{y+h/2+s:.1f}" x2="{xx:.1f}" y2="{y+h/2-s:.1f}" stroke="{c}" stroke-width="1.2" opacity=".6"/>')
    a(f'<polyline points="{" ".join(up)}" fill="none" stroke="{c}" stroke-width="2.4"/><polyline points="{" ".join(dn)}" fill="none" stroke="{c}" stroke-width="2.4"/>')
def bell(x,y,w,h,c):
    pts=[f"{x+w*i/40:.1f},{y+h-h*math.exp(-((i/40-.5)/.17)**2/2):.1f}" for i in range(41)]
    a(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{c}" stroke-width="2.2"/><line x1="{x}" y1="{y+h}" x2="{x+w}" y2="{y+h}" stroke="{c}" stroke-width="1.4"/>')
    a(f'<line x1="{x+w*.68}" y1="{y+h}" x2="{x+w*.68}" y2="{y+h*.25}" stroke="{c}" stroke-width="2" stroke-dasharray="3 3"/><circle cx="{x+w*.68}" cy="{y+h*.25}" r="4" fill="{c}"/>')
def globe(cx,cy,r,c):
    a(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#fff" stroke="{c}" stroke-width="2"/><ellipse cx="{cx}" cy="{cy}" rx="{r*.45}" ry="{r}" fill="none" stroke="{c}" stroke-width="1.3"/><line x1="{cx-r}" y1="{cy}" x2="{cx+r}" y2="{cy}" stroke="{c}" stroke-width="1.3"/><path d="M{cx-r*.86},{cy-r*.5} h{r*1.72} M{cx-r*.86},{cy+r*.5} h{r*1.72}" stroke="{c}" stroke-width="1.1"/>')
def net(x,y,c):
    L=[[(0,8),(0,30),(0,52)],[(34,0),(34,20),(34,40),(34,60)],[(68,8),(68,30),(68,52)]]
    for A,B in zip(L,L[1:]):
        for p in A:
            for q in B: a(f'<line x1="{x+p[0]}" y1="{y+p[1]}" x2="{x+q[0]}" y2="{y+q[1]}" stroke="{c}" stroke-width=".8" opacity=".55"/>')
    for l in L:
        for p in l: a(f'<circle cx="{x+p[0]}" cy="{y+p[1]}" r="5" fill="#fff" stroke="{c}" stroke-width="1.8"/>')
def track(x,y,w,c,seed):
    import random; r=random.Random(seed); pts=[]
    for i in range(30):
        v=max(0,r.gauss(0,1))*4+(14 if i in (8,9,20) else 0); pts.append(f"{x+w*i/29:.1f},{y-v:.1f}")
    a(f'<polyline points="{x},{y} {" ".join(pts)} {x+w},{y}" fill="{c}" opacity=".75"/>')

a(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#fff"/><defs>')
for c in [LINE,PIPE,FILE,MOD,SCORE,ANC,MODEL,OUT,RUN]:
    a(f'<marker id="m{c[1:]}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{c}"/></marker>')
a('</defs>')
text(30,40,"Just-DNA-Seq: from sequencing reads to a report you can trace to its sources",23,INK,"700")
text(30,64,"Dashed: exists, not connected to the application yet.",13,MUTED)

arrow("M592,328 C592,640 560,772 684,772",PIPE,dash=True)
# 1 samples
text(30,118,"1  Who is sequenced",15,INK,"700")
person(52,138,1.1,FILE); animal(108,156,FILE,"dog"); animal(168,156,FILE,"cat"); animal(222,156,FILE,"mouse")
lines(30,196,["human · dog · cat · mouse"],12.5)
helix(30,222,200,30,FILE)
for i,(lab) in enumerate(["FASTQ","BAM","CRAM"]): doc(34+i*66,276,54,44,FILE,lab)
lines(30,342,["raw reads: short reads,","nanopore or PacBio HiFi"],12.5)
text(30,410,"or start from a VCF",15,INK,"700"); text(30,430,"you already have",15,INK,"700")
lines(30,452,["from a sequencing provider or a","public repository: whole genome","or exome; GRCh37 is lifted."],12.5)
lines(30,512,["A 23andMe or AncestryDNA","download is read too, as a chip."],12)
arrow("M196,424 H366",FILE)

# 2 pipelines
panel(280,96,250,300,PIPE)
text(296,122,"2  just-pipelines",15,PIPE,"700"); lines(296,141,["reads to result files, in containers"],12)
rows=[("rna","counts, coverage tracks",180),("methylation","methylation per CpG",232),("chromatin","peaks, coverage tracks",284),("dna","variants, structural, mtDNA",336)]
for n,d,y in rows:
    a(f'<rect x="296" y="{y-22}" width="218" height="42" rx="21" fill="#fff" stroke="{PIPE}" stroke-width="1.4"/>')
    text(310,y-4,n,13,PIPE,"700"); text(310,y+12,d,11.5,MUTED)
    arrow(f"M236,298 C262,298 262,{y} 292,{y}",FILE,wd=1.8)
doc(372,410,70,50,FILE,"VCF"); arrow("M405,358 V404",PIPE)
lines(452,432,["one VCF,","either way"],11.5,FILE,w="700")
for i,y in enumerate([180,232,284]): track(560,y+12,64,PIPE,i+3); arrow(f"M514,{y} H554",PIPE)
text(592,318,"tracks",12,PIPE,"700","middle")

# top: module making
text(690,96,"A  Evidence becomes installable modules",15,MOD,"700")
a(f'<path d="M700,116 h36 v44 h-36 z M736,116 h36 v44 h-36 z" fill="#fff" stroke="{MOD}" stroke-width="1.8"/><path d="M708,128 h20 M708,138 h20 M744,128 h20 M744,138 h20" stroke="{MOD}" stroke-width="1.2"/>')
lines(736,178,["published","studies"],12,MUTED,"middle")
a(f'<path d="M830,110 l44,0 l14,28 l-14,28 l-44,0 l-14,-28 z" fill="#fff" stroke="{MOD}" stroke-width="1.8"/>'); lines(852,134,["author +","AI draft"],11.5,MOD,"middle",w="700")
lines(852,184,["just-module-creator"],12,MUTED,"middle")
a(f'<path d="M940,138 l36,-30 l36,30 l-36,30 z" fill="#fff" stroke="{MOD}" stroke-width="1.8"/>'); text(976,143,"check",12,MOD,"700","middle")
lines(976,184,["enricher +","compiler"],12,MUTED,"middle")
cylinder(1066,106,96,66,MOD); lines(1114,140,["registry"],12.5,MOD,"middle",w="700"); lines(1114,157,["35 modules"],11.5,MUTED,"middle")
lines(1176,128,["fixed versions,","each with","a digest"],11.5,MUTED)
arrow("M776,138 H812",MOD); arrow("M890,138 H936",MOD); arrow("M1014,138 H1062",MOD)
cylinder(1270,106,100,66,SCORE); lines(1320,140,["PGS Catalog"],12,SCORE,"middle",w="700"); lines(1320,157,["published scores"],11,MUTED,"middle")

# 3 app
panel(690,236,470,420,FILE)
text(706,262,"3  Just-DNA-Lite, on your own computer",15,FILE,"700")
a(f'<rect x="706" y="284" width="150" height="60" rx="8" fill="#fff" stroke="{FILE}" stroke-width="1.6"/>'); lines(781,308,["read the file:","build, species, quality"],12,INK,"middle")
a('<path d="M536,446 C620,446 620,314 702,314" fill="none" stroke="#fff" stroke-width="9"/>'); arrow("M536,446 C620,446 620,314 702,314",FILE)
for cx,cy in [(1076,312),(1106,328),(1136,312)]: hexagon(cx,cy,17,MOD,TINT[MOD])
lines(872,300,["annotation modules,","19 installed by default"],12,INK)
arrow("M856,330 H1052",FILE)
arrow("M1114,180 V288",MOD)
globe(745,416,22,ANC); lines(706,462,["ancestry: picks the","reference population"],12,INK)
arrow("M745,344 V390",FILE)
bell(1040,400,80,42,SCORE); text(1150,464,"polygenic scores (just-prs)",12,INK,anchor="end")
arrow("M800,344 C800,392 960,376 1036,414",FILE)
arrow("M770,418 C860,440 960,440 1034,430",ANC,wd=1.6)
arrow("M1300,180 C1300,330 1210,404 1126,416",SCORE)
net(850,496,MODEL); lines(935,518,["variant-effect model","KronGenome: splice, DNase"],12,INK)
arrow("M840,344 C840,400 884,440 884,490",FILE)
lines(940,584,["Human files get every analysis.","Dog, cat, cow, horse and mouse","files are read on their own","assembly; no modules for them","are published yet."],11,MUTED,gap=14)

# KronGenome unused
panel(690,690,470,140,MODEL,dash=True)
text(706,714,"KronGenome can also predict (not used in the app yet)",13.5,MODEL,"700")
for i,l in enumerate(["RNA","ChIP","ATAC","CAGE","eCLIP","methylation","TSS","genes"]):
    x=706+(i%4)*112; y=730+(i//4)*38
    a(f'<rect x="{x}" y="{y}" width="100" height="28" rx="14" fill="#fff" stroke="{MODEL}" stroke-width="1.2" stroke-dasharray="4 3"/>'); text(x+50,y+19,l,12,MODEL,"400","middle")
lines(706,822,["16 further outputs of the model; splice and DNase are the two in use"],11.5,MUTED)
arrow("M884,562 V684",MODEL,dash=True)
lines(300,746,["measured tracks of the kinds KronGenome","predicts: for training it, being built"],11.5,PIPE)

# outputs
text(1230,384,"4  What you get",15,OUT,"700")
doc(1230,404,70,88,OUT)
for k in range(4): a(f'<line x1="1240" y1="{424+k*14}" x2="{1288-(k%2)*14}" y2="{424+k*14}" stroke="{OUT}" stroke-width="2"/>')
lines(1312,428,["report: each","result links","to its studies"],12,INK)
doc(1230,522,48,62,OUT); doc(1258,534,48,62,OUT); lines(1318,546,["cohort:","people side","by side"],12,INK)
a(f'<rect x="1230" y="622" width="78" height="56" fill="#fff" stroke="{OUT}" stroke-width="1.8"/><path d="M1230,640 h78 M1230,659 h78 M1256,622 v56 M1282,622 v56" stroke="{OUT}" stroke-width="1.2"/>'); lines(1320,644,["annotated","tables"],12,INK)
arrow("M1160,452 H1224",OUT); arrow("M1160,560 H1224",OUT); arrow("M1160,640 C1190,640 1196,650 1224,650",OUT)

# ways to run
panel(280,500,250,216,RUN)
text(296,526,"Three ways to run it",15,RUN,"700")
a(f'<rect x="300" y="546" width="46" height="32" rx="3" fill="#fff" stroke="{RUN}" stroke-width="1.8"/><path d="M300,554 h46" stroke="{RUN}" stroke-width="1.4"/>'); text(360,567,"web interface",13,INK)
a(f'<rect x="300" y="600" width="46" height="32" rx="3" fill="{INK}"/><path d="M308,610 l7,6 l-7,6 M320,623 h12" stroke="#fff" stroke-width="2" fill="none"/>'); text(360,621,"command line",13,INK)
a(f'<path d="M302,656 h42 v24 h-22 l-10,10 v-10 h-10 z" fill="#fff" stroke="{RUN}" stroke-width="1.8" stroke-linejoin="round"/><circle cx="314" cy="668" r="2.4" fill="{RUN}"/><circle cx="323" cy="668" r="2.4" fill="{RUN}"/><circle cx="332" cy="668" r="2.4" fill="{RUN}"/>'); text(360,675,"AI assistant (MCP)",13,INK)
a('<path d="M560,608 H640" fill="none" stroke="#fff" stroke-width="9"/>'); arrow("M530,608 H686",RUN)
a('</svg>')
out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("graphical-abstract.svg")
out.write_text("\n".join(P))
cairosvg.svg2png(bytestring="\n".join(P).encode(), write_to=str(out.with_suffix(".png")), scale=2)
print(f"wrote {out} and its PNG; smallest text {D.smallest} px")
