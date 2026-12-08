#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KING'S BOX 전략 수치 자동 재측정.

봉별로 과거 캔들을 받아 박스를 찾고, 역추세·추세·단타를 그대로 굴려본 뒤
가장 좋은 조합을 골라 calib.json 으로 저장한다. 앱은 그 파일을 읽어
화면의 손절폭·거래량 조건·승률·기대값을 덮어쓴다. 파일이 없거나 깨졌으면
앱에 박혀 있는 기본값을 그대로 쓴다.

사용법:  python3 tools/calib.py            (저장소 루트에서)
         python3 tools/calib.py --out calib.json
"""

import json, sys, time, argparse, urllib.request, urllib.error

UA = {"User-Agent": "kings-box-calib/1.0"}
TFMS = {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440}
TFS = [("1m", "1분"), ("3m", "3분"), ("5m", "5분"), ("15m", "15분"), ("30m", "30분"),
       ("1h", "1시간"), ("4h", "4시간"), ("1d", "1일")]

WIN, AHEAD = 120, 60          # 박스를 잡는 창, 결과를 기다리는 봉 수
FEE, LEV = 0.08, 50.0         # 왕복 수수료 %, 배율
ENTRY = 0.125                 # 1차·2차 진입의 평균 지점 (박스폭 기준)
T1 = 0.40                     # 역추세 1차 목표 (박스폭 기준)
BT1 = 0.65                    # 추세 1차 목표
TCAP = 0.01                   # 1차 목표 상한: 진입가에서 가격 1% (소유자 12/8, 50배 약 +46%)
SCALP = 0.0032                # 단타 ±0.32% (50배로 +12% / -20%)
RSTOPS = [0.05, 0.10, 0.20, 0.30]
# 손절 상한 후보 (소유자 12/8 "자동으로 체크하고 더 나은 쪽으로"): 박스폭 기준 손절 거리를 가격 %로 자른다.
# None = 자르지 않음. 고를 때는 1회 평균이 아니라 '계좌 누적 수익 ÷ 계좌 최대 낙폭'(SCORE)으로 고른다.
SCAPS = [None, 0.05, 0.03, 0.02, 0.015]
SEED = 0.10                   # 회원 운용: 교차 · 진입 시드 = 총 시드의 10%
BSTOPS = [0.10, 0.20, 0.30, 0.40]
VOLS = [0.0, 1.5, 2.0, 3.0]
MINN = 30                     # 이 건수 미만이면 채택하지 않는다

# ───────────────────────────── 데이터 받기

def _get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode())
        except Exception as e:                      # noqa: BLE001
            last = e
            time.sleep(1.5 * (i + 1))
    raise RuntimeError("%s -> %s" % (url, last))


def binance(tf, want=4500):
    out, end = [], None
    while len(out) < want:
        u = ("https://fapi.binance.com/fapi/v1/klines"
             "?symbol=BTCUSDT&interval=%s&limit=1500" % tf)
        if end:
            u += "&endTime=%d" % end
        rows = _get(u)
        if not rows:
            break
        cs = [{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]),
               "l": float(r[3]), "c": float(r[4]), "v": float(r[5])} for r in rows]
        out = cs + out
        end = cs[0]["t"] - 1
        if len(rows) < 1500:
            break
        time.sleep(0.25)
    return out


def bybit(tf, want=4500):
    m = {"1m": "1", "3m": "3", "5m": "5", "15m": "15", "30m": "30", "1h": "60", "4h": "240", "1d": "D"}
    out, end = [], None
    while len(out) < want:
        u = ("https://api.bybit.com/v5/market/kline?category=linear"
             "&symbol=BTCUSDT&interval=%s&limit=1000" % m[tf])
        if end:
            u += "&end=%d" % end
        j = _get(u)
        rows = (j.get("result") or {}).get("list") or []
        if not rows:
            break
        rows = list(reversed(rows))
        cs = [{"t": int(r[0]), "o": float(r[1]), "h": float(r[2]),
               "l": float(r[3]), "c": float(r[4]), "v": float(r[5])} for r in rows]
        out = cs + out
        end = cs[0]["t"] - 1
        if len(rows) < 1000:
            break
        time.sleep(0.25)
    return out


VISION = "https://data.binance.vision/data/futures/um"
VSTART = (2019, 9)            # 바이낸스 BTCUSDT 무기한이 열린 달


def _zip_rows(url):
    """data.binance.vision 의 zip(csv 한 개)을 받아 캔들 목록으로. 없으면 None."""
    import io, zipfile
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last = e
        except Exception as e:                      # noqa: BLE001
            last = e
        time.sleep(1.5 * (i + 1))
    else:
        raise RuntimeError("%s -> %s" % (url, last))
    out = []
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for line in z.read(z.namelist()[0]).decode().splitlines():
            f = line.split(",")
            if len(f) < 6 or not f[0].strip().isdigit():
                continue                            # 머리줄
            t = int(f[0])
            if t > 10 ** 14:                        # 마이크로초로 오는 파일 대비
                t //= 1000
            out.append({"t": t, "o": float(f[1]), "h": float(f[2]),
                        "l": float(f[3]), "c": float(f[4]), "v": float(f[5])})
    return out


def vision(tf, want=4500):
    """바이낸스 공식 과거 데이터 보관소. 미국 서버(깃허브 액션)에서도 열린다.
    이번 달은 일별 파일, 지난 달부터는 월별 파일을 최근부터 거꾸로 받는다."""
    import datetime as dt
    today = dt.datetime.utcnow().date()
    chunks = []
    have = 0
    # 이번 달: 어제부터 1일까지 (일별 파일은 다음 날 올라온다)
    d = today - dt.timedelta(days=1)
    while d.month == today.month and d.year == today.year and have < want:
        rows = _zip_rows("%s/daily/klines/BTCUSDT/%s/BTCUSDT-%s-%s.zip" % (VISION, tf, tf, d.isoformat()))
        if rows:
            chunks.append(rows)
            have += len(rows)
        d -= dt.timedelta(days=1)
    # 지난 달부터: 월별 파일. 아직 안 올라온 달은 일별로 받는다
    y, m = today.year, today.month
    while have < want:
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        if (y, m) < VSTART:
            break
        rows = _zip_rows("%s/monthly/klines/BTCUSDT/%s/BTCUSDT-%s-%04d-%02d.zip" % (VISION, tf, tf, y, m))
        if rows is None:
            rows = []
            day = dt.date(y, m, 1)
            while day.month == m:
                r = _zip_rows("%s/daily/klines/BTCUSDT/%s/BTCUSDT-%s-%s.zip" % (VISION, tf, tf, day.isoformat()))
                rows += r or []
                day += dt.timedelta(days=1)
        if rows:
            chunks.append(rows)
            have += len(rows)
    seen, out = set(), []
    for rows in chunks:
        for c in rows:
            if c["t"] not in seen:
                seen.add(c["t"])
                out.append(c)
    out.sort(key=lambda c: c["t"])
    return out[-want:]


SOURCES = {"binance": binance, "vision": vision, "bybit": bybit}


def fetch(tf):
    import os
    order = os.environ.get("CALIB_SRC", "binance,vision,bybit").split(",")
    for name, fn in ((n, SOURCES[n]) for n in order if n in SOURCES):
        try:
            cs = fn(tf)
            if len(cs) >= 400:
                return cs, name
        except Exception as e:                      # noqa: BLE001
            print("  %s 실패: %s" % (name, e), file=sys.stderr)
    return [], None

# ───────────────────────────── 1분봉 (진입한 봉 안의 순서를 실제로 본다)
# 12/8 소유자 "독립 재검증": 진입 봉 고가·저가로 익절을 세면 부풀고(예전), 진입 봉 익절을 아예 빼면 너무 깎인다.
# 그래서 진입(체결)한 봉 안은 1분봉으로 실제 순서를 보고, 그 다음 봉부터는 봉 단위(손절 먼저)로 본다.
MIN1 = None                   # (시각[], 고가[], 저가[])  — 1분봉 자신은 더 잘게 못 보니 쓰지 않는다


def load_1m(since_ms):
    import datetime as dt, array
    T, H, L = array.array("q"), array.array("d"), array.array("d")
    d0 = dt.datetime.utcfromtimestamp(since_ms / 1000).date()
    today = dt.datetime.utcnow().date()
    y, m = d0.year, d0.month
    while (y, m) <= (today.year, today.month):
        rows = None
        if (y, m) != (today.year, today.month):
            rows = _zip_rows("%s/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-%04d-%02d.zip" % (VISION, y, m))
        if rows is None:
            rows, day = [], dt.date(y, m, 1)
            while day.month == m and day < today:
                rows += _zip_rows("%s/daily/klines/BTCUSDT/1m/BTCUSDT-1m-%s.zip" % (VISION, day.isoformat())) or []
                day += dt.timedelta(days=1)
        rows.sort(key=lambda c: c["t"])
        for c in rows:
            if T and c["t"] <= T[-1]:
                continue
            T.append(c["t"]); H.append(c["h"]); L.append(c["l"])
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return T, H, L


def in_bar(cs, j, up, entry, sl, tp, step):
    """cs[j] 봉 안을 1분봉으로: 진입가에 닿은 분부터, 그 분엔 손절만, 다음 분부터 손절 먼저·익절.
    돌려줌: 'stop' / 'win' / 'open'(봉 안에서 결판 안 남) / None(1분봉 없음 → 봉 단위로 보수적으로)"""
    if MIN1 is None or not step:
        return None
    import bisect
    T, H, L = MIN1
    t0 = cs[j]["t"]; k = bisect.bisect_left(T, t0)
    if k >= len(T) or T[k] >= t0 + step:
        return None
    filled = False
    while k < len(T) and T[k] < t0 + step:
        h, l = H[k], L[k]; first = False
        if not filled:
            if (l <= entry) if up else (h >= entry):
                filled = first = True
            else:
                k += 1; continue
        if (l <= sl) if up else (h >= sl):
            return "stop"
        if not first and ((h >= tp) if up else (l <= tp)):
            return "win"
        k += 1
    return "open"


STEP = 0                      # 지금 재는 봉 길이(ms). run() 이 봉마다 정한다


def walk(cs, i0, up, entry, sl, tp, need_fill):
    """i0 봉부터. 체결된 봉은 1분봉으로 보고(없으면 손절만), 그 다음 봉부터 봉 단위로 손절 먼저."""
    filled = not need_fill
    for j in range(i0, min(i0 + AHEAD + 1, len(cs))):
        q = cs[j]
        if not filled:
            if not ((q["l"] <= entry) if up else (q["h"] >= entry)):
                continue
            filled = True
            r = in_bar(cs, j, up, entry, sl, tp, STEP)
            if r in ("stop", "win"):
                return r
            if r is None and ((q["l"] <= sl) if up else (q["h"] >= sl)):
                return "stop"
            continue
        if (q["l"] <= sl) if up else (q["h"] >= sl):
            return "stop"
        if (q["h"] >= tp) if up else (q["l"] <= tp):
            return "win"
    return "open" if filled else "nofill"


# ───────────────────────────── 박스 찾기 (앱의 detect 와 같은 규칙)

def median(a):
    b = sorted(a)
    n = len(b)
    if not n:
        return 0.0
    return b[n // 2] if n % 2 else (b[n // 2 - 1] + b[n // 2]) / 2.0


class Series(object):
    """피벗과 봉 범위를 한 번만 구해두고, 창을 옮겨가며 박스만 다시 잡는다."""

    def __init__(self, cs, k=2):
        self.cs = cs
        n = len(cs)
        self.rng = [(c["h"] - c["l"]) / c["c"] * 100 for c in cs]
        self.csum = [0.0]
        for c in cs:
            self.csum.append(self.csum[-1] + c["c"])
        self.his = []          # (index, high) 피벗
        self.los = []
        self.hidx = []
        self.lidx = []
        for i in range(k, n - k):
            hi, lo = cs[i]["h"], cs[i]["l"]
            isH = isL = True
            for j in range(i - k, i + k + 1):
                if j == i:
                    continue
                if cs[j]["h"] >= hi:
                    isH = False
                    if not isL:
                        break
                if cs[j]["l"] <= lo:
                    isL = False
                    if not isH:
                        break
            if isH:
                self.hidx.append(i)
                self.his.append(hi)
            if isL:
                self.lidx.append(i)
                self.los.append(lo)

    @staticmethod
    def _span(idx, a, b):
        import bisect
        return bisect.bisect_left(idx, a), bisect.bisect_left(idx, b)

    def trend(self, i):
        """i 봉 마감 기준 단순이평 50 > 200 이면 True(골든), 아니면 False(데드). 앱 trendOf 와 같은 규칙."""
        if i < 199:
            return None
        s50 = (self.csum[i + 1] - self.csum[i - 49]) / 50.0
        s200 = (self.csum[i + 1] - self.csum[i - 199]) / 200.0
        return s50 > s200

    def box(self, i, win=WIN):
        """cs[i-win:i] 구간의 박스. 앱의 detect 와 같은 규칙."""
        a, b = i - win, i
        cs = self.cs
        if a < 0 or b - a < 20:
            return None
        ref = cs[b - 1]["c"]
        med = median(self.rng[a:b])
        tol = max(0.35, min(1.5, med * 2.5)) / 100 * ref
        wlo = min(c["l"] for c in cs[a:b])
        whi = max(c["h"] for c in cs[a:b])
        rg = whi - wlo
        if rg <= 0:
            return None
        # 창 가장자리 2봉은 이웃이 창 밖이라 피벗으로 치지 않는다 (앱의 detect 와 동일)
        h0, h1 = self._span(self.hidx, a + 2, b - 2)
        l0, l1 = self._span(self.lidx, a + 2, b - 2)

        def cluster(pts, keep_low, bound):
            out, cur = [], None
            for p in sorted(pts):
                if cur is not None and p - cur[2] <= tol:
                    cur[0] += p
                    cur[1] += 1
                else:
                    cur = [p, 1, p]
                    out.append(cur)
            best = None
            for s_, n_, _m in out:
                price = s_ / n_
                if keep_low:
                    if price > bound:
                        continue
                else:
                    if price < bound:
                        continue
                if best is None or n_ > best[1] or (
                        n_ == best[1] and ((price < best[0]) if keep_low else (price > best[0]))):
                    best = (price, n_)
            return best

        s = cluster(self.los[l0:l1], True, wlo + rg * 0.40)
        r = cluster(self.his[h0:h1], False, whi - rg * 0.40)
        return {"lo": s[0] if s else wlo, "hi": r[0] if r else whi}


# ───────────────────────────── 사건 뽑기

def range_events(cs, S):
    ev = []
    for i in range(WIN, len(cs) - AHEAD):
        box = S.box(i)
        if not box:
            continue
        W = box["hi"] - box["lo"]
        if W <= 0 or W / box["lo"] * 100 < 1.0:
            continue
        c, p, en = cs[i], cs[i - 1], ENTRY * W
        if c["l"] <= box["lo"] + en and p["l"] > box["lo"] + en and c["c"] >= box["lo"]:
            ev.append({"i": i, "W": W, "base": box["lo"], "up": True})
        if c["h"] >= box["hi"] - en and p["h"] < box["hi"] - en and c["c"] <= box["hi"]:
            ev.append({"i": i, "W": W, "base": box["hi"], "up": False})
    return ev


def break_events(cs, S):
    ev = []
    for i in range(WIN, len(cs) - AHEAD):
        box = S.box(i)
        if not box:
            continue
        W = box["hi"] - box["lo"]
        if W <= 0 or W / box["lo"] * 100 < 1.0:
            continue
        c, p = cs[i], cs[i - 1]
        up, dn = c["c"] > box["hi"], c["c"] < box["lo"]
        if not up and not dn:
            continue
        if up and p["c"] > box["hi"]:
            continue
        if dn and p["c"] < box["lo"]:
            continue
        av = sum(cs[j]["v"] for j in range(i - 20, i)) / 20.0
        if av <= 0:
            continue
        ev.append({"i": i, "W": W, "edge": box["hi"] if up else box["lo"],
                   "up": up, "vr": c["v"] / av, "with": S.trend(i) == up})
    return ev

# ───────────────────────────── 굴려보기

def pullback(edge, W):
    return min(0.25 * W, edge * 0.008)


def rsim(cs, e, sx, tp, scap=None):
    g = 1 if e["up"] else -1
    base, W = e["base"], e["W"]
    entry = base + g * ENTRY * W
    sl = base - g * sx * W
    if scap is not None:
        sl = entry - g * min(abs(entry - sl), scap * entry)
    t = entry + g * min(abs(base + g * tp * W - entry), TCAP * entry)
    win = abs(t - entry) / entry * 100 - FEE
    lose = -(abs(entry - sl) / entry * 100 + FEE)
    r = walk(cs, e["i"], e["up"], entry, sl, t, True)
    return (r, win if r == "win" else (lose if r == "stop" else mtm(cs, e["i"], entry, g)))


def bsim(cs, e, sx, scap=None):
    g = 1 if e["up"] else -1
    W, edge = e["W"], e["edge"]
    entry = edge - g * pullback(edge, W) / 4.0
    sl = edge - g * sx * W
    if scap is not None:
        sl = entry - g * min(abs(entry - sl), scap * entry)
    tp = entry + g * min(abs(edge + g * BT1 * W - entry), TCAP * entry)
    win = abs(tp - entry) / entry * 100 - FEE
    lose = -(abs(entry - sl) / entry * 100 + FEE)
    r = walk(cs, e["i"] + 1, e["up"], entry, sl, tp, True)   # 돌파 봉이 마감된 뒤부터
    return (r, win if r == "win" else (lose if r == "stop" else (mtm(cs, e["i"] + 1, entry, g) if r == "open" else 0.0)))


def mtm(cs, i0, entry, g):
    """기다리는 봉(AHEAD) 안에 익절도 손절도 안 나면: 그 끝 봉 종가로 정리한 손익(수수료 포함).
    12/9: 예전엔 이런 거래를 통계에서 뺐다 → 오래 물린 자리가 빠져 성적이 좋게 보였다."""
    j = min(i0 + AHEAD, len(cs) - 1)
    return g * (cs[j]["c"] - entry) / entry * 100 - FEE


def scalp(cs, i, entry, up):
    tp = entry * (1 + (SCALP if up else -SCALP))
    sl = entry * (1 - (SCALP if up else -SCALP))
    r = walk(cs, i, up, entry, sl, tp, True)
    return {"win": 1, "stop": -1, "open": 0}.get(r, 2)

# ───────────────────────────── 조합 고르기

def judge(res):
    """res = [(결과, 가격%)...] (봉 순서). 결과 None 이면 표본 부족·마이너스."""
    rs = [p for r, p in res if r in ("win", "stop", "open")]
    tot = len(rs)
    if tot < MINN:
        return None
    w = sum(1 for r, p in res if r == "win")
    roi = sum(rs) / tot * LEV
    if roi <= 0:
        return None
    eq = pk = dd = 0.0
    for p in rs:                                   # 계좌 기준 (교차 · 시드 10%)
        eq += p * LEV * SEED; pk = max(pk, eq); dd = min(dd, eq - pk)
    op = sum(1 for r, p in res if r == "open")
    return {"roi": round(roi, 1), "wr": int(round(w / tot * 100)), "n": tot, "op": int(round(op / tot * 100)),
            "mdd": round(dd, 1), "score": round(eq / max(-dd, 5.0), 2)}


def better(a, b):
    """a 가 b 보다 나은가: 계좌 낙폭 대비 누적 수익(score) → 같으면 1회 평균."""
    if b is None:
        return True
    return (a["score"], a["roi"]) > (b["score"], b["roi"])


def pick_range(cs, ev):
    best = None
    for sx in RSTOPS:
        for sc in SCAPS:
            j = judge([rsim(cs, e, sx, T1, sc) for e in ev])
            if j and better(j, best):
                best = dict({"sl": sx, "scap": sc}, **j)
    return best


def pick_break(cs, ev):
    best = None
    for sx in BSTOPS:
        for vmin in VOLS:
            sel = [e for e in ev if e["vr"] >= vmin and e.get("with")]
            for sc in SCAPS:
                j = judge([bsim(cs, e, sx, sc) for e in sel])
                if j and better(j, best):
                    best = dict({"sl": sx, "vol": vmin, "scap": sc}, **j)
    return best


def pick_scalp(cs, entries):
    w = l = 0
    for i, entry, up in entries:
        r = scalp(cs, i, entry, up)
        if r == 1:
            w += 1
        elif r == -1:
            l += 1
    tot = w + l
    if tot < MINN:
        return None
    wr = w / tot * 100
    roi = wr / 100 * 12 + (1 - wr / 100) * (-20)
    return {"wr": int(round(wr)), "roi": round(roi, 1), "n": tot}

# ───────────────────────────── 본체

def run(out_path):
    global MIN1
    res, report = {}, []
    got = {}
    for tf, nm in TFS:
        print("%s봉 받는 중…" % nm, file=sys.stderr)
        got[tf] = fetch(tf)
    try:
        since = min(c[0][0]["t"] for t, c in got.items() if c[0] and t != "1m")
        print("1분봉 받는 중 (진입 봉 안 순서 확인용)…", file=sys.stderr)
        MIN1 = load_1m(since)
        print("  1분봉 %d개" % len(MIN1[0]), file=sys.stderr)
    except Exception as e:                          # noqa: BLE001
        MIN1 = None
        print("  1분봉 실패 → 진입 봉은 손절만 보는 보수 계산: %s" % e, file=sys.stderr)
    for tf, nm in TFS:
        cs, src = got[tf]
        if not cs:
            report.append("%s봉: 데이터를 못 받아 건너뜀" % nm)
            continue
        print("  %s · %d봉 · 계산 중…" % (src, len(cs)), file=sys.stderr)
        t0 = time.time()
        global STEP
        STEP = TFMS.get(tf, 0) * 60000 if (MIN1 is not None and tf != "1m") else 0
        S = Series(cs)
        rev, bev = range_events(cs, S), break_events(cs, S)
        print("  박스 계산 %.1f초 · 역추세 %d건 · 추세 %d건" % (time.time()-t0, len(rev), len(bev)), file=sys.stderr)
        rng = pick_range(cs, rev)
        brk = pick_break(cs, bev)
        scR = pick_scalp(cs, [(e["i"],
                               e["base"] + (1 if e["up"] else -1) * ENTRY * e["W"],
                               e["up"]) for e in rev])
        scB = pick_scalp(cs, [(e["i"] + 1,
                               e["edge"] - (1 if e["up"] else -1) * pullback(e["edge"], e["W"]) / 4.0,
                               e["up"]) for e in bev if e.get("with")])
        res[tf] = {"range": rng, "brk": brk, "scR": scR, "scB": scB,
                   "bars": len(cs), "src": src}
        report.append("%s봉 (%s %d봉) — 역추세 %s · 추세 %s · 단타(역) %s · 단타(추) %s" % (
            nm, src, len(cs),
            ("손절 %d%%%s → %+.1f%% 승률 %d%% %d건 낙폭 %.0f%%" % (rng["sl"] * 100, ("(가격 %.1f%% 상한)" % (rng["scap"] * 100)) if rng.get("scap") else "", rng["roi"], rng["wr"], rng["n"], rng["mdd"])) if rng else "쓸 조합 없음",
            ("손절 %d%%%s 거래량 %s → %+.1f%% 승률 %d%% %d건 낙폭 %.0f%%" % (brk["sl"] * 100, ("(가격 %.1f%% 상한)" % (brk["scap"] * 100)) if brk.get("scap") else "", (("%.1f배" % brk["vol"]) if brk["vol"] else "조건없음"), brk["roi"], brk["wr"], brk["n"], brk["mdd"])) if brk else "쓸 조합 없음",
            ("%+.1f%% 승률 %d%% %d건" % (scR["roi"], scR["wr"], scR["n"])) if scR else "표본부족",
            ("%+.1f%% 승률 %d%% %d건" % (scB["roi"], scB["wr"], scB["n"])) if scB else "표본부족"))

    if len(res) < 4:
        print("측정된 봉이 %d개뿐이라 저장하지 않습니다." % len(res), file=sys.stderr)
        return 1

    doc = {"updated": time.strftime("%Y-%m-%dT%H:%M:%S+09:00",
                                    time.localtime(time.time() + 9 * 3600 - time.timezone)),
           "minN": MINN, "tf": res}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    print("\n".join(report))
    print("\n%s 저장 완료 (%d개 봉)" % (out_path, len(res)))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="calib.json")
    sys.exit(run(ap.parse_args().out))
