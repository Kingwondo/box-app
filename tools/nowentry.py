#!/usr/bin/env python3
"""'지금 시장가 진입' 백테스트. calib.py 의 박스 규칙(Series.box)을 그대로 쓴다.
매 결정 시점 = 봉 마감. 진입 = 그 봉 종가(시장가). 한 번에 한 포지션만(겹치지 않게).
같은 봉에서 손절·익절이 모두 닿으면 손절로 친다(보수적). 60봉 안에 안 끝나면 그 봉 종가로 정리.
ROI = 원금 대비 % (50배, 왕복 수수료 0.08% 차감)."""
import sys, json, gzip, base64
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "tools")
import calib
FEE, LEV, AHEAD, MINN = 0.08, 50.0, 60, 30
LIQMAX = 80.0                              # 손절 시 원금 손실 80% 넘으면 50배 불가

def atr(cs, i, n=14):
    s = 0.0
    for j in range(i - n + 1, i + 1):
        pc = cs[j - 1]["c"]
        s += max(cs[j]["h"] - cs[j]["l"], abs(cs[j]["h"] - pc), abs(cs[j]["l"] - pc))
    return s / n

def direction(rule, cs, i, box):
    c = cs[i]["c"]; lo, hi = box["lo"], box["hi"]; mid = (lo + hi) / 2
    mom = c - cs[i - 20]["c"]
    if rule == "D1":   # 박스 안: 아래쪽 롱/위쪽 숏, 박스 밖: 깬 방향
        if c > hi: return 1
        if c < lo: return -1
        return 1 if c < mid else -1
    if rule == "D2":   # 어디서든 되돌림 쪽
        return 1 if c < mid else -1
    if rule == "D3":   # 최근 20봉 흐름 쪽
        return 1 if mom > 0 else -1
    if rule == "D4":   # 박스 밖: 깬 방향, 안: 흐름 쪽
        if c > hi: return 1
        if c < lo: return -1
        return 1 if mom > 0 else -1

EXITS = [("S", None, None)] + [("A", k, m) for k in (1.0, 2.0, 3.0) for m in (1.0, 1.5, 2.0)]

def run(cs, S, rule, ex, a, b):
    """cs[a:b] 구간에서 순서대로 계속 진입."""
    res = []
    i = max(a, calib.WIN)
    while i < b - 1:
        box = S.box(i + 1)
        if not box or box["hi"] <= box["lo"]:
            i += 1; continue
        g = direction(rule, cs, i, box)
        e = cs[i]["c"]
        if ex[0] == "S":
            d = e * 0.0032; t = d
        else:
            d = ex[1] * atr(cs, i); t = d * ex[2]
        dp, tp = d / e * 100, t / e * 100
        if dp * LEV + FEE * LEV > LIQMAX:          # 50배로는 손절 전에 청산
            res.append(None); i += 1; continue
        sl, tg = e - g * d, e + g * t
        out, j = None, i + 1
        while j < min(i + 1 + AHEAD, b):
            q = cs[j]
            if (q["l"] <= sl) if g > 0 else (q["h"] >= sl):
                out = -(dp + FEE) * LEV; break
            if (q["h"] >= tg) if g > 0 else (q["l"] <= tg):
                out = (tp - FEE) * LEV; break
            j += 1
        if out is None:
            j = min(j, b - 1)
            out = (g * (cs[j]["c"] - e) / e * 100 - FEE) * LEV
            res.append(("T", out, g))
        else:
            res.append(("W" if out > 0 else "L", out, g))
        i = j
    return res

def stat(r):
    r2 = [x for x in r if x]
    blocked = len(r) - len(r2)
    n = len(r2)
    if not n: return {"n": 0, "blocked": blocked}
    w = sum(1 for x in r2 if x[0] == "W"); to = sum(1 for x in r2 if x[0] == "T")
    return {"n": n, "roi": round(sum(x[1] for x in r2) / n, 1), "wr": round(w / n * 100),
            "timeout": to, "blocked": blocked}

def main(data):
    out = {}
    for tf, rows in data.items():
        cs = [{"t": r[0], "o": r[1], "h": r[2], "l": r[3], "c": r[4], "v": r[5]} for r in rows]
        if len(cs) < 400: continue
        S = calib.Series(cs)
        n = len(cs); cut = calib.WIN + (n - calib.WIN) * 2 // 3
        rows_out = []
        for rule in ("D1", "D2", "D3", "D4"):
            for ex in EXITS:
                tr, te, al = stat(run(cs, S, rule, ex, 0, cut)), stat(run(cs, S, rule, ex, cut, n)), stat(run(cs, S, rule, ex, 0, n))
                rows_out.append({"rule": rule, "exit": ex, "train": tr, "test": te, "all": al})
        out[tf] = {"bars": n, "rows": rows_out}
        ok = [r for r in rows_out if r["train"]["n"] >= MINN and r["test"]["n"] >= MINN and r["train"].get("roi", -1) > 0]
        best = max(ok, key=lambda r: r["train"]["roi"]) if ok else None
        sc = [r for r in rows_out if r["exit"][0] == "S"]
        print("== %s (%d봉)" % (tf, n))
        for r in sc:
            print("  단타 %s  전체 %s" % (r["rule"], r["all"]))
        if best:
            print("  앞 2/3 최고: %s %s  앞 %s  →  뒤 1/3 %s" % (best["rule"], best["exit"], best["train"], best["test"]))
        else:
            print("  앞 2/3 에서 플러스인 조합 없음")
        top = sorted([r for r in rows_out if r["all"]["n"] >= MINN], key=lambda r: -r["all"].get("roi", -999))[:3]
        for r in top:
            print("   전체 상위: %s %s %s / 앞 %s / 뒤 %s" % (r["rule"], r["exit"], r["all"], r["train"].get("roi"), r["test"].get("roi")))
    return out

if __name__ == "__main__":
    src = sys.argv[2]
    if src == "synthetic":
        import random; random.seed(1); data = {}
        for tf, vol in (("3m", 0.0012), ("1h", 0.006)):
            p, rows = 50000.0, []
            for k in range(4500):
                o = p; p *= 1 + random.gauss(0, vol)
                h = max(o, p) * (1 + abs(random.gauss(0, vol / 2))); l = min(o, p) * (1 - abs(random.gauss(0, vol / 2)))
                rows.append([k, o, h, l, p, 100 + random.random()])
            data[tf] = rows
    else:
        data = json.loads(gzip.decompress(base64.b64decode(open(src).read())))
    res = main(data)
    if len(sys.argv) > 3:
        json.dump(res, open(sys.argv[3], "w"), ensure_ascii=False)
