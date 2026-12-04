#!/usr/bin/env python3
"""'지금 진입' 측정용 캔들 받기 (임시, 측정 전용). 바이낸스 선물 API → data.binance.vision 순."""
import json, sys, io, gzip, base64, zipfile, datetime, urllib.request
sys.path.insert(0, "tools")
import calib
TF = ["1m", "3m", "5m", "15m", "1h", "4h", "1d"]
MIN = {"1m": 1, "3m": 3, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}
def raw(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=calib.UA), timeout=60) as r:
        return r.read()
def parse(b):
    z = zipfile.ZipFile(io.BytesIO(b)); out = []
    for line in z.read(z.namelist()[0]).decode().splitlines():
        p = line.split(",")
        if p[0].isdigit():
            out.append({"t": int(p[0]), "o": float(p[1]), "h": float(p[2]), "l": float(p[3]), "c": float(p[4]), "v": float(p[5])})
    return out
def vision(tf, want=4500):
    base = "https://data.binance.vision/data/futures/um/%s/klines/BTCUSDT/%s/"
    today = datetime.date.today()
    first = today - datetime.timedelta(days=(3000 if tf == "1d" else int(want * MIN[tf] / 1440) + 3))
    out = {}; d = today - datetime.timedelta(days=1)
    while d >= first and d.month == today.month:
        try:
            for c in parse(raw(base % ("daily", tf) + "BTCUSDT-%s-%s.zip" % (tf, d.isoformat()))): out[c["t"]] = c
        except Exception as e: print("  daily miss", d, e, file=sys.stderr)
        d -= datetime.timedelta(days=1)
    m = datetime.date(today.year, today.month, 1)
    while True:
        m = (m - datetime.timedelta(days=1)).replace(day=1)
        if m < first.replace(day=1): break
        try:
            for c in parse(raw(base % ("monthly", tf) + "BTCUSDT-%s-%s.zip" % (tf, m.strftime("%Y-%m")))): out[c["t"]] = c
        except Exception as e:
            print("  monthly miss", m, e, file=sys.stderr)
    cs = [out[k] for k in sorted(out)]
    return cs if tf == "1d" else cs[-want:]
res = {}
for tf in TF:
    cs, src = [], None
    try: cs = calib.binance(tf, 4500 if tf != "1d" else 3000); src = "fapi"
    except Exception as e: print(tf, "fapi 실패", e, file=sys.stderr)
    if len(cs) < 400:
        try: cs = vision(tf); src = "vision"
        except Exception as e: print(tf, "vision 실패", e, file=sys.stderr)
    print(tf, src, len(cs), file=sys.stderr)
    res[tf] = [[c["t"], c["o"], c["h"], c["l"], c["c"], c["v"]] for c in cs]
b = base64.b64encode(gzip.compress(json.dumps(res).encode())).decode()
open("/tmp/nowdata.b64", "w").write(b)
print("=====DATA-BEGIN=====")
for i in range(0, len(b), 4000): print(b[i:i+4000])
print("=====DATA-END=====")
