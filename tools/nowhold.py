#!/usr/bin/env python3
"""임시: '유동성(거래량) 많을 때만 지금 진입' 측정. 교차·시드10%·50배(명목=계좌 5배), 계좌 대비 %.
유동성 = 직전 마감봉 거래량 / 그 앞 20봉 평균. 기준 1.5·2·3배. 그때만 진입, 아니면 다음 봉."""
import sys, io, zipfile, urllib.request, statistics as st
sys.path.insert(0, "tools")
import calib, nowentry as N
FEE = 0.08 / 100; NOTIONAL = 5.0
def raw(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=calib.UA), timeout=60) as r: return r.read()
def parse(b):
    z = zipfile.ZipFile(io.BytesIO(b)); out = []
    for line in z.read(z.namelist()[0]).decode().splitlines():
        p = line.split(",")
        if p[0].isdigit(): out.append({"t": int(p[0]), "o": float(p[1]), "h": float(p[2]), "l": float(p[3]), "c": float(p[4]), "v": float(p[5])})
    return out
def months(a, b):
    y, m = a; out = []
    while (y, m) <= b:
        out.append("%d-%02d" % (y, m)); m += 1
        if m == 13: y, m = y + 1, 1
    return out
def load(tf, a, b):
    B = "https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/" + tf + "/"
    cs = []
    for mm in months(a, b): cs += parse(raw(B + "BTCUSDT-%s-%s.zip" % (tf, mm)))
    cs.sort(key=lambda c: c["t"]); return cs
def dirn(rule, cs, i, box):
    if rule == "D5":                      # 거래량 터진 그 봉의 방향
        return 1 if cs[i]["c"] >= cs[i]["o"] else -1
    return N.direction(rule, cs, i, box)
def run(cs, S, rule, vmin, stop, tgt):
    out = []; i = calib.WIN; n = len(cs)
    while i < n - 1:
        av = sum(cs[k]["v"] for k in range(i - 20, i)) / 20.0
        if vmin and (av <= 0 or cs[i]["v"] < av * vmin): i += 1; continue
        box = S.box(i + 1)
        if not box: i += 1; continue
        g = dirn(rule, cs, i, box); e = cs[i]["c"]
        sl = e * (1 - g * stop / 100); tp = e * (1 + g * tgt / 100); r = None; j = i + 1
        while j < min(i + 2001, n):
            q = cs[j]
            if (q["l"] <= sl) if g > 0 else (q["h"] >= sl): r = (-stop / 100 - FEE) * NOTIONAL; break
            if (q["h"] >= tp) if g > 0 else (q["l"] <= tp): r = (tgt / 100 - FEE) * NOTIONAL; break
            j += 1
        if r is None:
            j = min(j, n - 1); r = (g * (cs[j]["c"] - e) / e - FEE) * NOTIONAL
        out.append(r * 100); i = j
    return out
def run2(cs, S, rule, vmin, stop, tgt):
    out = []; i = calib.WIN; n = len(cs)
    while i < n - 1:
        av = sum(cs[k]["v"] for k in range(i - 20, i)) / 20.0
        if av <= 0 or cs[i]["v"] < av * vmin: i += 1; continue
        box = S.box(i + 1)
        if not box: i += 1; continue
        g = dirn(rule, cs, i, box); e = cs[i]["c"]
        sl = e * (1 - g * stop / 100); tp = e * (1 + g * tgt / 100); r = None; j = i + 1
        while j < min(i + 2001, n):
            q = cs[j]
            if (q["l"] <= sl) if g > 0 else (q["h"] >= sl): r = (-stop / 100 - FEE) * NOTIONAL; break
            if (q["h"] >= tp) if g > 0 else (q["l"] <= tp): r = (tgt / 100 - FEE) * NOTIONAL; break
            j += 1
        if r is None:
            j = min(j, n - 1); r = (g * (cs[j]["c"] - e) / e - FEE) * NOTIONAL
        out.append((r * 100, g, cs[i]["t"], j - i)); i = j
    return out
import datetime
cs = load("1h", (2020, 1), (2026, 11)); S = calib.Series(cs)
print("== 1h 크기별 낙폭 %d봉" % len(cs))
for rule, vmin, stop, tgt in [("D3", 3, 5, 2), ("D3", 3, 5, 3), ("D3", 4, 5, 2), ("D3", 2.5, 5, 2)]:
    v = run2(cs, S, rule, vmin, stop, tgt); x = [a[0] for a in v]
    yrs = (v[-1][2] - v[0][2]) / 1000 / 86400 / 365
    line = []
    for seed in (10, 5, 2):
        f = seed / 10.0; eq = 1.0; pk = 1.0; dd = 0.0
        for a in x:
            eq *= (1 + a * f / 100); pk = max(pk, eq); dd = min(dd, eq / pk - 1)
        line.append("시드%d%%: 1회 %+.2f%% 손절1번 %.1f%% 최대낙폭 %.0f%% 7년 누적 x%.1f" % (seed, st.mean(x) * f, -(stop / 100 + FEE) * NOTIONAL * f * 100, dd * 100, eq))
    yr = {}
    for a in v: yr.setdefault(datetime.datetime.utcfromtimestamp(a[2] / 1000).year, []).append(a[0])
    print("  %s 거래량%s배 손절%s%% 목표%s%%: %d건 (주당 %.1f건) 1회 %+.2f%% 승률 %d%% | %s" % (rule, vmin, stop, tgt, len(x), len(x) / yrs / 52, st.mean(x), round(sum(1 for a in x if a > 0) / len(x) * 100), " / ".join(line)))
    print("     연도별 " + " ".join("%d:%+.1f(%d)" % (y, st.mean(z), len(z)) for y, z in sorted(yr.items())))
    sys.stdout.flush()
