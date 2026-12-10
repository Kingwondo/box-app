#!/usr/bin/env python3
# 임시 측정 (12/10 이탈 경보): 봉별 상방 돌파 롱 / 하방 이탈 숏, 박스 창 20·30·60·120봉, 시장가(돌파 봉 다음 봉 시가)
import sys, os, time
sys.path.insert(0, os.path.dirname(__file__))
import calib as K
NOW = int(time.time() * 1000)
SINCE = int(time.mktime((2025, 6, 1, 0, 0, 0, 0, 0, 0))) * 1000
RECENT = int(time.mktime((2026, 9, 1, 0, 0, 0, 0, 0, 0))) * 1000
LAST30 = NOW - 30 * 86400000
WANT = {"1m": 270000, "3m": 260000, "5m": 160000, "15m": 54000, "30m": 27000, "1h": 13500}

def stats(rs):
    rs = [p for r, p in rs if r in ("win", "stop", "open")]
    if not rs: return None
    w = sum(1 for p in rs if p > 0); eq = pk = dd = 0.0
    for p in rs:
        eq += p * K.LEV * K.SEED; pk = max(pk, eq); dd = min(dd, eq - pk)
    return {"roi": sum(rs) / len(rs) * K.LEV, "wr": w / len(rs) * 100, "n": len(rs), "mdd": dd}
fmt = lambda s: "  —  " if not s else "%+6.1f%% 승%3.0f%% %4d건 낙폭%5.0f%%" % (s["roi"], s["wr"], s["n"], s["mdd"])

def events(cs, S, win):
    ev = []
    for i in range(max(win, 200), len(cs) - K.AHEAD - 1):
        if cs[i]["t"] < SINCE: continue
        b = S.box(i, win)
        if not b: continue
        W = b["hi"] - b["lo"]
        if W <= 0: continue
        c, p = cs[i], cs[i - 1]
        up = c["c"] > b["hi"] and p["c"] <= b["hi"]; dn = c["c"] < b["lo"] and p["c"] >= b["lo"]
        if not (up or dn): continue
        av = sum(cs[j]["v"] for j in range(i - 20, i)) / 20.0
        if av <= 0: continue
        ev.append({"i": i, "W": W, "wp": W / b["lo"] * 100, "edge": b["hi"] if up else b["lo"], "up": up,
                   "vr": c["v"] / av, "with": S.trend(i) == up, "t": c["t"]})
    return ev

def msim(cs, e, sx, sc):
    g = 1 if e["up"] else -1; W, edge = e["W"], e["edge"]
    entry = cs[e["i"] + 1]["o"]; sl = edge - g * sx * W
    if g * (entry - sl) <= 0: return ("skip", 0.0)
    if sc is not None: sl = entry - g * min(abs(entry - sl), sc * entry)
    tp = entry + g * min(abs(edge + g * K.BT1 * W - entry), K.TCAP * entry)
    win = abs(tp - entry) / entry * 100 - K.FEE; lose = -(abs(entry - sl) / entry * 100 + K.FEE)
    r = K.walk(cs, e["i"] + 1, e["up"], entry, sl, tp, False)
    return (r, win if r == "win" else (lose if r == "stop" else K.mtm(cs, e["i"] + 1, entry, g)))

def main():
    got = {tf: K.vision(tf, WANT[tf]) for tf in WANT}
    K.MIN1 = K.load_1m(SINCE)
    for tf in ["1m", "3m", "5m", "15m", "30m", "1h"]:
        cs = got[tf]; K.STEP = K.TFMS[tf] * 60000 if tf != "1m" else 0
        S = K.Series(cs)
        print("\n=== %s봉 %d개 (%s ~)" % (tf, len(cs), time.strftime("%Y-%m-%d", time.gmtime(max(cs[0]["t"], SINCE) / 1000))))
        best = {True: None, False: None}
        for win in (20, 30, 60, 120):
            ev = events(cs, S, win)
            for sx in (0.10, 0.20, 0.30, 0.40, 0.60):
                for sc in (None, 0.01, 0.006, 0.004):
                    res = [msim(cs, e, sx, sc) for e in ev]
                    for minw in (1.0, 1.5):
                        for vmin in (0.0, 1.5, 2.0):
                            for flt in ("with", "all"):
                                for up in (True, False):
                                    sel = lambda e, minw=minw, vmin=vmin, flt=flt, up=up: e["up"] == up and e["wp"] >= minw and e["vr"] >= vmin and (flt == "all" or e["with"])
                                    a = stats([r for e, r in zip(ev, res) if sel(e)])
                                    if not a or a["n"] < 60 or a["roi"] <= 0: continue
                                    rc = stats([r for e, r in zip(ev, res) if sel(e) and e["t"] >= RECENT])
                                    if not rc or rc["n"] < 15 or rc["roi"] <= 0: continue
                                    score = a["roi"] * a["n"] / max(-a["mdd"], 5)
                                    if best[up] is None or score > best[up][0]:
                                        best[up] = (score, win, sx, sc, minw, vmin, flt, a, rc,
                                                    stats([r for e, r in zip(ev, res) if sel(e) and e["t"] >= LAST30]))
        for up in (True, False):
            nm = "상방 돌파 롱" if up else "하방 이탈 숏"
            if not best[up]: print("  %s: 전체·최근3달 둘 다 플러스(60건·15건↑)인 조합 없음" % nm); continue
            _, win, sx, sc, minw, vmin, flt, a, rc, l30 = best[up]
            print("  %s | 박스 %d봉 폭 %.1f%%↑ 거래량 %.1f배 평균선 %s · 손절 박스폭 %d%% 상한 %s" % (nm, win, minw, vmin, "같은방향만" if flt == "with" else "무시", sx * 100, ("%.1f%%" % (sc * 100)) if sc else "없음"))
            print("     전체 %s | 최근3달 %s | 최근30일 %s" % (fmt(a), fmt(rc), fmt(l30)))
        sys.stdout.flush()
main()
