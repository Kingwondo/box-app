#!/usr/bin/env python3
# 임시 측정 (12/10 빅숏 질문): 짧은 박스 이탈(시장가) 숏·롱 + 급락 중 역추세 롱 거르기
import sys, os, time
sys.path.insert(0, os.path.dirname(__file__))
import calib as K

SINCE = int(time.mktime((2025, 6, 1, 0, 0, 0, 0, 0, 0))) * 1000
RECENT = int(time.mktime((2026, 9, 1, 0, 0, 0, 0, 0, 0))) * 1000
LAST30 = int(time.time() * 1000) - 30 * 86400000
WANT = {"3m": 260000, "5m": 160000, "15m": 54000, "30m": 27000}

def stats(rs):
    rs = [p for r, p in rs if r in ("win", "stop", "open")]
    if not rs: return None
    w = sum(1 for p in rs if p > 0)
    eq = pk = dd = 0.0
    for p in rs:
        eq += p * K.LEV * K.SEED; pk = max(pk, eq); dd = min(dd, eq - pk)
    return {"roi": sum(rs) / len(rs) * K.LEV, "wr": w / len(rs) * 100, "n": len(rs), "mdd": dd}

def fmt(s):
    return "  —  " if not s else "%+6.1f%% 승%3.0f%% %4d건 낙폭%5.0f%%" % (s["roi"], s["wr"], s["n"], s["mdd"])

def sbreak(cs, S, win, minw):
    ev = []
    for i in range(max(win, 200), len(cs) - K.AHEAD - 1):
        b = S.box(i, win)
        if not b: continue
        W = b["hi"] - b["lo"]
        if W <= 0 or W / b["lo"] * 100 < minw: continue
        c, p = cs[i], cs[i - 1]
        up, dn = c["c"] > b["hi"], c["c"] < b["lo"]
        if not (up or dn): continue
        if up and p["c"] > b["hi"]: continue
        if dn and p["c"] < b["lo"]: continue
        av = sum(cs[j]["v"] for j in range(i - 20, i)) / 20.0
        if av <= 0: continue
        ev.append({"i": i, "W": W, "edge": b["hi"] if up else b["lo"], "up": up, "vr": c["v"] / av,
                   "with": S.trend(i) == up, "t": c["t"]})
    return ev

def msim(cs, e, sx, sc):
    """돌파 봉 마감 뒤 다음 봉 시가로 시장가 진입 (회원 방식)"""
    g = 1 if e["up"] else -1
    W, edge = e["W"], e["edge"]
    entry = cs[e["i"] + 1]["o"]
    sl = edge - g * sx * W
    if g * (entry - sl) <= 0: return ("skip", 0.0)
    if sc is not None: sl = entry - g * min(abs(entry - sl), sc * entry)
    tp = entry + g * min(abs(edge + g * K.BT1 * W - entry), K.TCAP * entry)
    win = abs(tp - entry) / entry * 100 - K.FEE
    lose = -(abs(entry - sl) / entry * 100 + K.FEE)
    r = K.walk(cs, e["i"] + 1, e["up"], entry, sl, tp, False)
    return (r, win if r == "win" else (lose if r == "stop" else K.mtm(cs, e["i"] + 1, entry, g)))

def part(ev, res, f):
    return [r for e, r in zip(ev, res) if f(e)]

def main():
    got = {tf: K.vision(tf, WANT[tf]) for tf in WANT}
    for tf in got: got[tf] = [c for c in got[tf] if c["t"] >= SINCE - 300 * K.TFMS[tf] * 60000]
    K.MIN1 = K.load_1m(SINCE)
    print("1분봉", len(K.MIN1[0]))
    for tf in ["5m", "15m", "30m", "3m"]:
        cs = got[tf]; K.STEP = K.TFMS[tf] * 60000
        S = K.Series(cs)
        print("\n=== %s봉 %d개 (%s ~)  ※ 시장가 진입, 익절 1차 가격 1%% 상한, 60봉 안 결판 안 나면 끝 종가 정리" % (tf, len(cs), time.strftime("%Y-%m-%d", time.gmtime(cs[0]["t"] / 1000))))
        for win in (20, 30, 40, 60):
            for minw in (0.5, 1.0, 1.5):
                ev = sbreak(cs, S, win, minw)
                best = None
                for sx in (0.10, 0.20, 0.30, 0.40, 0.60):
                    for sc in (None, 0.01, 0.006, 0.004):
                        res = [msim(cs, e, sx, sc) for e in ev]
                        for vmin in (0.0, 1.5, 2.0):
                            for flt in ("with", "all"):
                                sel = lambda e, vmin=vmin, flt=flt: e["vr"] >= vmin and (flt == "all" or e["with"]) and e["t"] >= SINCE
                                a = stats(part(ev, res, sel))
                                if not a or a["n"] < 60 or a["roi"] <= 0: continue
                                rc = stats(part(ev, res, lambda e: sel(e) and e["t"] >= RECENT))
                                score = a["roi"] * a["n"] / max(-a["mdd"], 5)
                                if rc and rc["roi"] > 0 and (best is None or score > best[0]):
                                    best = (score, sx, sc, vmin, flt, res, sel)
                if not best:
                    print("  박스 %d봉 최소폭 %.1f%%: 전체·최근3달 둘 다 플러스인 조합 없음 (사건 %d)" % (win, minw, len(ev))); continue
                _, sx, sc, vmin, flt, res, sel = best
                print("  박스 %d봉 최소폭 %.1f%% | 손절 박스폭 %d%% 상한 %s 거래량 %.1f배 평균선 %s" % (win, minw, sx * 100, ("%.1f%%" % (sc * 100)) if sc else "없음", vmin, "같은방향만" if flt == "with" else "무시"))
                for nm, f in (("전체", lambda e: True), ("최근3달", lambda e: e["t"] >= RECENT), ("최근30일", lambda e: e["t"] >= LAST30)):
                    print("     %-7s 숏 %s | 롱 %s | 합 %s" % (nm,
                        fmt(stats(part(ev, res, lambda e: sel(e) and f(e) and not e["up"]))),
                        fmt(stats(part(ev, res, lambda e: sel(e) and f(e) and e["up"]))),
                        fmt(stats(part(ev, res, lambda e: sel(e) and f(e))))))
        # 역추세(앱 설정) 롱·숏을 '직전 급변' 여부로 나눠보기
        app = {"3m": (0.30, 0.02), "30m": (0.10, None), "5m": (0.10, None), "15m": (0.10, None)}[tf]
        rev = [dict(e, t=cs[e["i"]]["t"]) for e in K.range_events(cs, S) if cs[e["i"]]["t"] >= SINCE]
        rr = [K.rsim(cs, e, app[0], K.T1, app[1]) for e in rev]
        def mv(e, k): j = e["i"] - 1; return (cs[j]["c"] / cs[j - k]["c"] - 1) * 100
        print("  역추세(앱 설정 손절 %d%%) 직전 12봉 움직임으로 나눔:" % (app[0] * 100))
        for th in (0.5, 1.0, 1.5):
            for nm, f in (("전체", lambda e: True), ("최근3달", lambda e: e["t"] >= RECENT)):
                print("     %s 롱: 급락(-%.1f%%↓) %s | 그 외 %s   숏: 급등(+%.1f%%↑) %s | 그 외 %s" % (nm, th,
                    fmt(stats(part(rev, rr, lambda e: f(e) and e["up"] and mv(e, 12) <= -th))),
                    fmt(stats(part(rev, rr, lambda e: f(e) and e["up"] and mv(e, 12) > -th))), th,
                    fmt(stats(part(rev, rr, lambda e: f(e) and not e["up"] and mv(e, 12) >= th))),
                    fmt(stats(part(rev, rr, lambda e: f(e) and not e["up"] and mv(e, 12) < th)))))
        sys.stdout.flush()

main()
