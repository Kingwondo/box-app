#!/usr/bin/env python3
"""임시: 손절을 넓게(-60/-80%) 두고 오래 버티는 '지금 진입' 후보를 처음 측정에 안 쓴 과거(2026-05~11월 중순)로 다시 확인."""
import sys, io, zipfile, datetime, urllib.request, statistics as st
sys.path.insert(0, "tools")
import calib, nowentry as N
FEE, LEV = 0.08, 50
def raw(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=calib.UA), timeout=60) as r: return r.read()
def parse(b):
    z = zipfile.ZipFile(io.BytesIO(b)); out = []
    for line in z.read(z.namelist()[0]).decode().splitlines():
        p = line.split(",")
        if p[0].isdigit(): out.append({"t": int(p[0]), "o": float(p[1]), "h": float(p[2]), "l": float(p[3]), "c": float(p[4]), "v": float(p[5])})
    return out
def load(tf, end):
    B = "https://data.binance.vision/data/futures/um/%s/klines/BTCUSDT/" + tf + "/"
    cs = []
    for m in ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"]:
        cs += parse(raw(B % "monthly" + "BTCUSDT-%s-%s.zip" % (tf, m)))
    d = datetime.date(2026, 11, 1)
    while d <= end:
        cs += parse(raw(B % "daily" + "BTCUSDT-%s-%s.zip" % (tf, d.isoformat()))); d += datetime.timedelta(days=1)
    cs.sort(key=lambda c: c["t"]); return cs
def run(cs, S, rule, slr, tpr, hold, a, b):
    out = []; i = max(a, calib.WIN); dsl = (slr - 4) / 50 / 100; dtp = (tpr + 4) / 50 / 100
    while i < b - 1:
        box = S.box(i + 1)
        if not box: i += 1; continue
        g = N.direction(rule, cs, i, box); e = cs[i]["c"]; sl = e * (1 - g * dsl); tg = e * (1 + g * dtp)
        r = None; j = i + 1
        while j < min(i + 1 + hold, b):
            q = cs[j]
            if (q["l"] <= sl) if g > 0 else (q["h"] >= sl): r = -slr; break
            if (q["h"] >= tg) if g > 0 else (q["l"] <= tg): r = tpr; break
            j += 1
        if r is None:
            j = min(j, b - 1); r = max((g * (cs[j]["c"] - e) / e * 100 - FEE) * LEV, -slr)
        out.append(r); i = j
    return out
# 1분봉 처음 측정 구간은 11/30~12/3, 3분 11/24~, 5분 11/18~, 15분 10/18~ → 그 앞만 쓴다
PLAN = {"3m": (datetime.date(2026, 11, 23), [("D3", 80, 80, 240), ("D3", 60, 80, 1000), ("D3", 80, 80, 1000)]),
        "5m": (datetime.date(2026, 11, 17), [("D3", 80, 80, 1000), ("D4", 80, 80, 1000), ("D3", 60, 80, 1000)]),
        "15m": (datetime.date(2026, 10, 1), [("D1", 80, 80, 240), ("D1", 80, 80, 1000), ("D1", 80, 40, 1000)]),
        "1m": (datetime.date(2026, 11, 29), [("D4", 80, 80, 1000), ("D4", 40, 80, 1000)])}
for tf, (end, rules) in PLAN.items():
    if tf == "1m":
        # 1분봉은 6개월이 너무 많아 9~11월만
        B = "https://data.binance.vision/data/futures/um/%s/klines/BTCUSDT/1m/"
        cs = []
        for m in ["2026-09", "2026-10"]: cs += parse(raw(B % "monthly" + "BTCUSDT-1m-%s.zip" % m))
        d = datetime.date(2026, 11, 1)
        while d <= end: cs += parse(raw(B % "daily" + "BTCUSDT-1m-%s.zip" % d.isoformat())); d += datetime.timedelta(days=1)
        cs.sort(key=lambda c: c["t"])
    else:
        cs = load(tf, end)
        if tf == "15m": cs = [c for c in cs if c["t"] < 1792281600000]  # 2026-10-18 전
    S = calib.Series(cs); n = len(cs)
    print("== %s 확인용 %d봉" % (tf, n)); sys.stdout.flush()
    for rule, s, t, h in rules:
        v = run(cs, S, rule, s, t, h, 0, n)
        k = m = 0
        for a in v: k = k + 1 if a < 0 else 0; m = max(m, k)
        seg = n // 6; parts = []
        for p in range(6):
            w = run(cs, S, rule, s, t, h, p * seg, (p + 1) * seg)
            parts.append("%+.0f" % st.mean(w) if w else "-")
        print("  %s 손절-%d%% 익절+%d%% 최대%d봉: %d건 평균 %+.1f%% (표준오차 %.1f) 승률 %d%% 최장연패 %d | 구간별 %s" % (
            rule, s, t, h, len(v), st.mean(v), st.pstdev(v) / len(v) ** .5, round(sum(1 for a in v if a > 0) / len(v) * 100), m, " ".join(parts)))
        sys.stdout.flush()
