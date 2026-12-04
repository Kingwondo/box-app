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
EX = [(0.32, 0.32), (1, 1), (2, 1), (5, 2)]
PERIODS = {"5m": [((2026, 5), (2026, 11)), ((2025, 6), (2026, 4))],
           "15m": [((2025, 12), (2026, 11)), ((2023, 6), (2025, 11))],
           "1h": [((2024, 12), (2026, 11)), ((2021, 1), (2024, 11))],
           "1m": [((2026, 9), (2026, 11)), ((2026, 5), (2026, 8))]}
for tf, ps in PERIODS.items():
    data = [load(tf, a, b) for a, b in ps]
    Ss = [calib.Series(cs) for cs in data]
    print("== %s  최근 %s~%s (%d봉) / 옛 %s~%s (%d봉)" % (tf, ps[0][0], ps[0][1], len(data[0]), ps[1][0], ps[1][1], len(data[1]))); sys.stdout.flush()
    for vmin in (0, 1.5, 2, 3):
        for rule in ("D5", "D3", "D1"):
            for stop, tgt in EX:
                res = []
                for cs, S in zip(data, Ss):
                    v = run(cs, S, rule, vmin, stop, tgt)
                    res.append("%+.2f%%(%d건 승률%d%%)" % (st.mean(v), len(v), round(sum(1 for x in v if x > 0) / len(v) * 100)) if len(v) >= 30 else "표본부족(%d)" % len(v))
                print("  거래량 %s배 %s 손절%s%% 목표%s%%: 최근 %s / 옛 %s" % (vmin or "조건없음", rule, stop, tgt, res[0], res[1]))
        sys.stdout.flush()
