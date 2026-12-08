import sys, os, json
sys.path.insert(0, os.path.join(os.getcwd(), 'tools'))
import calib as C
cfg = json.load(open('calib.json'))['tf']
HRS = {'1h': 1, '4h': 4, '1d': 24}
for tf in ('1h', '4h', '1d'):
    cs, src = C.fetch(tf); S = C.Series(cs)
    rev = C.range_events(cs, S); row = cfg[tf]['range']
    g_res = {'win': [], 'stop': [], 'open': []}
    for e in rev:
        g = 1 if e['up'] else -1
        base, W = e['base'], e['W']; entry = base + g * C.ENTRY * W
        sl = base - g * row['sl'] * W
        if row.get('scap'): sl = entry - g * min(abs(entry - sl), row['scap'] * entry)
        t = entry + g * min(abs(base + g * C.T1 * W - entry), C.TCAP * entry)
        res, k, worst = 'open', None, 0.0
        for j in range(e['i'], min(e['i'] + C.AHEAD + 1, len(cs))):
            q = cs[j]
            adv = ((q['l'] - entry) / entry * 100) if e['up'] else ((entry - q['h']) / entry * 100)
            worst = min(worst, adv)
            if e['up']:
                if q['l'] <= sl: res, k = 'stop', j; break
                if q['h'] >= t: res, k = 'win', j; break
            else:
                if q['h'] >= sl: res, k = 'stop', j; break
                if q['l'] <= t: res, k = 'win', j; break
        g_res[res].append(((k - e['i']) if k is not None else C.AHEAD, worst))
    tot = sum(len(v) for v in g_res.values())
    def med(a): a = sorted(a); return a[len(a)//2] if a else 0
    print('=== %s 역추세 (손절 %s, 상한 %s) 전체 %d건' % (tf, row['sl'], row.get('scap'), tot))
    for r, v in g_res.items():
        if not v: print('  %s 0건' % r); continue
        print('  %s %d건 (%.0f%%) · 보유 중앙 %.0f시간 · 최대 %.0f시간 · 진입 후 가장 불리했던 폭 중앙 %.2f%% (50배 원금 %.0f%%)' % (
            r, len(v), len(v) / tot * 100, med([x[0] for x in v]) * HRS[tf], max(x[0] for x in v) * HRS[tf],
            med([x[1] for x in v]), med([x[1] for x in v]) * 50))
