#!/usr/bin/env python3
# 임시 측정 (12/13): 킹의 추천 스윙 자리 전부를 2025-06~ 길게 재고, 1시간·4시간 추세 방향 규칙 효과를 본다. 끝나면 지움.
import sys, os, time, json, bisect, datetime as dt
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import calib as K
def ms(y, m, d=1): return int(dt.datetime(y, m, d, tzinfo=dt.timezone.utc).timestamp() * 1000)
SINCE, SINCE1, RECENT = ms(2025, 6), ms(2026, 6), ms(2026, 9, 12)
CAL = json.load(open("calib.json"))["tf"]
WANT = {"1m": 290000, "3m": 270000, "5m": 162000, "15m": 54500, "30m": 27300, "1h": 13700, "4h": 3500, "1d": 2700}
MSX = {t: K.TFMS[t] * 60000 for t in WANT}
LON = {"1m", "3m"}  # 앱에서 역추세 스윙 꺼진 봉 (LONGNEG)

def ema_trend(cs):
    """봉 i 마감 기준 단순이평 50>200 (앱 trendOf 와 같은 규칙)"""
    S = K.Series(cs); return [S.trend(i) for i in range(len(cs))], S
class H:
    def __init__(s, cs, tf):
        s.cs, s.T, s.ms = cs, [c["t"] for c in cs], MSX[tf]
        s.tr, s.S = ema_trend(cs)
        s.c = [c["c"] for c in cs]
    def j(s, t): return bisect.bisect_right(s.T, t - s.ms) - 1   # t 시각에 이미 마감된 봉
    def trend(s, t):
        j = s.j(t); return s.tr[j] if j >= 0 else None
    def r(s, t, k):
        j = s.j(t); return (s.c[j] / s.c[j - k] - 1) * 100 if j >= k else None
    def sma20(s, t):
        j = s.j(t)
        if j < 21: return None
        a = sum(s.c[j - 19:j + 1]) / 20; b = sum(s.c[j - 20:j]) / 20
        return a > b   # 20봉 평균선 오르는 중
def agg(rs):
    rs = [p for p in rs if p is not None]
    if not rs: return "    —                 "
    w = sum(1 for p in rs if p > 0)
    return "%+6.1f%% 승%3.0f%% %5d건" % (sum(rs) / len(rs) * K.LEV, w / len(rs) * 100, len(rs))

def main():
    t0 = time.time()
    got = {tf: K.vision(tf, WANT[tf]) for tf in WANT}
    for tf in got: print(tf, len(got[tf]), dt.datetime.utcfromtimestamp(got[tf][0]["t"] / 1000).date(), file=sys.stderr)
    K.MIN1 = K.load_1m(SINCE)
    print("받기 %.0f초" % (time.time() - t0), file=sys.stderr)
    HH = {k: H(got[k], k) for k in ("15m", "1h", "4h")}
    F = {
      "1시간 이평 같은 방향": lambda t, L: HH["1h"].trend(t) == L,
      "4시간 이평 같은 방향": lambda t, L: HH["4h"].trend(t) == L,
      "1시간+4시간 둘 다 같은 방향": lambda t, L: HH["1h"].trend(t) == L and HH["4h"].trend(t) == L,
      "1시간·4시간 둘 다 반대만 쉼": lambda t, L: not (HH["1h"].trend(t) == (not L) and HH["4h"].trend(t) == (not L)),
      "1시간 20봉 평균선 같은 쪽": lambda t, L: HH["1h"].sma20(t) == L,
      "4시간 20봉 평균선 같은 쪽": lambda t, L: HH["4h"].sma20(t) == L,
      "최근 4시간(1h×4) 같은 쪽": lambda t, L: (lambda x: x is not None and (x > 0) == L)(HH["1h"].r(t, 4)),
      "최근 4시간 반대로 1% 넘게 갔으면 쉼": lambda t, L: (lambda x: x is None or not ((x >= 1.0) if not L else (x <= -1.0)))(HH["1h"].r(t, 4)),
      "최근 1일(4h×6) 같은 쪽": lambda t, L: (lambda x: x is not None and (x > 0) == L)(HH["4h"].r(t, 6)),
    }
    print("측정 2025-06-01~ (1분은 2026-06~), 1분봉으로 진입 봉 안 순서 확인, 수수료 왕복 0.08% (50배 원금 4%) 포함, 원금 대비 1회 평균.")
    print("최근3달 = 2026-09-12~. '남김' = 규칙을 넣었을 때 남는 자리, '쉼' = 빠지는 자리.\n")
    summary = []
    for tf in ("1m", "3m", "5m", "15m", "30m", "1h", "1d"):
        cs = got[tf]; K.STEP = MSX[tf]; S = K.Series(cs)
        since = SINCE1 if tf == "1m" else SINCE
        for mode in ("range", "brk"):
            R = CAL[tf].get(mode)
            if not R: continue
            if mode == "range":
                ev = [e for e in K.range_events(cs, S) if cs[e["i"]]["t"] >= since]
            else:
                ev = [e for e in K.break_events(cs, S) if cs[e["i"]]["t"] >= since and e["with"] and e["vr"] >= R.get("vol", 0)]
            rows = []
            for e in ev:
                if mode == "range": r, p = K.rsim(cs, e, R["sl"], K.T1, R.get("scap"))
                else: r, p = K.bsim(cs, e, R["sl"], R.get("scap"))
                if r not in ("win", "stop", "open"): continue
                t = cs[e["i"]]["t"]
                rows.append({"L": e["up"], "t": t, "p": p, "f": {k: bool(f(t, e["up"])) for k, f in F.items()}})
            nm = {"range": "역추세", "brk": "추세(같은 봉 이평 방향만, 거래량 %.1f배)" % R.get("vol", 0)}[mode]
            app = "앱 %+.1f%% 승%d%% %d건 (손절 박스폭 %d%%%s)" % (R["roi"], R["wr"], R["n"], R["sl"] * 100, ", 상한 %.1f%%" % (R["scap"] * 100) if R.get("scap") else "")
            off = " [앱에서 꺼짐]" if (mode == "range" and tf in LON) else ""
            print("=== %s %s 스윙 — %s%s" % (K.TFMS[tf] >= 60 and {60: "1시간", 1440: "1일"}[K.TFMS[tf]] or "%d분" % K.TFMS[tf], nm, app, off))
            for L in (True, False):
                rr = [x for x in rows if x["L"] == L]
                side = "롱" if L else "숏"
                allp = [x["p"] for x in rr]; rec = [x["p"] for x in rr if x["t"] >= RECENT]
                print(" %s 전체 %s | 최근3달 %s" % (side, agg(allp), agg(rec)))
                summary.append((tf, mode, side, agg(allp), agg(rec), off))
                for k in F:
                    kp = [x for x in rr if x["f"][k]]; bl = [x for x in rr if not x["f"][k]]
                    print("   %-26s 남김 %s | 쉼 %s | 최근3달 남김 %s" % (k, agg([x["p"] for x in kp]), agg([x["p"] for x in bl]), agg([x["p"] for x in kp if x["t"] >= RECENT])))
            sys.stdout.flush()
    print("\n=== 요약 (전체 | 최근3달)")
    for s in summary: print(" %-4s %-5s %s  %s | %s%s" % s)
    print("\n걸린 시간 %.0f초" % (time.time() - t0))
main()
