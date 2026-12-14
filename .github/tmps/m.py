#!/usr/bin/env python3
# 임시 측정 (12/14): 5분·15분 방향 단타 후보. 끝나면 지움.
# 1분봉으로 전부 다시 만든다(5분·15분·1시간·4시간). 신호는 봉 마감에서 보고, 진입은 다음 1분 시가(시장가).
# 진입 뒤 1분봉 경로로 익절·손절(같은 분에 둘 다면 손절), 보유 한도 넘으면 그 시각 종가로 정리.
# 수수료 왕복 0.08% (50배 원금 4%) 포함, 원금 대비 1회 평균. 한 설정 안에서는 거래가 겹치지 않게(진행 중엔 새 신호 무시).
import sys, os, time, datetime as dt
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "tools"))
import calib as K

LEV, FEE = 50, 0.08
def ms(y, m, d=1): return int(dt.datetime(y, m, d, tzinfo=dt.timezone.utc).timestamp() * 1000)
START, PICK_END, NOW30 = ms(2025, 5, 1), ms(2026, 9, 1), None

def load():
    rows = []
    y, m = 2025, 5
    today = dt.datetime.utcnow().date()
    while (y, m) <= (today.year, today.month):
        r = None
        if (y, m) != (today.year, today.month):
            r = K._zip_rows("%s/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-%04d-%02d.zip" % (K.VISION, y, m))
        if r is None:
            r, d = [], dt.date(y, m, 1)
            while d.month == m and d < today:
                r += K._zip_rows("%s/daily/klines/BTCUSDT/1m/BTCUSDT-1m-%s.zip" % (K.VISION, d.isoformat())) or []
                d += dt.timedelta(days=1)
        rows += r
        m += 1
        if m == 13: y, m = y + 1, 1
    rows.sort(key=lambda c: c["t"])
    T = np.array([c["t"] for c in rows], dtype=np.int64)
    keep = np.concatenate([[True], T[1:] > T[:-1]])
    A = {k: np.array([c[k] for c in rows], dtype=float)[keep] for k in "ohlcv"}
    A["t"] = T[keep]
    return A

def agg(A, mins):
    """1분봉 → mins분봉 (시각 정렬). 빈 칸 있는 봉은 그대로 묶는다."""
    st = mins * 60000
    g = A["t"] // st
    idx = np.flatnonzero(np.concatenate([[True], g[1:] != g[:-1]]))
    end = np.concatenate([idx[1:], [len(g)]])
    B = {"t": g[idx] * st, "o": A["o"][idx], "c": A["c"][end - 1],
         "h": np.maximum.reduceat(A["h"], idx), "l": np.minimum.reduceat(A["l"], idx),
         "v": np.add.reduceat(A["v"], idx), "i0": idx, "step": st}
    return B

def sma(x, n):
    c = np.cumsum(np.insert(x, 0, 0.0)); out = np.full(len(x), np.nan)
    out[n - 1:] = (c[n:] - c[:-n]) / n; return out
def ema(x, n):
    a = 2 / (n + 1); out = np.empty(len(x)); out[0] = x[0]
    for i in range(1, len(x)): out[i] = out[i - 1] + a * (x[i] - out[i - 1])
    return out
def adx(B, N=14):
    h, l, c = B["h"], B["l"], B["c"]; n = len(c); out = np.full(n, np.nan)
    tr = pd = nd = 0.0; a = None
    for k in range(1, n):
        t = max(h[k] - l[k], abs(h[k] - c[k - 1]), abs(l[k] - c[k - 1]))
        u, d = h[k] - h[k - 1], l[k - 1] - l[k]
        p = u if (u > d and u > 0) else 0.0; m = d if (d > u and d > 0) else 0.0
        if k <= N: tr += t; pd += p; nd += m; continue
        tr = tr - tr / N + t; pd = pd - pd / N + p; nd = nd - nd / N + m
        pdi = 100 * pd / tr if tr else 0; ndi = 100 * nd / tr if tr else 0
        dx = 100 * abs(pdi - ndi) / (pdi + ndi) if (pdi + ndi) else 0
        a = dx if a is None else (a * (N - 1) + dx) / N
        out[k] = a
    return out
def roll(x, n, f):
    from numpy.lib.stride_tricks import sliding_window_view as sw
    out = np.full(len(x), np.nan); out[n - 1:] = f(sw(x, n), axis=1); return out

def htf_at(H, tsig):
    """신호 시각 tsig 에 이미 마감된 상위봉 인덱스"""
    return np.searchsorted(H["t"] + H["step"], tsig, side="right") - 1

TPS = [0.4, 0.6, 1.0, 1.5]
SLS = [0.3, 0.5, 0.8]
HOLDS = [6, 12, 24]

def first_hits(A, e_idx, up, hmax):
    """e_idx 분 시가로 진입. 각 익절·손절 폭이 처음 닿는 분(진입분=0), 없으면 큰 수"""
    n = len(A["o"]); e = A["o"][e_idx]
    big = 10 ** 6
    ftp = {p: np.full(len(e_idx), big) for p in TPS}; fsl = {p: np.full(len(e_idx), big) for p in SLS}
    for k in range(hmax):
        j = np.minimum(e_idx + k, n - 1)
        hi, lo = A["h"][j], A["l"][j]
        fav = (hi / e - 1) * 100 if up else (1 - lo / e) * 100
        adv = (1 - lo / e) * 100 if up else (hi / e - 1) * 100
        for p in TPS:
            m = (ftp[p] == big) & (fav >= p); ftp[p][m] = k
        for p in SLS:
            m = (fsl[p] == big) & (adv >= p); fsl[p][m] = k
    return e, ftp, fsl

def run_tf(A, tfm, H1, H4):
    B = agg(A, tfm); n = len(B["c"])
    o, h, l, c, v = B["o"], B["h"], B["l"], B["c"], B["v"]
    body = np.abs(c - o); uw = h - np.maximum(o, c); lw = np.minimum(o, c) - l
    ldom = (lw >= body) & (lw >= 2 * uw) & (lw > 0)
    udom = (uw >= body) & (uw >= 2 * lw) & (uw > 0)
    e20 = ema(c, 20)
    vr = v / np.concatenate([[np.nan], sma(v, 20)[:-1]])
    tsig = B["t"] + B["step"]                      # 봉 마감 시각
    e_idx = np.searchsorted(A["t"], tsig)          # 다음 1분 시가
    ok = e_idx < len(A["t"]) - 1
    e_idx = np.minimum(e_idx, len(A["t"]) - 1)
    j1, j4 = htf_at(H1, tsig), htf_at(H4, tsig)
    tr1 = H1["tr"][np.maximum(j1, 0)]; tr4 = H4["tr"][np.maximum(j4, 0)]
    ax1 = H1["adx"][np.maximum(j1, 0)]
    out = []
    for BN in (36, 120):
        hi = roll(h, BN, np.max); lo = roll(l, BN, np.min)
        wd = (hi - lo) / c * 100; pos = (c - lo) / (hi - lo)
        nl = roll(ldom.astype(float), 6, np.sum); nu = roll(udom.astype(float), 6, np.sum)
        S = {}
        base = ok & (wd >= 0.6) & np.isfinite(pos)
        if False: S["박스%d 끝 되돌림꼬리" % BN] = (base & (pos <= 0.15) & ldom, base & (pos >= 0.85) & udom)
        if False: S["박스%d 아래쪽 꼬리반복(6봉중3)" % BN] = (base & (pos <= 0.4) & (nl >= 3), base & (pos >= 0.6) & (nu >= 3))
        if BN == 36:
            # 2차: 따라가는 단타 (움직이는 쪽으로)
            h12 = np.concatenate([[np.nan], roll(h, 12, np.max)[:-1]]); l12 = np.concatenate([[np.nan], roll(l, 12, np.min)[:-1]])
            S["12봉 고저 돌파+거래량1.5배"] = (ok & (c > h12) & (vr >= 1.5), ok & (c < l12) & (vr >= 1.5))
            up3 = (c > o) & np.roll(c > o, 1) & np.roll(c > o, 2); dn3 = (c < o) & np.roll(c < o, 1) & np.roll(c < o, 2)
            S["3봉 연속 같은색"] = (ok & up3, ok & dn3)
            d = np.diff(c, prepend=c[0]); g = np.where(d > 0, d, 0.0); q = np.where(d < 0, -d, 0.0)
            ag, aq = ema(g, 27), ema(q, 27); rsi = 100 - 100 / (1 + ag / np.maximum(aq, 1e-12))
            S["RSI14 30/70 되돌림"] = (ok & (np.roll(rsi, 1) < 30) & (rsi >= 30), ok & (np.roll(rsi, 1) > 70) & (rsi <= 70))
        if False:
            pb = ok & np.isfinite(e20)
            S["20선 눌림 되돌림"] = (pb & (l <= e20) & (c > e20) & (c > o), pb & (h >= e20) & (c < e20) & (c < o))
            S["거래량1.5배 꼬리"] = (ok & (vr >= 1.5) & ldom, ok & (vr >= 1.5) & udom)
        for name, (sL, sS) in S.items():
            for L, sig in ((True, sL), (False, sS)):
                F = {"조건없음": sig,
                     "1h추세같음": sig & (tr1 == L),
                     "1h·4h둘다같음": sig & (tr1 == L) & (tr4 == L),
                     "1h횡보(ADX<20)": sig & (ax1 < 20)}
                if not name.startswith("박스"):
                    F.pop("1h횡보(ADX<20)")
                for fn, m in F.items():
                    ii = np.flatnonzero(m & (B["t"] >= START + 30 * 86400000))
                    if len(ii) < 40: continue
                    out.append((tfm, name, L, fn, ii))
    return B, e_idx, out

def evaluate(A, B, e_idx, tfm, cands, now_ms):
    hmax = max(HOLDS) * tfm
    res = []
    cache = {}
    for (tf, name, L, fn, ii) in cands:
        key = (L,)
        if key not in cache:
            allidx = np.arange(len(B["c"]))
            cache[key] = first_hits(A, e_idx[allidx], L, hmax)
        e, ftp, fsl = cache[key]
        cl = A["c"]
        for tp in TPS:
            for sl in SLS:
                for hb in HOLDS:
                    hm = hb * tfm
                    a, b = ftp[tp][ii], fsl[sl][ii]
                    k_end = np.minimum(np.minimum(a, b), hm - 1)
                    win = (a < b) & (a < hm); lose = (b <= a) & (b < hm)
                    xi = np.minimum(e_idx[ii] + hm - 1, len(cl) - 1)
                    tmo = (cl[xi] / e[ii] - 1) * 100 * (1 if L else -1)
                    pr = np.where(win, tp, np.where(lose, -sl, tmo))
                    # 겹침 없이: 앞 거래가 끝난 뒤 신호만
                    endm = e_idx[ii] + k_end
                    keep = np.zeros(len(ii), bool); last = -1
                    for q in range(len(ii)):
                        if e_idx[ii][q] > last:
                            keep[q] = True; last = endm[q]
                    roi = (pr[keep] - FEE) * LEV
                    tt = B["t"][ii][keep]
                    def st(msk):
                        r = roi[msk]
                        return (r.mean() if len(r) else np.nan, (r > 0).mean() * 100 if len(r) else np.nan, len(r))
                    res.append(dict(tf=tf, name=name, L=L, fn=fn, tp=tp, sl=sl, hb=hb,
                                    A=st(tt < PICK_END), Bq=st(tt >= PICK_END), C=st(tt >= now_ms - 30 * 86400000),
                                    W=st(tt > 0)))
    return res

def fmt(s):
    m, w, n = s
    return "    —            " if n == 0 else "%+5.1f%% 승%3.0f%% %4d건" % (m, w, n)

def main():
    t0 = time.time()
    A = load()
    print("1분봉 %d개 %s ~ %s, %.0f초" % (len(A["t"]), dt.datetime.utcfromtimestamp(A["t"][0] / 1000),
          dt.datetime.utcfromtimestamp(A["t"][-1] / 1000), time.time() - t0), file=sys.stderr)
    now_ms = int(A["t"][-1])
    H1 = agg(A, 60); H4 = agg(A, 240)
    for H in (H1, H4):
        H["tr"] = np.where(np.isfinite(sma(H["c"], 200)), sma(H["c"], 50) > sma(H["c"], 200), None)
    H1["adx"] = adx(H1)
    print("측정: 1분봉으로 만든 5분·15분봉, 2025-06~. 고르기=2025-06~2026-08, 확인=2026-09~%s, 최근30일." %
          dt.datetime.utcfromtimestamp(now_ms / 1000).date())
    print("진입=신호 봉 마감 다음 1분 시가(시장가), 1분봉 경로로 익절·손절(같은 분 둘 다면 손절), 보유 한도 넘으면 종가 정리.")
    print("수수료 왕복 0.08%(50배 원금 4%) 포함, 원금 대비 1회 평균. 거래 안 겹침.\n")
    allres = []
    for tfm in (5, 15):
        B, e_idx, cands = run_tf(A, tfm, H1, H4)
        r = evaluate(A, B, e_idx, tfm, cands, now_ms)
        allres += r
        print("%d분 후보 %d개 설정 %d개 (%.0f초)" % (tfm, len(cands), len(r), time.time() - t0), file=sys.stderr)
    for tfm in (5, 15):
        R = [x for x in allres if x["tf"] == tfm]
        for L in (True, False):
            S = [x for x in R if x["L"] == L and x["A"][2] >= 60]
            S.sort(key=lambda x: -x["A"][0])
            print("=== %d분 %s — 고르기 상위 15 (60건↑) → 확인 구간" % (tfm, "롱" if L else "숏"))
            for x in S[:15]:
                print("  %-26s %-14s 익%.1f/손%.1f/%2d봉 | 고르기 %s | 확인 %s | 30일 %s" % (
                    x["name"], x["fn"], x["tp"], x["sl"], x["hb"], fmt(x["A"]), fmt(x["Bq"]), fmt(x["C"])))
            both = [x for x in S if x["A"][0] > 0 and x["Bq"][2] >= 30 and x["Bq"][0] > 0]
            print("  · 고르기 플러스 %d개, 그중 확인도 플러스(30건↑) %d개" % (sum(1 for x in S if x["A"][0] > 0), len(both)))
            both.sort(key=lambda x: -(min(x["A"][0], x["Bq"][0])))
            for x in both[:12]:
                print("    ✓ %-26s %-14s 익%.1f/손%.1f/%2d봉 | 고르기 %s | 확인 %s | 30일 %s | 전체 %s" % (
                    x["name"], x["fn"], x["tp"], x["sl"], x["hb"], fmt(x["A"]), fmt(x["Bq"]), fmt(x["C"]), fmt(x["W"])))
            print()
    print("총 %.0f초" % (time.time() - t0), file=sys.stderr)

def swing_inverse(A, H1, H4, now_ms):
    """지금 앱(main)의 스윙 자리: 최근 14일·30일 성적과 '정반대로 같은 폭 익절·손절' 했을 때.
    반대 = 원래 손절 자리가 익절, 익절 자리가 손절 → 가격 손익이 부호만 바뀌고 수수료는 한 번 더 → 원금 대비 = −원래 − 8%."""
    import json
    CAL = json.load(open("calib.json"))["tf"]
    K.MIN1 = (A["t"].tolist(), A["h"].tolist(), A["l"].tolist())
    print("=== 지금 앱 스윙 자리 최근 성적 vs 반대로 했을 때 (calib.json 그대로, 1·3분 역추세·4시간·1일 제외 = 킹의 추천과 같음)")
    print("    PR50근사 = 1시간·4시간 이평 둘 다 진입 방향일 때만 (꼬리 조건은 빼고 근사)")
    def tr(H, t, L):
        j = np.searchsorted(H["t"] + H["step"], t, side="right") - 1
        return j >= 0 and H["tr"][j] == L
    tot = {d: {"o": [], "inv": [], "pr50": []} for d in (14, 30)}
    for tfm, tf in ((5, "5m"), (15, "15m"), (30, "30m"), (60, "1h")):
        B = agg(A, tfm)
        cs = [{"t": int(B["t"][i]), "o": B["o"][i], "h": B["h"][i], "l": B["l"][i], "c": B["c"][i], "v": B["v"][i]}
              for i in range(len(B["t"]) - 1)]          # 마지막(미완성) 봉 뺌
        cs = cs[-(K.WIN + 200 + 30 * 1440 // tfm + K.AHEAD + 400):]
        K.STEP = tfm * 60000; S = K.Series(cs)
        for mode in ("range", "brk"):
            R = CAL[tf].get(mode)
            if not R or not (R.get("roi", 0) > 0 and R.get("n", 0) >= 30): continue
            if mode == "range":
                ev = K.range_events(cs, S)
            else:
                ev = [e for e in K.break_events(cs, S) if e["with"] and e["vr"] >= R.get("vol", 0)]
            for d in (14, 30):
                since = now_ms - d * 86400000
                rr = []
                for e in ev:
                    t = cs[e["i"]]["t"]
                    if t < since: continue
                    if mode == "range": r, p = K.rsim(cs, e, R["sl"], K.T1, R.get("scap"))
                    else: r, p = K.bsim(cs, e, R["sl"], R.get("scap"))
                    if r not in ("win", "stop", "open"): continue
                    tsig = t + tfm * 60000
                    rr.append((e["up"], p, tr(H1, tsig, e["up"]) and tr(H4, tsig, e["up"])))
                for L in (True, False):
                    x = [p for u, p, _ in rr if u == L]
                    if not x: continue
                    inv = [-p - 2 * FEE for p in x]; p5 = [p for u, p, g in rr if u == L and g]
                    tot[d]["o"] += x; tot[d]["inv"] += inv; tot[d]["pr50"] += p5
                    print("  %d일 %-4s %-4s %s | 원래 %s | 반대 %s | PR50근사 %s" % (d, tf, {"range": "역추세", "brk": "추세"}[mode],
                          "롱" if L else "숏", fmt3(x), fmt3(inv), fmt3(p5)))
    for d in (14, 30):
        print("  ▶ %d일 합계: 원래 %s | 반대 %s | PR50근사 %s" % (d, fmt3(tot[d]["o"]), fmt3(tot[d]["inv"]), fmt3(tot[d]["pr50"])))
    print()

def fmt3(ps):
    if not ps: return "    —            "
    r = np.array(ps) * LEV
    return "%+5.1f%% 승%3.0f%% %4d건" % (r.mean(), (r > 0).mean() * 100, len(r))

if __name__ == "__main__":
    main()
