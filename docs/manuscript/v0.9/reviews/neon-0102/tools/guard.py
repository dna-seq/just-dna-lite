import re, collections, sys
a = open('docs/manuscript/v0.9/paper1-just-dna-lite.md').read()
b = open(sys.argv[1]).read()
st = lambda t: re.sub(r'<!--.*?-->', '', t, flags=re.S)
a, b = st(a), st(b)
pats = [
    ('numbers', r'\d[\d,.]*\d|\d'),
    ('cites', r"[A-Z][A-Za-z'-]+(?: et al\.)?,? \d{4}[a-z]?"),
    ('urls', r'https?://[^\s)>\]]+'),
    ('code', r'`[^`]+`'),
    ('bold', r'\*\*[^*]+\*\*'),
]
for label, pat in pats:
    ca, cb = collections.Counter(re.findall(pat, a)), collections.Counter(re.findall(pat, b))
    print(label, 'removed', dict(ca - cb))
    print(label, 'added', dict(cb - ca))
print(len(a.split()), len(b.split()))
