import re, json, sys, pathlib, difflib
R=pathlib.Path('docs/manuscript/v0.9/reviews/neon-0102/rewrites.md').read_text()
MP=pathlib.Path('docs/manuscript/v0.9/paper1-just-dna-lite.md'); M=MP.read_text()
skip=set(sys.argv[2].split(',')) if len(sys.argv)>2 else set()
pieces=re.split(r'(?m)^### ', R); secs=[]
for p in pieces[1:]:
    if p.startswith('**') and secs: secs[-1]+='### '+p
    else: secs.append(p)
props={}
for s in secs:
    head,_,body=s.partition('\n')
    m=re.match(r'`@rev (\w+)`.*?— (.*)$', head)
    if not m or 'KEEP' in m.group(2): continue
    body=re.split(r'(?m)^(?:---\s*$|## )', body)[0]
    lines=body.split('\n'); i=0
    while i<len(lines) and (lines[i].startswith('- ') or lines[i].startswith('  ')): i+=1
    props[m.group(1)]='\n'.join(lines[i:]).strip('\n')
OPEN=r'<!-- @rev (\w+) rounds=(\d+) by=([^ ]+) -->'
def sents(t):
    return [(m.start(),m.end()) for m in re.finditer(r'\S.*?(?:[.!?:](?=\s|$)|$)', t, flags=re.S)]
log=[]
for name,new in props.items():
    if name in skip: log.append((name,'SKIPPED')); continue
    m=re.search(r'<!-- @rev %s rounds=(\d+) by=([^ ]+) -->'%name, M)
    e=M.find('<!-- @/rev %s -->'%name, m.end())
    old=M[m.end():e]
    lead=re.match(r'\s*',old).group(0); trail=re.search(r'\s*$',old).group(0)
    # inner segments (top-level inside this one only; nested deeper handled by recursion order: innermost text wrap)
    inners=[(im.group(0), im.group(1), old[im.end():old.find('<!-- @/rev %s -->'%im.group(1), im.end())]) for im in re.finditer(OPEN, old)]
    clean=lambda t: re.sub(r'<!--.*?-->','',t,flags=re.S)
    if clean(old).split()==new.split(): log.append((name,'identical')); continue
    body=new; notes=[]
    # wrap from longest inner to shortest so nesting stays valid: process outer inners first
    spans=[]
    for tag,iname,itext in inners:
        it=clean(itext).strip()
        if not it: notes.append(iname+':empty'); continue
        pos=body.find(it)
        if pos>=0: spans.append((pos,pos+len(it),tag,iname,'exact')); continue
        bs=sents(body); best=[]
        for a,b in sents(it):
            q=it[a:b]; sc=[(difflib.SequenceMatcher(None,q,body[x:y]).ratio(),x,y) for x,y in bs]
            r,x,y=max(sc)
            if r>0.55: best.append((x,y,r))
        if not best: notes.append(iname+':LOST'); continue
        spans.append((min(x for x,_,_ in best), max(y for _,y,_ in best), tag, iname, 'fuzzy%.2f'%min(r for *_,r in best)))
    # insert marks: sort by start desc; for nesting, closing tags of inner before outer
    ins=[]
    for a,b,tag,iname,how in spans:
        ins.append((a,1,-(b-a),tag)); ins.append((b,0,(b-a),'<!-- @/rev %s -->'%iname)); notes.append(iname+':'+how)
    for pos,_,_,txt in sorted(ins, key=lambda t:(t[0],t[1],t[2]), reverse=True):
        body=body[:pos]+txt+body[pos:]
    by=m.group(2)+',neon:2027-01-02,claude:2027-01-02'
    M=M[:m.start()]+'<!-- @rev %s rounds=%d by=%s -->'%(name,int(m.group(1))+1,by)+lead+body+trail+M[e:]
    log.append((name,'applied',' '.join(notes)))
pathlib.Path(sys.argv[1]).write_text(M)
for l in log: print(*l)
