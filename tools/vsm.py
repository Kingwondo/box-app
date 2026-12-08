"""임시 (12/9): 거래량 급등 — 흐름(추세) 방향 vs 반대(역추세) 방향, 15·30·60분, 1분봉 실측."""
import sys, os, bisect, calendar
sys.path.insert(0, os.path.join(os.getcwd(), 'tools'))
import calib as C
START = calendar.timegm((2024, 1, 1, 0, 0, 0)) * 1000
SPLIT = calendar.timegm((2026, 9, 1, 0, 0, 0)) * 1000
TFM = {'15m': 15, '30m': 30, '1h': 60}
EXITS = [(2.0, 5.0), (1.0, 2.0), (0.5, 0.5)]
FEE, LEV = 0.08, 50

def walk(M, t0, t_end, up, e, tp, sl):
    T, H, L = M; k = bisect.bisect_left(T, t0)
    while k < len(T) and T[k] < t_end:
        if (L[k] <= sl) if up else (H[k] >= sl): return -1
        if (H[k] >= tp) if up else (L[k] <= tp): return 1
        k += 1
    k = min(k, len(T)) - 1
    return (H[k] + L[k]) / 2.0   # 결판 안 나면 기간 끝 가격으로 정리 (빼지 않음)

def main():
    data = {tf: C.vision(tf, int((calendar.timegm((2026, 12, 9, 0, 0, 0)) * 1000 - START) / (m * 60000)) + 100) for tf, m in TFM.items()}
    M = C.load_1m(START)
    print('1분봉 %d' % len(M[0]))
    for tf, m in TFM.items():
        cs = data[tf]; step = m * 60000
        for vmin in (2.0, 3.0):
            res = {}
            for i in range(21, len(cs) - 1):
                if cs[i]['t'] < START: continue
                av = sum(cs[k]['v'] for k in range(i - 20, i)) / 20.0
                if av <= 0 or cs[i]['v'] < av * vmin: continue
                flow = 1 if cs[i]['c'] >= cs[i - 20]['c'] else -1
                body = 1 if cs[i]['c'] >= cs[i]['o'] else -1
                e = cs[i]['c']; t0 = cs[i]['t'] + step
                for dn, g in (('흐름(추세)', flow), ('흐름 반대(역추세)', -flow), ('봉 방향', body), ('봉 반대', -body)):
                    for x, (tp, sl) in enumerate(EXITS):
                        up = g > 0
                        r = walk(M, t0, t0 + step * 60, up, e, e * (1 + g * tp / 100), e * (1 - g * sl / 100))
                        k = (dn, x, 'new' if cs[i]['t'] >= SPLIT else 'old')
                        if r in (1, -1): pnl = (tp - FEE) if r == 1 else -(sl + FEE)
                        else: pnl = g * (r - e) / e * 100 - FEE
                        res.setdefault(k, []).append((r if r in (1, -1) else 0, pnl))
            print('\n=== %s 거래량 %.0f배 이상' % (tf, vmin))
            for dn in ('흐름(추세)', '흐름 반대(역추세)', '봉 방향', '봉 반대'):
                for x, (tp, sl) in enumerate(EXITS):
                    out = []
                    for per in ('old', 'new'):
                        rs = res.get((dn, x, per), [])
                        n = len(rs); w = sum(1 for a, b in rs if a == 1); op = sum(1 for a, b in rs if a == 0)
                        out.append('—' if not n else '%+.1f%% 익절%.0f%% 미결%.0f%% %d건' % (sum(b for a, b in rs) / n * LEV, w / n * 100, op / n * 100, n))
                    print('  %s 익절%.1f/손절%.1f: 2024-01~2026-08 %s | 2026-09~ %s' % (dn, tp, sl, out[0], out[1]))
            sys.stdout.flush()

if __name__ == '__main__':
    main()
