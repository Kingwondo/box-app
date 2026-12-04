#!/usr/bin/env python3
"""임시: 5분봉 '지금 진입' 후보를 처음 측정에 안 쓴 과거 구간(2026-05~11/17)으로 다시 확인."""
import sys, io, zipfile, datetime, urllib.request, statistics as st
sys.path.insert(0, "tools")
import calib, nowentry as N
B = "https://data.binance.vision/data/futures/um/%s/klines/BTCUSDT/5m/"
def raw(u):
    with urllib.request.urlopen(urllib.request.Request(u, headers=calib.UA), timeout=60) as r: return r.read()
def parse(b):
    z = zipfile.ZipFile(io.BytesIO(b)); out = []
    for line in z.read(z.namelist()[0]).decode().splitlines():
        p = line.split(",")
        if p[0].isdigit(): out.append({"t": int(p[0]), "o": float(p[1]), "h": float(p[2]), "l": float(p[3]), "c": float(p[4]), "v": float(p[5])})
    return out
cs = []
for m in ["2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"]:
    cs += parse(raw(B % "monthly" + "BTCUSDT-5m-%s.zip" % m))
d = datetime.date(2026, 11, 1)
while d <= datetime.date(2026, 11, 17):
    cs += parse(raw(B % "daily" + "BTCUSDT-5m-%s.zip" % d.isoformat())); d += datetime.timedelta(days=1)
cs.sort(key=lambda c: c["t"])
print("5m 확인용 봉", len(cs), datetime.datetime.utcfromtimestamp(cs[0]["t"]/1000), "~", datetime.datetime.utcfromtimestamp(cs[-1]["t"]/1000))
S = calib.Series(cs)
for rule in ("D4", "D3"):
    for ex in (("A", 3.0, 2.0), ("A", 3.0, 1.5), ("S", None, None)):
        r = N.run(cs, S, rule, ex, 0, len(cs)); t = [x for x in r if x]; v = [x[1] for x in t]
        if not v: print(rule, ex, "거래 없음"); continue
        k = 0; m = 0
        for a in v: k = k + 1 if a < 0 else 0; m = max(m, k)
        print(rule, ex, "n", len(v), "평균 %+.1f" % st.mean(v), "표준오차 %.1f" % (st.pstdev(v) / len(v) ** .5),
              "승률 %d%%" % round(sum(1 for x in t if x[0] == "W") / len(t) * 100), "60봉 정리", sum(1 for x in t if x[0] == "T"), "최장연패", m, "막힘", len(r) - len(t))
        # 한 달씩
        if ex == ("A", 3.0, 2.0):
            seg = len(cs) // 6
            for s in range(6):
                rr = [x for x in N.run(cs, S, rule, ex, s * seg, (s + 1) * seg) if x]
                if rr: print("   구간%d n %d 평균 %+.1f" % (s + 1, len(rr), st.mean(x[1] for x in rr)))
