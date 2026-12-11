#!/usr/bin/env python3
# 임시 측정 (12/11): 바이낸스 QQQUSDT·CLUSDT 1분봉으로 '급등·급락' 기준 정하기 + 그때 비트 반응(참고)
import sys, os, datetime as dt, bisect
sys.path.insert(0, os.path.dirname(__file__))
import calib as K
def load(sym, y0=2025, m0=1):
    rows = []; today = dt.datetime.utcnow().date(); y, m = y0, m0
    while (y, m) <= (today.year, today.month):
        r = None
        if (y, m) != (today.year, today.month):
            r = K._zip_rows("%s/monthly/klines/%s/1m/%s-1m-%04d-%02d.zip" % (K.VISION, sym, sym, y, m))
        if r is None:
            r = []; d = dt.date(y, m, 1)
            while d.month == m and d < today:
                r += K._zip_rows("%s/daily/klines/%s/1m/%s-1m-%s.zip" % (K.VISION, sym, sym, d.isoformat())) or []; d += dt.timedelta(days=1)
        rows += r; m += 1
        if m == 13: y, m = y + 1, 1
    rows.sort(key=lambda c: c["t"]); out = []
    for c in rows:
        if not out or c["t"] > out[-1]["t"]: out.append(c)
    return out
B = load("BTCUSDT", 2025, 6); BT = [c["t"] for c in B]
def btc(t, mins):
    i = bisect.bisect_left(BT, t); j = bisect.bisect_left(BT, t + mins * 60000)
    if i >= len(B) or j >= len(B): return None
    return (B[j]["c"] / B[i]["o"] - 1) * 100
for sym in ("QQQUSDT", "CLUSDT"):
    cs = load(sym)
    if not cs: print(sym, "데이터 없음"); continue
    T = [c["t"] for c in cs]; idx = {t: i for i, t in enumerate(T)}
    days = (T[-1] - T[0]) / 864e5
    print("\n===", sym, len(cs), "개", dt.datetime.utcfromtimestamp(T[0] / 1000).date(), "~", dt.datetime.utcfromtimestamp(T[-1] / 1000).date(), "(%.0f일)" % days)
    for W in (5, 15):
        ch = []
        for i, c in enumerate(cs):
            j = idx.get(c["t"] - W * 60000)
            if j is None: continue
            ch.append((c["t"], (c["c"] / cs[j]["c"] - 1) * 100))
        a = sorted(abs(x) for _, x in ch)
        q = lambda p: a[int(len(a) * p) - 1]
        print(" %d분 변화 절대값: 중앙 %.3f%% / 95%% %.3f / 99%% %.3f / 99.5%% %.3f / 99.9%% %.3f" % (W, q(.5), q(.95), q(.99), q(.995), q(.999)))
        for th in ((0.3, 0.4, 0.5, 0.7, 1.0) if sym == "QQQUSDT" else (0.5, 0.7, 1.0, 1.5, 2.0)):
            ev, last = [], -1e18
            for t, x in ch:
                if abs(x) >= th and t - last > 30 * 60000: ev.append((t, x)); last = t
            same15 = [b for t, x in ev for b in [btc(t + 60000, 15)] if b is not None]
            s15 = sum(1 for (t, x) in ev for b in [btc(t + 60000, 15)] if b is not None and (b > 0) == (x > 0))
            s60 = [(x, btc(t + 60000, 60)) for t, x in ev]; s60 = [(x, b) for x, b in s60 if b is not None]
            up = sum(1 for _, x in ev if x > 0)
            print("   ±%.1f%% 이상: %d번 (주당 %.1f번, 급등 %d·급락 %d) | 다음 15분 비트 같은 방향 %s | 다음 60분 %s" % (th, len(ev), len(ev) / days * 7, up, len(ev) - up,
                  ("%d%% (%d건)" % (s15 * 100 / len(same15), len(same15))) if same15 else "-", ("%d%%" % (sum(1 for x, b in s60 if (b > 0) == (x > 0)) * 100 / len(s60))) if s60 else "-"))
    sys.stdout.flush()
