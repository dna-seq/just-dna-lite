import re, sys
a = open('docs/manuscript/v0.9/paper1-just-dna-lite.md').read()
b = open(sys.argv[1]).read()
st = lambda t: re.sub(r'\s+', ' ', re.sub(r'<!--.*?-->', '', t, flags=re.S)).strip()


def seg(t, name):
    m = re.search(r'<!-- @rev %s rounds=\d+ by=[^ ]+ -->' % name, t)
    e = t.find('<!-- @/rev %s -->' % name, m.end())
    return st(t[m.end():e])


for n in sys.argv[2].split(','):
    x, y = seg(a, n), seg(b, n)
    print('==', n, len(x.split()), '->', len(y.split()))
    print('  old:', x[:90], '…', x[-90:])
    print('  new:', y[:90], '…', y[-90:])
oa = re.findall(r'<!-- @rev (\w+) ', a)
ob = re.findall(r'<!-- @rev (\w+) ', b)
print('marks', len(oa), len(ob), set(oa) ^ set(ob))
