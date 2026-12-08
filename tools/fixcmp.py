import json, sys
old = json.load(open('calib.json'))['tf']; new = json.load(open(sys.argv[1]))['tf']
K = ('sl', 'vol', 'scap', 'roi', 'wr', 'n', 'mdd')
for t in new:
    for m in ('range', 'brk', 'scR', 'scB'):
        o, n = old.get(t, {}).get(m), new[t].get(m)
        f = lambda r: 'None' if not r else ' '.join('%s=%s' % (k, r.get(k)) for k in K if k in r)
        print('%-4s %-5s | 예전 %s\n           | 바로잡음 %s' % (t, m, f(o), f(n)))
