"""임시 (12/9): 횡보면 박스 상단 숏·하단 롱 단타, 짧은 지표로 확인 — 1분봉 실측.
고르기 구간 2025-06-01 ~ 2026-08-31, 확인 구간 2026-09-01 ~ 지금 (따로 보고)."""
import sys, os, bisect, calendar
sys.path.insert(0, os.path.join(os.getcwd(), 'tools'))
import calib as C

C.AHEAD = 60
SPLIT = calendar.timegm((2026, 9, 1, 0, 0, 0)) * 1000
START = calendar.timegm((2025, 6, 1, 0, 0, 0)) * 1000
LAST30 = calendar.timegm((2026, 11, 8, 0, 0, 0)) * 1000
TFM = {'3m': 3, '5m': 5, '15m': 15}
EXITS = [(0.32, 0.32), (0.3, 0.6), (0.5, 0.5), (0.4, 0.8), (0.25, 0.5)]
FEE = C.FEE

def adx(cs, n=14):
    out = [None] * len(cs); tr = pdm = ndm = 0.0; a = None
    for i in range(1, len(cs)):
        h, l, pc = cs[i]['h'], cs[i]['l'], cs[i - 1]['c']
        t = max(h - l, abs(h - pc), abs(l - pc))
        up, dn = h - cs[i - 1]['h'], cs[i - 1]['l'] - l
        p = up if (up > dn and up > 0) else 0.0; m = dn if (dn > up and dn > 0) else 0.0
        if i <= n:
            tr += t; pdm += p; ndm += m
            continue
        tr = tr - tr / n + t; pdm = pdm - pdm / n + p; ndm = ndm - ndm / n + m
        pdi = 100 * pdm / tr if tr else 0; ndi = 100 * ndm / tr if tr else 0
        dx = 100 * abs(pdi - ndi) / (pdi + ndi) if (pdi + ndi) else 0
        a = dx if a is None else (a * (n - 1) + dx) / n
        out[i] = a
    return out

def rsi(cs, n=14):
    out = [None] * len(cs); g = l = 0.0
    for i in range(1, len(cs)):
        d = cs[i]['c'] - cs[i - 1]['c']
        if i <= n:
            g += max(d, 0) / n; l += max(-d, 0) / n
            continue
        g = (g * (n - 1) + max(d, 0)) / n; l = (l * (n - 1) + max(-d, 0)) / n
        out[i] = 100 - 100 / (1 + g / l) if l else 100
    return out

def ema(cs, n):
    k = 2 / (n + 1.0); e = None; out = []
    for c in cs:
        e = c['c'] if e is None else e + k * (c['c'] - e); out.append(e)
    return out

def bbw(cs, n=20):
    out = [None] * len(cs); import math
    for i in range(n - 1, len(cs)):
        xs = [cs[k]['c'] for k in range(i - n + 1, i + 1)]; m = sum(xs) / n
        sd = math.sqrt(sum((x - m) ** 2 for x in xs) / n); out[i] = 4 * sd / m * 100
    return out

def walk1m(M, t0, t_end, up, entry, tp, sl):
    T, H, L = M; k = bisect.bisect_left(T, t0); filled = False
    while k < len(T) and T[k] < t_end:
        h, l = H[k], L[k]; first = False
        if not filled:
            if (l <= entry) if up else (h >= entry):
                filled = first = True
            else:
                k += 1; continue
        if (l <= sl) if up else (h >= sl):
            return -1
        if not first and ((h >= tp) if up else (l <= tp)):
            return 1
        k += 1
    return 0 if filled else 2

def summ(rows, ex):
    tp, sl = ex; w = sum(1 for r in rows if r == 1); s = sum(1 for r in rows if r == -1); n = w + s
    if not n:
        return None
    avg = (w * (tp - FEE) - s * (sl + FEE)) / n * C.LEV
    return avg, w / n * 100, n

def fmt(x):
    return '—' if not x else '%+.1f%% 승률%.0f%% %d건' % x

def main():
    want = {tf: int((SPLIT - START + 100 * 86400000) / (TFM[tf] * 60000)) + 2000 for tf in TFM}
    want['1h'] = 20000
    data = {tf: C.vision(tf, want[tf]) for tf in list(TFM) + ['1h']}
    h1 = data['1h']; h1t = [c['t'] + 3600000 for c in h1]; h1adx = adx(h1); h1e50 = ema(h1, 50); h1e200 = ema(h1, 200)
    C.MIN1 = None
    M = C.load_1m(min(data[tf][0]['t'] for tf in TFM))
    print('1분봉 %d개' % len(M[0]))
    for tf in TFM:
        cs = data[tf]; step = TFM[tf] * 60000
        S = C.Series(cs); ev = C.range_events(cs, S)
        A, R, E20, BW = adx(cs), rsi(cs), ema(cs, 20), bbw(cs)
        vavg = lambda i: sum(cs[k]['v'] for k in range(i - 20, i)) / 20.0
        bws = sorted(x for x in BW if x is not None)
        bwq = bws[len(bws) // 3]          # 밴드폭 하위 1/3 = 좁은 횡보
        recs = []
        for e in ev:
            i = e['i']
            if cs[i]['t'] < START or i < 210:
                continue
            up = e['up']; g = 1 if up else -1
            entry = e['base'] + g * C.ENTRY * e['W']
            j = i - 1                                   # 진입 전 마감된 봉 기준 (앞을 안 봄)
            k = bisect.bisect_right(h1t, cs[i]['t']) - 1
            f = {
                'adx<20': A[j] is not None and A[j] < 20,
                '1h adx<20': k >= 0 and h1adx[k] is not None and h1adx[k] < 20,
                '밴드좁음': BW[j] is not None and BW[j] <= bwq,
                'rsi': R[j] is not None and ((R[j] < 45) if up else (R[j] > 55)),
                '단기방향': (E20[j] - E20[j - 5]) * g <= 0 and ((cs[j]['c'] - cs[j - 3]['c']) * g < 0),  # 가장자리로 밀려오는 중
                '단기꺾임': (cs[j]['c'] - cs[j]['o']) * g > 0,      # 직전 봉이 진입 방향으로 마감(되돌림 시작)
                '거래량': cs[j]['v'] >= vavg(j) * 1.2,
                '1h추세같음': k >= 0 and (h1e50[k] > h1e200[k]) == up,
            }
            outs = []
            for tp, sl in EXITS:
                outs.append(walk1m(M, cs[i]['t'], cs[min(i + 60, len(cs) - 1)]['t'] + step, up, entry,
                                   entry * (1 + g * tp / 100), entry * (1 - g * sl / 100)))
            recs.append((cs[i]['t'], up, f, outs))
        print('\n=== %s 역추세 단타 (박스 하단 롱 · 상단 숏) 사건 %d건' % (tf, len(recs)))
        combos = [[]] + [[a] for a in ('adx<20', '1h adx<20', '밴드좁음')]
        confs = [[], ['rsi'], ['단기꺾임'], ['거래량'], ['rsi', '단기꺾임'], ['1h추세같음'], ['rsi', '1h추세같음'], ['단기방향']]
        table = []
        for rg in combos:
            for cf in confs:
                sel = [r for r in recs if all(r[2][x] for x in rg + cf)]
                for xi, ex in enumerate(EXITS):
                    tr = summ([r[3][xi] for r in sel if r[0] < SPLIT], ex)
                    te = summ([r[3][xi] for r in sel if r[0] >= SPLIT], ex)
                    l30 = summ([r[3][xi] for r in sel if r[0] >= LAST30], ex)
                    sh = summ([r[3][xi] for r in sel if r[0] >= SPLIT and not r[1]], ex)
                    lg = summ([r[3][xi] for r in sel if r[0] >= SPLIT and r[1]], ex)
                    table.append(('+'.join(rg + cf) or '조건없음', ex, tr, te, l30, lg, sh))
        base = [t for t in table if t[0] == '조건없음']
        for t in base:
            print('  조건없음 익절%.2f/손절%.2f: 고르기 %s | 최근3달 %s | 최근30일 %s' % (t[1][0], t[1][1], fmt(t[2]), fmt(t[3]), fmt(t[4])))
        good = [t for t in table if t[2] and t[2][2] >= 60]
        good.sort(key=lambda t: -t[2][0])
        print('  ― 고르기 구간 상위 8 (60건 이상) → 최근 3달에서 어떻게 됐나')
        for t in good[:8]:
            print('  %s 익절%.2f/손절%.2f: 고르기 %s | 최근3달 %s (롱 %s · 숏 %s) | 최근30일 %s' % (
                t[0], t[1][0], t[1][1], fmt(t[2]), fmt(t[3]), fmt(t[5]), fmt(t[6]), fmt(t[4])))
        pos = sum(1 for t in good if t[2][0] > 0)
        both = sum(1 for t in good if t[2][0] > 0 and t[3] and t[3][0] > 0 and t[3][2] >= 20)
        print('  조합 %d개 중 고르기 구간 플러스 %d개, 그중 최근3달도 플러스(20건↑) %d개' % (len(good), pos, both))
        sys.stdout.flush()

if __name__ == '__main__':
    main()
