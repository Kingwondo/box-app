#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
하이퍼리퀴드 공개 데이터가 바이낸스 BTCUSDT 무기한 다음 움직임을 맞히는지 재는 1회용 측정.
(앱은 건드리지 않는다. 결과는 results/hl/ 에만 쓴다.)

A. 하이퍼리퀴드 펀딩비(1시간마다, 2023년부터 전체 과거) 극단값 → 바이낸스 다음 1·4·24시간 방향
B. 큰손 지갑(계좌 상위) BTC 포지션 변화 → 바이낸스 다음 1·4시간 방향
   과거 포지션은 체결 내역의 startPosition 으로 복원 (지갑당 최근 체결 1만 건까지만 공개)
C. 큰손 지갑 청산가 분포 — 지금 한 장(과거는 공개되지 않아 적중률을 잴 수 없음)
"""
import json, os, sys, time, bisect, statistics, urllib.request, datetime as dt

sys.path.insert(0, os.path.dirname(__file__))
import calib  # noqa: E402  (data.binance.vision 캔들 받기 재사용)

HL = "https://api.hyperliquid.xyz/info"
LB = "https://stats-data.hyperliquid.xyz/Mainnet/leaderboard"
OUT = sys.argv[1] if len(sys.argv) > 1 else "results/hl"
H = 3600_000
os.makedirs(OUT, exist_ok=True)
LOG = []


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOG.append(s)


def post(body, tries=5):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(HL, data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json",
                                                  "User-Agent": "kings-box-measure/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode())
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError("%s -> %s" % (body.get("type"), last))


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "kings-box-measure/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read().decode())


# ───────────── 바이낸스 1시간봉 (보관소)
log("바이낸스 1시간봉 받는 중")
bn = calib.vision("1h", want=30000)
BT = [c["t"] for c in bn]
BC = {c["t"]: c["c"] for c in bn}
BO = {c["t"]: c["o"] for c in bn}
log("바이낸스 1시간봉", len(bn), dt.datetime.utcfromtimestamp(bn[0]["t"] / 1000), "~",
    dt.datetime.utcfromtimestamp(bn[-1]["t"] / 1000))


def fwd(t_ms, hours):
    """t_ms(정시) 시점 가격(그 시간 봉의 시가) → hours 뒤 시가 수익률. 없으면 None."""
    a, b = BO.get(t_ms), BO.get(t_ms + hours * H)
    if a is None or b is None:
        return None
    return b / a - 1


def rate(hits, n):
    return round(100 * hits / n, 1) if n else None


def days(ts):
    return len({t // (24 * H) for t in ts})


R = {"made": dt.datetime.utcnow().isoformat() + "Z"}

# ───────────── A. 펀딩비
log("A. 하이퍼리퀴드 펀딩비 받는 중")
fund, st = [], int(dt.datetime(2023, 5, 1).timestamp() * 1000)
while True:
    rows = post({"type": "fundingHistory", "coin": "BTC", "startTime": st})
    if not rows:
        break
    fund += rows
    nst = rows[-1]["time"] + 1
    if nst <= st or len(rows) < 2:
        break
    st = nst
    time.sleep(0.4)
F = {}
for r in fund:
    t = (int(r["time"]) // H) * H
    F[t] = float(r["fundingRate"])
ft = sorted(F)
log("펀딩비", len(ft), "시간")
A = {"hours": len(ft), "from": dt.datetime.utcfromtimestamp(ft[0] / 1000).isoformat() if ft else None}
vals = sorted(F.values())


def pct(p):
    return vals[min(len(vals) - 1, int(p * len(vals)))]


base = {}
for hz in (1, 4, 24):
    rs = [fwd(t, hz) for t in ft]
    rs = [x for x in rs if x is not None]
    base[hz] = rate(sum(1 for x in rs if x > 0), len(rs))
A["base_up"] = base
A["buckets"] = []
A["cuts"] = {k: pct(v) for k, v in (("p05", .05), ("p10", .10), ("p90", .90), ("p95", .95))}
for name, sel, expect in [("상위 5% (롱 과열)", lambda v, c=pct(0.95): v >= c, "down"),
                          ("상위 10%", lambda v, c=pct(0.90): v >= c, "down"),
                          ("하위 10% (숏 과열)", lambda v, c=pct(0.10): v <= c, "up"),
                          ("하위 5%", lambda v, c=pct(0.05): v <= c, "up"),
                          ("마이너스 펀딩 전부", lambda v: v < 0, "up")]:
    ts = [t for t in ft if sel(F[t])]
    row = {"name": name, "expect": expect, "hours": len(ts), "days": days(ts)}
    for hz in (1, 4, 24):
        rs = [fwd(t, hz) for t in ts]
        rs = [x for x in rs if x is not None]
        hit = sum(1 for x in rs if (x < 0 if expect == "down" else x > 0))
        row["hit%d" % hz] = rate(hit, len(rs))
        row["avg%d" % hz] = round(100 * statistics.mean(rs), 3) if rs else None
        row["n%d" % hz] = len(rs)
    A["buckets"].append(row)
    log(json.dumps(row, ensure_ascii=False))
R["A_funding"] = A

# ───────────── 큰손 목록
log("큰손 목록 받는 중")
lb = get(LB)
rows = lb.get("leaderboardRows", lb if isinstance(lb, list) else [])
rows.sort(key=lambda r: -float(r.get("accountValue") or 0))
top = [r["ethAddress"] for r in rows[:400]]
log("리더보드", len(rows), "지갑 중 계좌 상위 400")

# ───────────── C. 지금 청산가 분포 (스냅샷)
mid = float(post({"type": "allMids"})["BTC"])
snap = []
for i, a in enumerate(top):
    try:
        s = post({"type": "clearinghouseState", "user": a})
    except Exception as e:  # noqa: BLE001
        log("skip", a, e)
        continue
    for p in s.get("assetPositions", []):
        q = p.get("position", {})
        if q.get("coin") != "BTC":
            continue
        snap.append({"user": a, "szi": float(q["szi"]), "entry": float(q["entryPx"] or 0),
                     "liq": float(q["liquidationPx"]) if q.get("liquidationPx") else None,
                     "value": float(q["positionValue"]), "lev": q.get("leverage", {}).get("value"),
                     "type": q.get("leverage", {}).get("type")})
    time.sleep(0.12)
longs = [p for p in snap if p["szi"] > 0]
shorts = [p for p in snap if p["szi"] < 0]
bands = []
for lo, hi in [(0, 2), (2, 5), (5, 10), (10, 20), (20, 100)]:
    def inb(p, side):
        if not p["liq"]:
            return False
        d = (mid - p["liq"]) / mid * 100 if side == "L" else (p["liq"] - mid) / mid * 100
        return lo <= d < hi
    bands.append({"band": "%d~%d%%" % (lo, hi),
                  "long_liq_usd": round(sum(p["value"] for p in longs if inb(p, "L"))),
                  "long_n": sum(1 for p in longs if inb(p, "L")),
                  "short_liq_usd": round(sum(p["value"] for p in shorts if inb(p, "S"))),
                  "short_n": sum(1 for p in shorts if inb(p, "S"))})
R["C_snapshot"] = {"mid": mid, "wallets_checked": len(top), "btc_positions": len(snap),
                   "long_n": len(longs), "short_n": len(shorts),
                   "long_usd": round(sum(p["value"] for p in longs)),
                   "short_usd": round(sum(p["value"] for p in shorts)),
                   "no_liq_price": sum(1 for p in snap if not p["liq"]),
                   "bands": bands,
                   "near": sorted([{"side": "롱" if p["szi"] > 0 else "숏", "liq": p["liq"],
                                    "usd": round(p["value"]), "lev": p["lev"], "type": p["type"]}
                                   for p in snap if p["liq"] and abs(p["liq"] - mid) / mid < 0.10],
                                  key=lambda x: x["liq"])}
log("C", json.dumps({k: v for k, v in R["C_snapshot"].items() if k != "near"}, ensure_ascii=False))

# ───────────── B. 큰손 포지션 변화 (체결 복원)
now = int(time.time() * 1000)
WSTART = now - 120 * 24 * H
log("B. 큰손 체결 내역 받는 중")
paths, kept, trunc = {}, 0, 0
for i, a in enumerate(top[:250]):
    fills, st, n = [], WSTART, 0
    try:
        while True:
            fs = post({"type": "userFillsByTime", "user": a, "startTime": st, "endTime": now})
            n += len(fs)
            fills += [f for f in fs if f.get("coin") == "BTC"]
            if len(fs) < 2000:
                break
            st = fs[-1]["time"] + 1
            time.sleep(0.6)
    except Exception as e:  # noqa: BLE001
        log("skip", a, e)
        continue
    time.sleep(0.4)
    if n >= 9900:          # 1만 건 상한에 걸림 → 120일 전체가 안 보임 → 제외(고빈도/시장조성)
        trunc += 1
        continue
    if not fills:
        continue
    fills.sort(key=lambda f: (f["time"], f.get("tid", 0)))
    pts = []
    for f in fills:
        sz = float(f["sz"]) * (1 if f["side"] == "B" else -1)
        pts.append((f["time"], float(f["startPosition"]) + sz, sz, float(f["px"])))
    paths[a] = pts
    kept += 1
    if i % 25 == 0:
        log(" ", i, "지갑 처리, BTC 거래 있음", kept, "상한 초과 제외", trunc)
log("B 지갑", kept, "제외", trunc)

# 시간별 큰손 순매수(BTC 수량) / 순포지션
hours = [t for t in BT if t >= (WSTART // H + 1) * H and t + 24 * H <= BT[-1]]
flow = {t: 0.0 for t in hours}
pos = {t: 0.0 for t in hours}
nlong = {t: 0 for t in hours}
nshort = {t: 0 for t in hours}
for a, pts in paths.items():
    times = [p[0] for p in pts]
    for f in pts:
        hb = (f[0] // H) * H
        if hb + H in flow:
            flow[hb + H] += f[2]          # 그 시간에 쌓인 순매수 → 다음 정시에 알 수 있음
    first = pts[0][1] - pts[0][2]          # 첫 체결 전 포지션
    for t in hours:
        k = bisect.bisect_left(times, t) - 1
        q = pts[k][1] if k >= 0 else first
        pos[t] += q
        if q > 0:
            nlong[t] += 1
        elif q < 0:
            nshort[t] += 1


def test_signal(name, ts_up, ts_dn, hz):
    hit, n, rs = 0, 0, []
    for t in ts_up:
        r = fwd(t, hz)
        if r is None:
            continue
        n += 1; hit += r > 0; rs.append(r)
    for t in ts_dn:
        r = fwd(t, hz)
        if r is None:
            continue
        n += 1; hit += r < 0; rs.append(-r)
    return {"name": name, "hz": hz, "n": n, "days": days(list(ts_up) + list(ts_dn)),
            "hit": rate(hit, n), "avg_pct": round(100 * statistics.mean(rs), 3) if rs else None}


B = {"wallets_used": kept, "wallets_truncated": trunc, "hours": len(hours),
     "from": dt.datetime.utcfromtimestamp(hours[0] / 1000).isoformat() if hours else None, "tests": []}
mags = sorted(abs(flow[t]) for t in hours if flow[t] != 0)
for q in (0.5, 0.8, 0.9):
    cut = mags[int(q * (len(mags) - 1))] if mags else 0
    up = [t for t in hours if flow[t] > cut]
    dn = [t for t in hours if flow[t] < -cut]
    for hz in (1, 4):
        B["tests"].append(test_signal("직전 1시간 큰손 순매수 상위 %d%% (따라가기)" % round(100 * (1 - q)), up, dn, hz))
# 4시간 누적 순매수
f4 = {t: sum(flow.get(t - k * H, 0) for k in range(4)) for t in hours}
m4 = sorted(abs(v) for v in f4.values() if v)
for q in (0.8, 0.9):
    cut = m4[int(q * (len(m4) - 1))] if m4 else 0
    up = [t for t in hours if f4[t] > cut]
    dn = [t for t in hours if f4[t] < -cut]
    for hz in (4, 24):
        B["tests"].append(test_signal("직전 4시간 큰손 순매수 상위 %d%% (따라가기)" % round(100 * (1 - q)), up, dn, hz))
# 롱 지갑 비율 극단 (반대로)
ratio = {t: nlong[t] / (nlong[t] + nshort[t]) for t in hours if nlong[t] + nshort[t] >= 10}
rv = sorted(ratio.values())
if rv:
    hi_c, lo_c = rv[int(0.9 * (len(rv) - 1))], rv[int(0.1 * (len(rv) - 1))]
    for hz in (4, 24):
        B["tests"].append(test_signal("큰손 롱 비율 상위10%→하락 / 하위10%→상승 (반대로)", [t for t in ratio if ratio[t] <= lo_c],
                                      [t for t in ratio if ratio[t] >= hi_c], hz))
        B["tests"].append(test_signal("큰손 롱 비율 상위10%→상승 / 하위10%→하락 (따라가기)", [t for t in ratio if ratio[t] >= hi_c],
                                      [t for t in ratio if ratio[t] <= lo_c], hz))
    B["ratio_range"] = [round(rv[0], 3), round(rv[-1], 3)]
for hz in (1, 4, 24):
    rs = [fwd(t, hz) for t in hours]
    rs = [x for x in rs if x is not None]
    B.setdefault("base_up", {})[hz] = rate(sum(1 for x in rs if x > 0), len(rs))
for t in B["tests"]:
    log(json.dumps(t, ensure_ascii=False))
R["B_whales"] = B

json.dump(R, open(os.path.join(OUT, "result.json"), "w"), ensure_ascii=False, indent=1)
open(os.path.join(OUT, "log.txt"), "w").write("\n".join(LOG))
log("끝")
