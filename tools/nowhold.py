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

def load2(tf, start, end):
    B = "https://data.binance.vision/data/futures/um/%s/klines/BTCUSDT/" + tf + "/"
    cs = []
    for mm in months(start, end): cs += parse(raw(B % "monthly" + "BTCUSDT-%s-%s.zip" % (tf, mm)))
    cs.sort(key=lambda c: c["t"]); return cs
def run2(cs, S, rule, stop, tgt, avg):
    """run 과 같지만 (손익, 방향) 을 돌려준다."""
    out = []; i = calib.WIN; n = len(cs)
    while i < n - 1:
        box = S.box(i + 1)
        if not box: i += 1; continue
        g = N.direction(rule, cs, i, box); e1 = cs[i]["c"]; e2 = e1 * (1 - g * stop / 200)
        size = 0.5 if avg else 1.0; f2 = False; avgp = e1
        slp = e1 * (1 - g * stop / 100); tp = avgp * (1 + g * tgt / 100); r = None; j = i + 1
        while j < min(i + 2001, n):
            q = cs[j]
            if avg and not f2 and ((q["l"] <= e2) if g > 0 else (q["h"] >= e2)):
                f2 = True; avgp = (e1 + e2) / 2; size = 1.0; tp = avgp * (1 + g * tgt / 100)
            if (q["l"] <= slp) if g > 0 else (q["h"] >= slp): r = (g * (slp - avgp) / avgp - FEE) * size * NOTIONAL; break
            if (q["h"] >= tp) if g > 0 else (q["l"] <= tp): r = (g * (tp - avgp) / avgp - FEE) * size * NOTIONAL; break
            j += 1
        if r is None:
            j = min(j, n - 1); r = (g * (cs[j]["c"] - avgp) / avgp - FEE) * size * NOTIONAL
        out.append((r * 100, g)); i = j
    return out
# 처음 측정에 안 쓴 더 옛날 구간 (상승장·하락장 섞임)
for tf, start, end in [("1h", (2021, 1), (2024, 11)), ("15m", (2023, 6), (2025, 11)), ("5m", (2025, 6), (2026, 4))]:
    cs = load2(tf, start, end); S = calib.Series(cs); n = len(cs)
    print("== 확인용 %s %d봉 %s ~ %s, 가격 %.0f → %.0f" % (tf, n, start, end, cs[0]["c"], cs[-1]["c"])); sys.stdout.flush()
    for rule in ("D4", "D3", "D1"):
        for avg in (False, True):
            v = run2(cs, S, rule, 5, 2, avg)
            x = [a for a, g in v]; L = [a for a, g in v if g > 0]; Sh = [a for a, g in v if g < 0]
            seg = len(v) // 6
            parts = " ".join("%+.1f" % st.mean(x[k * seg:(k + 1) * seg]) for k in range(6)) if seg else "-"
            k = m = 0; eq = 100.0; peak = 100.0; dd = 0
            for a in x:
                k = k + 1 if a < 0 else 0; m = max(m, k)
            print("  %s 손절5%% 목표2%% %s: %d건 계좌 대비 1회 %+.2f%% 승률 %d%% 최악 %.1f%% 최장연패 %d | 롱 %d건 %+.2f · 숏 %d건 %+.2f | 시기별 %s" % (
                rule, "물타기" if avg else "한번에", len(x), st.mean(x), round(sum(1 for a in x if a > 0) / len(x) * 100), min(x), m,
                len(L), st.mean(L) if L else 0, len(Sh), st.mean(Sh) if Sh else 0, parts))
            sys.stdout.flush()
