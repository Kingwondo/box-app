#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
비트코인 4시간봉 숫자 뽑기 — '오늘의 꿀팁' 4시간봉 분석의 재료.

글은 사람이(예약 작업의 Claude가) 쓰고, 가격대는 반드시 이 스크립트가 낸 숫자만 씁니다.
기억이나 기사에서 가져온 가격을 쓰지 않습니다.

사용법:  python3 tools/ta4h.py            → 표준출력에 JSON
        python3 tools/ta4h.py --write    → brief.json 의 ta4h 를 정해진 문장틀로 채움 (GitHub Actions 가 4시간마다 실행)
시세 순서: 바이낸스 선물 → 바이비트 선물 → OKX 선물 → 크라켄 현물 → 코인베이스 현물
(GitHub Actions 미국 서버에서는 바이낸스 451 등으로 막혀 보통 크라켄 현물이 쓰입니다. src 에 그렇게 적힙니다)

벽(지지·저항)은 회원 앱과 같은 규칙입니다:
  좌우 2봉보다 높은/낮은 봉 = 피벗, 봉 범위 중앙값 x2.5 (0.35~1.5%) 안의 피벗을 한 묶음,
  묶음 대표가 = 중앙값, 터치 = 개수.
"""

import json, statistics, sys, time, urllib.request

UA = {"User-Agent": "kingsbox-ta4h"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def binance():
    k = get("https://fapi.binance.com/fapi/v1/klines?symbol=BTCUSDT&interval=4h&limit=200")
    return [(int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])) for x in k], "바이낸스 선물 BTCUSDT"


def bybit():
    j = get("https://api.bybit.com/v5/market/kline?category=linear&symbol=BTCUSDT&interval=240&limit=200")
    k = list(reversed(j["result"]["list"]))
    return [(int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])) for x in k], "바이비트 선물 BTCUSDT"


def okx():
    j = get("https://www.okx.com/api/v5/market/candles?instId=BTC-USDT-SWAP&bar=4H&limit=200")
    k = list(reversed(j["data"]))
    return [(int(x[0]), float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[5])) for x in k], "OKX 선물 BTC-USDT-SWAP"


def kraken():
    j = get("https://api.kraken.com/0/public/OHLC?pair=XBTUSD&interval=240")
    k = list(j["result"].values())[0][-200:]
    return [(int(x[0]) * 1000, float(x[1]), float(x[2]), float(x[3]), float(x[4]), float(x[6])) for x in k], "크라켄 현물 XBTUSD (선물 아님)"


def coinbase():
    k = get("https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=3600")
    k = sorted(k)                                   # [time, low, high, open, close, volume]
    out = []
    for i in range(len(k)):
        t = k[i][0]
        if t % 14400:
            continue
        g = [x for x in k if t <= x[0] < t + 14400]
        if len(g) < 1:
            continue
        out.append((t * 1000, g[0][3], max(x[2] for x in g), min(x[1] for x in g), g[-1][4], sum(x[5] for x in g)))
    return out, "코인베이스 현물 BTC-USD (선물 아님)"


def candles():
    errs = []
    for fn in (binance, bybit, okx, kraken, coinbase):
        try:
            c, src = fn()
            if len(c) >= 130:
                return c, src
            errs.append("%s: %d개뿐" % (fn.__name__, len(c)))
        except Exception as e:                                   # noqa: BLE001
            errs.append("%s: %s" % (fn.__name__, e))
    print(json.dumps({"error": "시세를 못 받았습니다", "detail": errs}, ensure_ascii=False))
    sys.exit(1)


def K(p):
    return "%.1fK" % (p / 1000.0)


def write_brief(o):
    """정해진 문장틀로 ta4h 를 만든다. 확정형·매수/매도 단어 없이, 숫자는 o 에서만."""
    p = o["price"]; m = o["ma"]; ch = o["chg_24h_pct"]
    r = o["resist"]; s = o["support"]
    move = "24시간 %.1f%% %s 지금 %s 부근입니다." % (abs(ch), "올라" if ch >= 0 else "내려", K(p))
    below = [x for x in (m["ma20"], m["ma60"]) if x and p < x]
    above = [x for x in (m["ma20"], m["ma60"]) if x and p > x]
    if m["slope20"] == "하락" and m["slope60"] == "하락":
        trend = "20봉·60봉 평균선이 모두 아래를 향해 아직은 하락 흐름이 우세해 보입니다."
    elif m["slope20"] == "상승" and m["slope60"] == "상승":
        trend = "20봉·60봉 평균선이 모두 위를 향해 상승 흐름이 우세해 보입니다."
    else:
        trend = "평균선 방향이 엇갈려 아직 방향을 정하지 못한 모습입니다."
    if len(below) == 2:
        pos = "가격이 두 평균선 아래에 있어 반등이 나와도 평균선 근처에서 막힐 수 있습니다."
    elif len(above) == 2:
        pos = "가격이 두 평균선 위에 있어 눌려도 평균선 근처에서 받쳐줄 수 있습니다."
    else:
        pos = ""
    lines = [" ".join(x for x in (move, trend, pos) if x)]
    ta = {"updated": o["at"], "lines": lines, "src": o["src"]}
    if "현물" in o["src"]:
        ta["src"] = o["src"].replace(" (선물 아님)", "") + " 기준 · 바이낸스 선물과 수십 달러 차이 날 수 있음"
    if r:
        ta["up"] = {"range": K(r[0]["price"]) + (" → " + K(r[1]["price"]) if len(r) > 1 else " 위"),
                    "t": ("%s 벽을 넘고 지키면 %s 벽까지 열어둘 수 있습니다." % (K(r[0]["price"]), K(r[1]["price"])))
                    if len(r) > 1 else ("%s 벽을 넘고 지키면 위쪽이 조금 더 열릴 수 있습니다." % K(r[0]["price"]))}
    if s:
        ta["down"] = {"range": K(s[0]["price"]) + (" → " + K(s[1]["price"]) if len(s) > 1 else " 아래"),
                      "t": ("%s 벽이 무너지고 거래량이 붙으면 %s 벽까지 밀릴 수 있습니다." % (K(s[0]["price"]), K(s[1]["price"])))
                      if len(s) > 1 else ("%s 벽이 무너지면 아래쪽이 조금 더 열릴 수 있습니다." % K(s[0]["price"]))}
    if r and s:
        ta["tip"] = "4시간봉: %s 넘으면 롱 우세, %s 깨지면 숏 우세" % (K(r[0]["price"]), K(s[0]["price"]))
    with open("brief.json", encoding="utf-8") as f:
        d = json.load(f)
    d["ta4h"] = ta
    with open("brief.json", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    blob = json.dumps(ta, ensure_ascii=False)
    for w in ("매수", "매도"):
        assert w not in blob, w
    return ta


def clusters(vals, tol):
    vals = sorted(vals)
    out, cur = [], []
    for v in vals:
        if cur and v - cur[0] > tol:
            out.append(cur); cur = []
        cur.append(v)
    if cur:
        out.append(cur)
    return [{"price": round(statistics.median(g)), "touch": len(g)} for g in out]


def main():
    c, src = candles()
    # 마지막 봉은 아직 안 닫혔을 수 있으니 계산은 닫힌 봉까지, 현재가는 마지막 봉 종가
    now = c[-1][4]
    closed = c[:-1] if (time.time() * 1000 - c[-1][0]) < 4 * 3600 * 1000 else c
    H = [x[2] for x in closed]; L = [x[3] for x in closed]; C = [x[4] for x in closed]; V = [x[5] for x in closed]
    win = closed[-120:]
    rng = statistics.median([(x[2] - x[3]) / x[4] * 100 for x in win])
    tolp = max(0.35, min(1.5, rng * 2.5))
    tol = tolp / 100 * now
    hs, ls = [], []
    for i in range(len(closed) - 120, len(closed)):
        if i < 2 or i + 2 >= len(closed):
            continue
        if all(H[i] > H[j] for j in (i - 2, i - 1, i + 1, i + 2)):
            hs.append(H[i])
        if all(L[i] < L[j] for j in (i - 2, i - 1, i + 1, i + 2)):
            ls.append(L[i])
    walls = sorted(clusters(hs + ls, tol), key=lambda w: w["price"])
    above = [w for w in walls if w["price"] > now * 1.002]
    below = [w for w in walls if w["price"] < now * 0.998][::-1]

    def ma(n):
        return round(sum(C[-n:]) / n) if len(C) >= n else None

    def slope(n):
        if len(C) < n + 6:
            return None
        a = sum(C[-n - 6:-6]) / n; b = sum(C[-n:]) / n
        return "상승" if b > a * 1.001 else ("하락" if b < a * 0.999 else "옆으로")

    vol_ratio = round(V[-1] / (sum(V[-21:-1]) / 20), 2) if len(V) > 21 else None
    out = {
        "src": src,
        "at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.gmtime(time.time() + 9 * 3600)),
        "price": round(now),
        "chg_24h_pct": round((now / C[-6] - 1) * 100, 2),
        "range_120": {"high": round(max(H[-120:])), "low": round(min(L[-120:]))},
        "ma": {"ma20": ma(20), "ma60": ma(60), "ma120": ma(120),
               "slope20": slope(20), "slope60": slope(60)},
        "last_closed_vol_vs_20avg": vol_ratio,
        "resist": above[:3],
        "support": below[:3],
        "wall_tol_pct": round(tolp, 2),
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if "--write" in sys.argv:
        ta = write_brief(out)
        print(json.dumps(ta, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
