#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""손절 크기 측정 (일회성). calib.py 규칙 + 1차 목표 1% 상한(TCAP) 그대로, 손절만 바꿔 본다.
손절 = 박스폭 기준(지금) 또는 그 거리를 가격 상한으로 자른 것.
계좌 기준: 교차·진입 시드 = 총 시드의 10%·50배 → 1회 계좌 손익 = 원금 대비 % × 0.1"""
import sys, os, json
sys.path.insert(0, os.path.dirname(__file__))
import calib as C

SCAPS = [None, 0.05, 0.03, 0.02, 0.015]
SEED = 0.10

def run_trade(cs, i0, entry, sl, tp, up, need_fill):
    filled = not need_fill
    for j in range(i0, min(i0 + C.AHEAD + 1, len(cs))):
        q = cs[j]
        if not filled:
            if (q["l"] <= entry) if up else (q["h"] >= entry): filled = True
            else: continue
        if up:
            if q["l"] <= sl: return "stop"
            if q["h"] >= tp: return "win"
        else:
            if q["h"] >= sl: return "stop"
            if q["l"] <= tp: return "win"
    return "open" if filled else "nofill"

def levels(entry, raw_sl, raw_t, g, scap):
    d = abs(raw_t - entry); d = min(d, C.TCAP * entry)
    tp = entry + g * d
    s = abs(entry - raw_sl)
    if scap is not None: s = min(s, scap * entry)
    return entry - g * s, tp, d / entry * 100 - C.FEE, -(s / entry * 100 + C.FEE)

def stats(res):
    rs = [r for r in res if r[0] in ("win", "stop")]
    if len(rs) < C.MINN: return None
    w = sum(1 for r in rs if r[0] == "win")
    m = [r[1] * C.LEV for r in rs]                    # 원금 대비 %
    acc = [x * SEED for x in m]                        # 계좌 대비 %
    eq = pk = dd = 0.0; streak = mx = 0
    for r, a in zip(rs, acc):
        eq += a; pk = max(pk, eq); dd = min(dd, eq - pk)
        streak = streak + 1 if r[0] == "stop" else 0; mx = max(mx, streak)
    losses = sorted(-x for r, x in zip(rs, m) if r[0] == "stop")
    return {"n": len(rs), "wr": round(w / len(rs) * 100), "roi": round(sum(m) / len(m), 1),
            "stopM": round(losses[len(losses) // 2]) if losses else 0,
            "stopA": round(losses[len(losses) // 2] * SEED, 1) if losses else 0,
            "mdd": round(dd, 1), "streak": mx, "accSum": round(sum(acc), 1)}

out = {}
for tf, nm in C.TFS:
    if tf not in ("1h", "4h", "1d"): continue
    cs, src = C.fetch(tf)
    S = C.Series(cs)
    rev, bev = C.range_events(cs, S), C.break_events(cs, S)
    print("=== %s봉 (%s %d봉) · 역추세 %d건 · 추세 %d건" % (nm, src, len(cs), len(rev), len(bev)), flush=True)
    out[tf] = {}
    for scap in SCAPS:
        key = "box" if scap is None else "%.1f" % (scap * 100)
        best = None
        for sx in C.RSTOPS:
            res = []
            for e in rev:
                g = 1 if e["up"] else -1
                entry = e["base"] + g * C.ENTRY * e["W"]
                sl, tp, win, lose = levels(entry, e["base"] - g * sx * e["W"], e["base"] + g * C.T1 * e["W"], g, scap)
                r = run_trade(cs, e["i"], entry, sl, tp, e["up"], False)
                res.append((r, win if r == "win" else lose))
            st = stats(res)
            if st and (best is None or st["roi"] > best["roi"]): st["sl"] = sx; best = st
        out[tf]["range_" + key] = best
        bb = None
        for sx in C.BSTOPS:
            for vmin in C.VOLS:
                res = []
                for e in bev:
                    if e["vr"] < vmin: continue
                    g = 1 if e["up"] else -1
                    entry = e["edge"] - g * C.pullback(e["edge"], e["W"]) / 4.0
                    sl, tp, win, lose = levels(entry, e["edge"] - g * sx * e["W"], e["edge"] + g * C.BT1 * e["W"], g, scap)
                    r = run_trade(cs, e["i"] + 1, entry, sl, tp, e["up"], True)
                    res.append((r, win if r == "win" else lose))
                st = stats(res)
                if st and (bb is None or st["roi"] > bb["roi"]): st["sl"] = sx; st["vol"] = vmin; bb = st
        out[tf]["brk_" + key] = bb
        for k, kn in (("range_" + key, "역추세"), ("brk_" + key, "추세")):
            r = out[tf][k]
            lab = "박스폭 기준(지금)" if scap is None else "가격 %s%% 상한" % key
            print("  %s 손절 %s: %s" % (kn, lab, ("승률 %d%% · 1회 원금 %+.1f%% · %d건 · 손절 1회 원금 -%d%% = 계좌 -%.1f%% · 최대 낙폭 계좌 %.1f%% · 연속 손절 최대 %d번 · 누적 계좌 %+.1f%%" % (
                r["wr"], r["roi"], r["n"], r["stopM"], r["stopA"], r["mdd"], r["streak"], r["accSum"])) if r else "표본 부족"), flush=True)
print("JSON " + json.dumps(out, ensure_ascii=False))
