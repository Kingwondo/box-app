#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""스윙 목표 상한 측정 (일회성). calib.py 와 같은 데이터·박스·진입·손절 규칙에서
1차 목표까지의 거리를 가격 기준 상한(cap)으로 자른 뒤 승률·1회 평균(50배 원금 대비)을 잰다.
결과는 표준출력으로만 낸다 (calib.json 은 건드리지 않음)."""
import sys, os, json
sys.path.insert(0, os.path.dirname(__file__))
import calib as C

CAPS = [0.008, 0.01, 0.015, 0.02, 0.03, None]   # 가격 기준 목표 상한 (None = 지금 규칙 그대로)

def rsim_cap(cs, e, sx, cap):
    g = 1 if e["up"] else -1
    base, W = e["base"], e["W"]
    entry = base + g * C.ENTRY * W
    sl = base - g * sx * W
    d = abs(base + g * C.T1 * W - entry)
    if cap is not None: d = min(d, cap * entry)
    t = entry + g * d
    win = d / entry * 100 - C.FEE
    lose = -(abs(entry - sl) / entry * 100 + C.FEE)
    for j in range(e["i"], min(e["i"] + C.AHEAD + 1, len(cs))):
        q = cs[j]
        if e["up"]:
            if q["l"] <= sl: return "stop", lose, win
            if q["h"] >= t: return "win", win, win
        else:
            if q["h"] >= sl: return "stop", lose, win
            if q["l"] <= t: return "win", win, win
    return "open", 0.0, win

def bsim_cap(cs, e, sx, cap):
    g = 1 if e["up"] else -1
    W, edge = e["W"], e["edge"]
    entry = edge - g * C.pullback(edge, W) / 4.0
    sl = edge - g * sx * W
    d = abs(edge + g * C.BT1 * W - entry)
    if cap is not None: d = min(d, cap * entry)
    tp = entry + g * d
    win = d / entry * 100 - C.FEE
    lose = -(abs(entry - sl) / entry * 100 + C.FEE)
    filled = False
    for j in range(e["i"] + 1, min(e["i"] + C.AHEAD + 1, len(cs))):
        q = cs[j]
        if not filled:
            if (q["l"] <= entry) if e["up"] else (q["h"] >= entry): filled = True
            else: continue
        if e["up"]:
            if q["l"] <= sl: return "stop", lose, win
            if q["h"] >= tp: return "win", win, win
        else:
            if q["h"] >= sl: return "stop", lose, win
            if q["l"] <= tp: return "win", win, win
    return ("open" if filled else "nofill"), 0.0, win

def score(rs):
    w = sum(1 for r in rs if r[0] == "win"); l = sum(1 for r in rs if r[0] == "stop")
    tot = w + l
    if tot == 0: return None
    s = sum(r[1] for r in rs if r[0] in ("win", "stop"))
    tg = sorted(r[2] for r in rs if r[0] in ("win", "stop"))
    sl = sorted(-r[1] for r in rs if r[0] == "stop")
    return {"n": tot, "wr": round(w / tot * 100), "roi": round(s / tot * C.LEV, 1),
            "tgt": round(tg[len(tg)//2] * C.LEV), "stop": round(sl[len(sl)//2] * C.LEV) if sl else None}

out = {}
for tf, nm in C.TFS:
    cs, src = C.fetch(tf)
    if not cs: print(nm, "데이터 없음"); continue
    S = C.Series(cs)
    rev, bev = C.range_events(cs, S), C.break_events(cs, S)
    out[tf] = {"bars": len(cs), "range": {}, "brk": {}}
    for cap in CAPS:
        key = "none" if cap is None else "%.1f" % (cap * 100)
        best = None
        for sx in C.RSTOPS:
            r = score([rsim_cap(cs, e, sx, cap) for e in rev])
            if r and r["n"] >= C.MINN and (best is None or r["roi"] > best["roi"]):
                r["sl"] = sx; best = r
        out[tf]["range"][key] = best
        best = None
        for sx in C.BSTOPS:
            for vmin in C.VOLS:
                r = score([bsim_cap(cs, e, sx, cap) for e in bev if e["vr"] >= vmin])
                if r and r["n"] >= C.MINN and (best is None or r["roi"] > best["roi"]):
                    r["sl"] = sx; r["vol"] = vmin; best = r
        out[tf]["brk"][key] = best
    print("=== %s봉 (%s %d봉)" % (nm, src, len(cs)), flush=True)
    for kind, kn in (("range", "역추세"), ("brk", "추세")):
        for key, r in out[tf][kind].items():
            print("  %s 상한 %s%%: %s" % (kn, key, ("승률 %d%% · 1회 평균 %+.1f%% · %d건 · 목표 중앙 +%d%% · 손절 중앙 -%s%%" % (r["wr"], r["roi"], r["n"], r["tgt"], r["stop"])) if r else "표본 부족/플러스 없음"), flush=True)
print("JSON " + json.dumps(out, ensure_ascii=False))
