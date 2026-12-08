"""임시 검증 (12/8): 진입 봉 안 순서를 1분봉으로 확인 + 추세(골든/데드) 필터 효과 + 오늘 재현용 지표.
사용: python3 tools/verify.py   (깃허브 액션, data.binance.vision)"""
import sys, os, json, time, array, bisect
sys.path.insert(0, os.path.join(os.getcwd(), 'tools'))
import calib as C

MIN = 60000
TFMS = {'3m': 3, '5m': 5, '15m': 15, '1h': 60, '4h': 240, '1d': 1440}
WANT = {'3m': 4500, '5m': 4500, '15m': 4500, '1h': 4500, '4h': 4500, '1d': 2533}
old = json.load(open('/tmp/calib-old.json'))['tf']
new = json.load(open('calib.json'))['tf']

# ── 1분봉 전체 (가장 긴 1일봉 범위까지)
def load_1m(since_ms):
    import datetime as dt
    T, H, L = array.array('q'), array.array('d'), array.array('d')
    d0 = dt.datetime.utcfromtimestamp(since_ms / 1000).date().replace(day=1)
    today = dt.datetime.utcnow().date()
    y, m = d0.year, d0.month
    while (y, m) <= (today.year, today.month):
        url = "%s/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-%04d-%02d.zip" % (C.VISION, y, m)
        rows = C._zip_rows(url) if (y, m) != (today.year, today.month) else None
        if rows is None:
            rows = []
            day = dt.date(y, m, 1)
            while day.month == m and day < today:
                r = C._zip_rows("%s/daily/klines/BTCUSDT/1m/BTCUSDT-1m-%s.zip" % (C.VISION, day.isoformat()))
                rows += r or []
                day += dt.timedelta(days=1)
        rows.sort(key=lambda c: c['t'])
        for c in rows:
            if T and c['t'] <= T[-1]:
                continue
            T.append(c['t']); H.append(c['h']); L.append(c['l'])
        print('  1분봉 %04d-%02d 까지 %d개' % (y, m, len(T)), file=sys.stderr)
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return T, H, L

def walk(M, t_from, t_to, up, entry, sl, tp, need_fill):
    """1분 단위로: 체결(필요하면) → 체결 분에는 손절만 → 다음 분부터 손절 우선, 익절."""
    T, H, L = M
    k = bisect.bisect_left(T, t_from)
    filled = not need_fill
    first = False
    while k < len(T) and T[k] < t_to:
        h, l = H[k], L[k]
        first = False
        if not filled:
            if (l <= entry) if up else (h >= entry):
                filled = first = True
            else:
                k += 1; continue
        if (l <= sl) if up else (h >= sl):
            return 'stop'
        if not first and ((h >= tp) if up else (l <= tp)):
            return 'win'
        k += 1
    return 'open' if filled else 'nofill'

def tf_walk(cs, i0, up, entry, sl, tp, need_fill, mode):
    """봉 단위. mode old = 진입 봉 익절 인정(예전), fix = 진입 봉은 손절만(바로잡음)."""
    filled = not need_fill
    for j in range(i0, min(i0 + C.AHEAD + 1 + (0 if not need_fill else 0), len(cs))):
        q = cs[j]; first = False
        if not filled:
            if (q['l'] <= entry) if up else (q['h'] >= entry):
                filled = first = True
            else:
                continue
        if j == i0 and not need_fill:
            first = True
        if (q['l'] <= sl) if up else (q['h'] >= sl):
            return 'stop'
        if (mode == 'old' or not first) and ((q['h'] >= tp) if up else (q['l'] <= tp)):
            return 'win'
    return 'open' if filled else 'nofill'

def stat(res):
    rs = [p for r, p in res if r in ('win', 'stop')]
    n = len(rs)
    if not n:
        return 'n=0'
    w = sum(1 for r, p in res if r == 'win')
    eq = pk = dd = 0.0
    for p in rs:
        eq += p * C.LEV * C.SEED; pk = max(pk, eq); dd = min(dd, eq - pk)
    return '%+.1f%% 승률%d%% %d건 낙폭%.0f%%' % (sum(rs) / n * C.LEV, round(w / n * 100), n, dd)

def ema(vals, n):
    k = 2 / (n + 1.0); out = []; e = None
    for v in vals:
        e = v if e is None else e + k * (v - e); out.append(e)
    return out

def main():
    data = {tf: C.vision(tf, WANT[tf]) for tf in TFMS}
    since = min(cs[0]['t'] for cs in data.values())
    M = load_1m(since)
    for tf, cs in data.items():
        S = C.Series(cs); step = TFMS[tf] * MIN
        rev, bev = C.range_events(cs, S), C.break_events(cs, S)
        closes = [c['c'] for c in cs]
        e50, e200 = ema(closes, 50), ema(closes, 200)
        print('\n=== %s (%d봉, 역추세 사건 %d · 추세 사건 %d)' % (tf, len(cs), len(rev), len(bev)))
        for key, ev, kind in (('range', rev, 'r'), ('brk', bev, 'b')):
            for lab, row in (('예전설정', old[tf].get(key)), ('새설정', new[tf].get(key))):
                if not row:
                    continue
                sel = [e for e in ev if kind == 'r' or e['vr'] >= row.get('vol', 0)]
                out = {'old': [], 'fix': [], '1m': []}
                trend = {'순추세': [], '역행': []}
                for e in sel:
                    up = e['up']; g = 1 if up else -1; W = e['W']
                    if kind == 'r':
                        base = e['base']; entry = base + g * C.ENTRY * W
                        sl = base - g * row['sl'] * W
                        tp = entry + g * min(abs(base + g * C.T1 * W - entry), C.TCAP * entry)
                        i0, nf = e['i'], False
                    else:
                        edge = e['edge']; entry = edge - g * C.pullback(edge, W) / 4.0
                        sl = edge - g * row['sl'] * W
                        tp = entry + g * min(abs(edge + g * C.BT1 * W - entry), C.TCAP * entry)
                        i0, nf = e['i'] + 1, True
                    if row.get('scap'):
                        sl = entry - g * min(abs(entry - sl), row['scap'] * entry)
                    win = abs(tp - entry) / entry * 100 - C.FEE
                    lose = -(abs(entry - sl) / entry * 100 + C.FEE)
                    pv = lambda r: win if r == 'win' else (lose if r == 'stop' else 0.0)
                    for md in ('old', 'fix'):
                        r = tf_walk(cs, i0, up, entry, sl, tp, nf, md); out[md].append((r, pv(r)))
                    if i0 >= len(cs):
                        continue
                    r = walk(M, cs[i0]['t'], cs[min(i0 + C.AHEAD, len(cs) - 1)]['t'] + step, up, entry, sl, tp, True)  # 1분봉: 진입가에 실제로 닿은 분부터
                    out['1m'].append((r, pv(r)))
                    # 골든/데드: 진입 직전 봉 EMA50 vs EMA200
                    j = e['i'] - 1 if kind == 'r' else e['i']
                    bull = e50[j] > e200[j]
                    trend['순추세' if bull == up else '역행'].append((r, pv(r)))
                print('  %s %s (손절%s%s%s): 예전계산 %s | 바로잡음 %s | 1분봉실제 %s' % (
                    '역추세' if kind == 'r' else '추세', lab, row['sl'],
                    (' 상한%s' % row['scap']) if row.get('scap') else '',
                    (' 거래량%s' % row.get('vol')) if kind == 'b' else '',
                    stat(out['old']), stat(out['fix']), stat(out['1m'])))
                print('     └ 1분봉실제 · EMA50/200 골든·데드 방향과 같은 쪽 %s | 반대쪽 %s' % (
                    stat(trend['순추세']), stat(trend['역행'])))
        # 단타 (±0.32%) — 역추세·추세 자리
        for lab, ev, kind in (('단타 역추세', rev, 'r'), ('단타 추세', bev, 'b')):
            o = {'old': [0, 0], 'fix': [0, 0], '1m': [0, 0]}
            tr = {'순추세': [0, 0], '역행': [0, 0]}
            for e in ev:
                up = e['up']; g = 1 if up else -1
                if kind == 'r':
                    entry = e['base'] + g * C.ENTRY * e['W']; i0 = e['i']; nf = True
                else:
                    entry = e['edge'] - g * C.pullback(e['edge'], e['W']) / 4.0; i0 = e['i'] + 1; nf = True
                sl = entry * (1 - g * C.SCALP); tp = entry * (1 + g * C.SCALP)
                for md in ('old', 'fix'):
                    r = tf_walk(cs, (e['i'] if md == 'old' else i0), up, entry, sl, tp, True, md)
                    if r in ('win', 'stop'): o[md][0 if r == 'win' else 1] += 1
                if i0 >= len(cs):
                    continue
                r = walk(M, cs[i0]['t'], cs[min(i0 + C.AHEAD, len(cs) - 1)]['t'] + step, up, entry, sl, tp, True)
                if r in ('win', 'stop'):
                    o['1m'][0 if r == 'win' else 1] += 1
                    j = e['i'] - 1 if kind == 'r' else e['i']
                    tr['순추세' if (e50[j] > e200[j]) == up else '역행'][0 if r == 'win' else 1] += 1
            f = lambda a: ('%+.1f%% 승률%d%% %d건' % ((a[0] * 12 - a[1] * 20) / (a[0] + a[1]), round(a[0] / (a[0] + a[1]) * 100), a[0] + a[1])) if sum(a) else 'n=0'
            print('  %s: 예전계산 %s | 바로잡음 %s | 1분봉실제 %s' % (lab, f(o['old']), f(o['fix']), f(o['1m'])))
            print('     └ 1분봉실제 · 골든·데드 방향과 같은 쪽 %s | 반대쪽 %s' % (f(tr['순추세']), f(tr['역행'])))
        sys.stdout.flush()

if __name__ == '__main__':
    main()
