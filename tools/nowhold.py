#!/usr/bin/env python3
"""임시: 교차 마진·시드 10%·50배(명목 = 계좌의 5배)에서 '지금 시장가 진입' + 1차·2차(물타기) 측정.
결과는 계좌 대비 % (1회당). 수수료 왕복 0.08%를 체결된 명목에 매김."""
import sys, io, zipfile, datetime, urllib.request, statistics as st
sys.path.insert(0, "tools")
import calib, nowentry as N
FEE = 0.08 / 100
NOTIONAL = 5.0            # 계좌 대비 명목 배수 (시드 10% × 50배)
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
def load(tf, start):
    B = "https://data.binance.vision/data/futures/um/%s/klines/BTCUSDT/" + tf + "/"
    cs = []
    for mm in months(start, (2026, 11)):
        cs += parse(raw(B % "monthly" + "BTCUSDT-%s-%s.zip" % (tf, mm)))
    d = datetime.date(2026, 12, 1)
    while d <= datetime.date(2026, 12, 3):
        try: cs += parse(raw(B % "daily" + "BTCUSDT-%s-%s.zip" % (tf, d.isoformat())))
        except Exception: pass
        d += datetime.timedelta(days=1)
    cs.sort(key=lambda c: c["t"]); return cs

def run(cs, S, rule, stop, tgt, avg, hold=2000):
    """stop/tgt: 1차 진입가 기준 가격 %. stop=None 이면 손절 없음(hold 봉 뒤 정리).
    avg=True: 명목 절반은 지금, 절반은 손절폭의 절반(손절 없으면 1%) 역행 지점에서 추가. 목표는 실제 평단 기준."""
    out = []; i = calib.WIN; n = len(cs)
    while i < n - 1:
        box = S.box(i + 1)
        if not box: i += 1; continue
        g = N.direction(rule, cs, i, box); e1 = cs[i]["c"]
        add = (stop / 2 if stop else 1.0) / 100
        e2 = e1 * (1 - g * add)
        size1 = 0.5 if avg else 1.0
        filled2 = False; avgp = e1; size = size1
        slp = e1 * (1 - g * stop / 100) if stop else None
        tp = avgp * (1 + g * tgt / 100)
        r = None; j = i + 1
        while j < min(i + 1 + hold, n):
            q = cs[j]
            if avg and not filled2 and ((q["l"] <= e2) if g > 0 else (q["h"] >= e2)):
                filled2 = True; avgp = (e1 + e2) / 2; size = 1.0; tp = avgp * (1 + g * tgt / 100)
            if slp and ((q["l"] <= slp) if g > 0 else (q["h"] >= slp)):
                r = (g * (slp - avgp) / avgp - FEE) * size * NOTIONAL; break
            if (q["h"] >= tp) if g > 0 else (q["l"] <= tp):
                r = (g * (tp - avgp) / avgp - FEE) * size * NOTIONAL; break
            j += 1
        if r is None:
            j = min(j, n - 1); r = (g * (cs[j]["c"] - avgp) / avgp - FEE) * size * NOTIONAL
        out.append(r * 100); i = j
    return out

PLAN = [("5m", (2026, 5)), ("15m", (2025, 12)), ("1h", (2024, 12))]
for tf, start in PLAN:
    cs = load(tf, start); S = calib.Series(cs)
    print("== %s %d봉 (%s ~ 12/3)" % (tf, len(cs), datetime.datetime.utcfromtimestamp(cs[0]["t"] / 1000).date())); sys.stdout.flush()
    rows = []
    for rule in ("D1", "D2", "D3", "D4"):
        for stop in (1, 2, 3, 5, None):
            for tgt in (0.5, 1, 2):
                for avg in (False, True):
                    v = run(cs, S, rule, stop, tgt, avg)
                    if len(v) < 30: continue
                    rows.append((st.mean(v), rule, stop, tgt, avg, len(v), sum(1 for x in v if x > 0) / len(v), min(v)))
    pos = [r for r in rows if r[0] > 0]
    print("  조합 %d개 중 플러스 %d개" % (len(rows), len(pos)))
    for r in sorted(rows, reverse=True)[:5]:
        print("  상위 %s 손절 %s 목표 %s%% %s: 계좌 대비 1회 %+.2f%% 승률 %d%% %d건 최악 %.1f%%" % (r[1], ("%s%%" % r[2]) if r[2] else "없음", r[3], "물타기" if r[4] else "한번에", r[0], r[6] * 100, r[5], r[7]))
    for avg in (False, True):
        for stop in (1, 2, 3, 5, None):
            v = [r for r in rows if r[2] == stop and r[4] == avg]
            if v:
                b = max(v)
                print("   %s 손절 %s: 평균 %+.2f%%, 최고 %+.2f%% (%s 목표%s%% 승률 %d%% 최악 %.1f%%)" % ("물타기" if avg else "한번에", ("%s%%" % stop) if stop else "없음", st.mean(r[0] for r in v), b[0], b[1], b[3], b[6] * 100, b[7]))
    sys.stdout.flush()
