import re, sys, difflib
a = open('docs/manuscript/v0.9/paper1-just-dna-lite.md').read()
b = open(sys.argv[1]).read()
only = set(sys.argv[2].split(',')) if len(sys.argv) > 2 else None
OPEN = r'<!-- @rev (\w+) rounds=\d+ by=[^ ]+ -->'
st = lambda t: re.sub(r'<!--.*?-->', '', t, flags=re.S)


def seg(t, name):
    m = re.search(r'<!-- @rev %s rounds=\d+ by=[^ ]+ -->' % name, t)
    e = t.find('<!-- @/rev %s -->' % name, m.end())
    return st(t[m.end():e])


names = []
for m in re.finditer(OPEN, a):
    names.append(m.group(1))
for n in names:
    if only and n not in only:
        continue
    if not re.search(r"<!-- @rev %s rounds" % n, b):
        print("=== %s MARK LOST" % n); continue
    x, y = seg(a, n).split(), seg(b, n).split()
    if x == y:
        continue
    sm = difflib.SequenceMatcher(None, x, y, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            continue
        ctx = ' '.join(x[max(0, i1 - 6):i1])
        out.append('…%s [-%s-]{+%s+} %s…' % (ctx, ' '.join(x[i1:i2]), ' '.join(y[j1:j2]), ' '.join(x[i2:i2 + 4])))
    print('=== %s (%d hunks)' % (n, len(out)))
    for o in out:
        print('  ' + o)
