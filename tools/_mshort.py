#!/usr/bin/env python3
# 임시: 후보 규칙(짧은 박스 이탈 숏)을 오늘 OKX 실시간 봉에 대입
import sys, os, json, time, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
import calib as K
MAP = {"3m": "3m", "5m": "5m", "30m": "30m"}
RULE = {"3m": (30, 1.5, 1.5, 0.60, 0.01), "5m": (20, 1.5, 2.0, 0.20, 0.006), "30m": (60, 1.5, 1.5, 0.20, 0.01)}
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "kb"}), timeout=20); return json.loads(r.read())["data"]
kst = lambda ms: time.strftime("%m-%d %H:%M", time.gmtime(ms / 1000 + 9 * 3600))
for tf, (win, minw, vmin, sx, sc) in RULE.items():
    rows = get("https://www.okx.com/api/v5/market/candles?instId=BTC-USDT-SWAP&bar=%s&limit=300" % MAP[tf])
    for _ in range(2):
        rows += get("https://www.okx.com/api/v5/market/history-candles?instId=BTC-USDT-SWAP&bar=%s&limit=100&after=%s" % (MAP[tf], rows[-1][0]))
    cs = sorted([{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]), "l": float(r[3]), "c": float(r[4]), "v": float(r[5])} for r in rows], key=lambda c: c["t"])
    S = K.Series(cs); print("\n==", tf, "박스", win, "봉 · 폭", minw, "% · 거래량", vmin, "배 · 마지막", kst(cs[-1]["t"]), cs[-1]["c"])
    t0 = cs[-1]["t"] - 8 * 3600e3
    for i in range(210, len(cs) - 1):
        if cs[i]["t"] < t0: continue
        b = S.box(i, win)
        if not b: continue
        W = b["hi"] - b["lo"]; wp = W / b["lo"] * 100
        c, p = cs[i], cs[i - 1]
        dn, up = c["c"] < b["lo"] and p["c"] >= b["lo"], c["c"] > b["hi"] and p["c"] <= b["hi"]
        if not (dn or up): continue
        av = sum(cs[j]["v"] for j in range(i - 20, i)) / 20.0; vr = c["v"] / av if av else 0
        tr = S.trend(i); ok = wp >= minw and vr >= vmin and tr == up
        entry = cs[i + 1]["o"]; g = 1 if up else -1
        sl = b["lo" if dn else "hi"] - g * sx * W; sl = entry - g * min(abs(entry - sl), sc * entry)
        tp = entry + g * min(abs((b["hi"] if up else b["lo"]) + g * K.BT1 * W - entry), K.TCAP * entry)
        print("  %s %s 이탈 박스 %.0f-%.0f(폭 %.2f%%) 거래량 %.1f배 평균선 %s → %s  진입 %.0f 손절 %.0f 익절 %.0f" % (
            kst(cs[i + 1]["t"]), "하단" if dn else "상단", b["lo"], b["hi"], wp, vr, {True: "골든", False: "데드", None: "?"}[tr],
            "자리 O" if ok else "조건 미달", entry, sl, tp))
