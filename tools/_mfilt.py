#!/usr/bin/env python3
# 임시 측정 (12/10 밤): 역추세 롱을 '상위 봉 하락·나스닥 하락·금리 상승' 때 쉬면 1회 평균이 나아지는가.
# 앱과 같은 역추세 규칙·calib.json 손절값, 1분봉으로 진입 봉 안 순서 확인, 수수료 왕복 0.08% (50배 원금 4%).
import sys, os, time, json, bisect
sys.path.insert(0, os.path.dirname(__file__))
import calib as K
SINCE = int(time.mktime((2025, 6, 1, 0, 0, 0, 0, 0, 0))) * 1000
SINCE1 = int(time.mktime((2026, 6, 1, 0, 0, 0, 0, 0, 0))) * 1000
RECENT = int(time.mktime((2026, 9, 1, 0, 0, 0, 0, 0, 0))) * 1000
WANT = {"1m": 270000, "3m": 260000, "5m": 160000, "15m": 54000, "30m": 27000, "1h": 13500}
CAL = json.load(open("calib.json"))["tf"]
MS = {t: K.TFMS[t] * 60000 for t in WANT}

def yh(tk):
    try:
        import yfinance as yf, pandas as pd
        d = yf.download(tk, period="730d", interval="1h", progress=False, auto_adjust=False)
        c = d["Close"]
        if isinstance(c, pd.DataFrame): c = c.iloc[:, 0]
        c.index = c.index.tz_convert("UTC")
        c = c[~c.index.duplicated()].dropna()
        ts = [int(x.value // 10**6) for x in c.index]; vs = [float(v) for v in c.values]
        print("야후", tk, len(ts), file=sys.stderr); return ts, vs
    except Exception as e:
        print("야후 실패", tk, e, file=sys.stderr); return None

class HTF:
    """상위 봉 상태: t 시각에 이미 마감된 봉 기준"""
    def __init__(s, cs, tf):
        s.cs, s.T, s.S, s.ms = cs, [c["t"] for c in cs], K.Series(cs), MS[tf]; s.memo = {}
    def idx(s, t):
        return bisect.bisect_right(s.T, t - s.ms) - 1
    def st(s, t):
        j = s.idx(t)
        if j < 200: return None
        if j in s.memo: return s.memo[j]
        b = s.S.box(j + 1, 120); c = s.cs[j]
        r = {"below": bool(b and c["c"] < b["lo"]), "above": bool(b and c["c"] > b["hi"]), "tr": s.S.trend(j),
             "r4": (c["c"] / s.cs[j - 4]["c"] - 1) * 100, "r1": (c["c"] / s.cs[j - 1]["c"] - 1) * 100}
        s.memo[j] = r; return r

def ext(series, t):
    if not series: return None
    ts, vs = series; j = bisect.bisect_right(ts, t - 3600000) - 1   # 마감된 1시간봉
    if j < 1 or t - ts[j] > 3 * 3600000: return None                # 장 쉬는 시간은 판단 안 함
    return {"chg": vs[j] - vs[j - 1], "pct": (vs[j] / vs[j - 1] - 1) * 100}

def agg(rs):
    rs = [p for p in rs if p is not None]
    if not rs: return "   —   "
    w = sum(1 for p in rs if p > 0)
    return "%+5.1f%% 승%3.0f%% %4d건" % (sum(rs) / len(rs) * K.LEV, w / len(rs) * 100, len(rs))

def main():
    got = {tf: K.vision(tf, WANT[tf]) for tf in WANT}
    K.MIN1 = K.load_1m(SINCE)
    H = {tf: HTF(got[tf], tf) for tf in ("15m", "30m", "1h")}
    NQ, TNX = yh("NQ=F"), yh("^TNX")
    F = {
      "15분 박스 하단 아래 마감": lambda t, L: (H["15m"].st(t) or {}).get("below" if L else "above"),
      "15분 이평 데드(롱)/골든(숏)": lambda t, L: (lambda x: x and x["tr"] is not None and x["tr"] != L)(H["15m"].st(t)),
      "1시간 이평 데드/골든": lambda t, L: (lambda x: x and x["tr"] is not None and x["tr"] != L)(H["1h"].st(t)),
      "15분 하단 아래 + 15분 데드": lambda t, L: (lambda x: x and x["tr"] is not None and x["tr"] != L and x["below" if L else "above"])(H["15m"].st(t)),
      "15분·30분·1시간 중 하나라도 하단 아래": lambda t, L: any((H[k].st(t) or {}).get("below" if L else "above") for k in H),
      "1시간 하단 아래 마감": lambda t, L: (H["1h"].st(t) or {}).get("below" if L else "above"),
      "최근 1시간(15분×4) -1% 이상 하락": lambda t, L: (lambda x: x and (x["r4"] <= -1.0 if L else x["r4"] >= 1.0))(H["15m"].st(t)),
      "최근 1시간 -0.5% 이상 하락": lambda t, L: (lambda x: x and (x["r4"] <= -0.5 if L else x["r4"] >= 0.5))(H["15m"].st(t)),
      "나스닥 직전 1시간 -0.3% 이하": lambda t, L: (lambda x: x and (x["pct"] <= -0.3 if L else x["pct"] >= 0.3))(ext(NQ, t)),
      "나스닥 직전 1시간 -0.15% 이하": lambda t, L: (lambda x: x and (x["pct"] <= -0.15 if L else x["pct"] >= 0.15))(ext(NQ, t)),
      "미 10년물 금리 직전 1시간 +0.03%p 이상": lambda t, L: (lambda x: x and (x["chg"] >= 0.03 if L else x["chg"] <= -0.03))(ext(TNX, t)),
    }
    pool = {}
    for tf in ("1m", "3m", "30m", "1h"):
        R = CAL[tf]["range"]; cs = got[tf]
        K.STEP = MS[tf] if tf != "1m" else 0
        S = K.Series(cs); ev = [e for e in K.range_events(cs, S) if cs[e["i"]]["t"] >= (SINCE1 if tf == "1m" else SINCE)]
        print("\n=== %s 역추세 (손절 박스폭 %d%%%s) 사건 %d" % (tf, R["sl"] * 100, " 상한 %.1f%%" % (R["scap"] * 100) if R.get("scap") else "", len(ev)))
        rows = []
        for e in ev:
            r, p = K.rsim(cs, e, R["sl"], K.T1, R.get("scap"))
            if r not in ("win", "stop", "open"): continue
            entry = e["base"] + (1 if e["up"] else -1) * K.ENTRY * e["W"]
            sr = K.scalp(cs, e["i"], entry, e["up"]); sp = {1: 0.32 - 0.08, -1: -0.32 - 0.08}.get(sr)
            t = cs[e["i"]]["t"]
            rows.append({"L": e["up"], "t": t, "p": p, "sp": sp, "f": {k: bool(f(t, e["up"])) for k, f in F.items()}})
        pool[tf] = rows
        for L in (True, False):
            rr = [x for x in rows if x["L"] == L]
            nm = "롱" if L else "숏(참고)"
            print(" %s 전체 %s | 최근3달 %s | 단타 %s" % (nm, agg([x["p"] for x in rr]), agg([x["p"] for x in rr if x["t"] >= RECENT]), agg([x["sp"] for x in rr])))
            for k in F:
                bl = [x for x in rr if x["f"][k]]; kp = [x for x in rr if not x["f"][k]]
                print("   %-34s 쉼 %s | 남김 %s | 최근3달 쉼 %s 남김 %s | 단타 쉼 %s" % (k, agg([x["p"] for x in bl]), agg([x["p"] for x in kp]),
                      agg([x["p"] for x in bl if x["t"] >= RECENT]), agg([x["p"] for x in kp if x["t"] >= RECENT]), agg([x["sp"] for x in bl])))
        sys.stdout.flush()
    print("\n=== 네 봉 합친 롱")
    allr = [x for tf in pool for x in pool[tf] if x["L"]]
    print(" 전체 %s | 최근3달 %s" % (agg([x["p"] for x in allr]), agg([x["p"] for x in allr if x["t"] >= RECENT])))
    for k in F:
        print("   %-34s 쉼 %s | 남김 %s | 최근3달 쉼 %s 남김 %s" % (k, agg([x["p"] for x in allr if x["f"][k]]), agg([x["p"] for x in allr if not x["f"][k]]),
              agg([x["p"] for x in allr if x["f"][k] and x["t"] >= RECENT]), agg([x["p"] for x in allr if not x["f"][k] and x["t"] >= RECENT])))
main()
