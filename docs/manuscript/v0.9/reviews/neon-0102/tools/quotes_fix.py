"""Bring each `now` quote of the comment ledger that no longer matches in line with the rewritten paper."""
import re, sys, pathlib, yaml, difflib
root = pathlib.Path('docs/manuscript/v0.9')
text = "".join((root / n).read_text(encoding="utf-8") for n in ("paper1-just-dna-lite.md", "paper1-just-dna-lite-supplementary.md"))
text = re.sub(r"\s+", " ", re.sub(r"<!--.*?-->", "", text, flags=re.S))
YP = pathlib.Path('docs/manuscript/v0.8/comments.yaml')
raw = YP.read_text(encoding="utf-8")
data = yaml.safe_load(raw)
SENT = r'\S.*?(?:[.!?](?=\s+[A-Z*`(\[]|\s*$)|$)'
tsent = [(m.start(), m.end()) for m in re.finditer(SENT, text, flags=re.S)]
missing = []


def walk(node, cid=None):
    if isinstance(node, dict):
        cid = node.get("id", cid)
        for k, v in node.items():
            if k == "now" and isinstance(v, str) and v.strip():
                q = re.sub(r"\s+", " ", v.strip())
                if q not in text:
                    missing.append((cid, q))
            else:
                walk(v, cid)
    elif isinstance(node, list):
        for v in node:
            walk(v, cid)


walk(data)
apply = '--go' in sys.argv
done = 0
for cid, q in missing:
    K = 4
    qw = q.split()
    grams = {' '.join(qw[i:i + K]) for i in range(len(qw) - K + 1)}
    occ = sorted((m.start(), g) for g in grams for m in re.finditer(re.escape(g), text))
    L = int(1.5 * len(q)) + 150
    best = (0, 0, 0)
    for i, (pos, _) in enumerate(occ):
        inside = [(p2, g2) for p2, g2 in occ[i:] if p2 <= pos + L]
        n = len({g2 for _, g2 in inside})
        if n > best[0]:
            best = (n, pos, max(p2 + len(g2) for p2, g2 in inside))
    n, a, b = best
    g0 = a
    lo = n / max(1, len(grams))
    # widen to whole sentences
    a = max((x for x, y in tsent if x <= a), default=a)
    b = min((y for x, y in tsent if y >= b), default=b)
    new = text[a:b]
    idx = new.find(' '.join(qw[:2]))
    if 0 < idx <= g0 - a:
        new = new[idx:]
    ok = lo > 0.3 and 0.4 * len(q) < len(new) < 1.8 * len(q) + 150
    print('==', cid, 'ratio %.2f' % lo, 'OK' if ok else 'CHECK', len(q), len(new))
    print('  old:', q[:300])
    print('  new:', new[:300])
    if not (apply and ok):
        continue
    # find the scalar in the raw file, whatever its line wrapping and quoting
    pat = r'\s+'.join(re.escape(w).replace("'", "(?:'|'')").replace('"', '(?:"|\\\\")') for w in q.split())
    ms = list(re.finditer(pat, raw))
    if not ms:
        print('  RAW MATCHES 0 (already replaced with a twin?)'); continue
    m = ms[0]
    head = raw[raw.rfind('now:', 0, m.start()):m.start()]
    style = head[4:].strip()[:1]
    val = new
    if style == "'":
        val = val.replace("'", "''")
    elif style == '"':
        val = val.replace('\\', '\\\\').replace('"', '\\"')
    elif style in ('|', '>'):
        pass
    else:
        if re.search(r': | #|^[\[\]{}&*!|>\'"%@`-]', val):
            if head.strip() != 'now:':
                print('  PLAIN SCALAR UNSAFE'); continue
            val = "'" + val.replace("'", "''") + "'"
    raw = raw[:m.start()] + val + raw[m.end():]
    done += 1
if apply:
    yaml.safe_load(raw)
    YP.write_text(raw, encoding="utf-8")
print('missing', len(missing), 'fixed', done)
if apply: print('note: a quote held twice is fixed one copy per pass; run again')
