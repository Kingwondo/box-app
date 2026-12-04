"""나스닥·유가 커플링 적중률 측정 (1회성).
야후 1시간봉 NQ=F(나스닥100 선물), CL=F(WTI), BTC-USD 최근 730일.
같은 시간 구간에서 나스닥↑+유가↓ = 롱 신호, 나스닥↓+유가↑ = 숏 신호.
비트코인이 같은 방향으로 움직였으면 '커플링 적중'. 다음 구간도 따로 잰다(예측력 참고)."""
import sys, json, itertools
import yfinance as yf, pandas as pd, numpy as np

def get(t):
    d = yf.download(t, period="730d", interval="1h", progress=False, auto_adjust=False)
    c = d["Close"]
    if isinstance(c, pd.DataFrame): c = c.iloc[:, 0]
    c.index = c.index.tz_convert("UTC").floor("h")
    return c[~c.index.duplicated()]

nq, cl, bt = get("NQ=F"), get("CL=F"), get("BTC-USD")
df = pd.concat({"nq": nq, "cl": cl, "bt": bt}, axis=1).dropna()
print("bars", len(df), df.index[0], df.index[-1])
out = {}
for W in (1, 4):
    r = df.pct_change(W) * 100
    nx = df["bt"].pct_change(W).shift(-W) * 100   # 다음 W시간
    r["nx"] = nx
    r = r.dropna()
    r = r.iloc[::W] if W > 1 else r            # 겹치지 않게
    base_up = (r["bt"] > 0).mean()
    print(f"\n== 창 {W}시간, 표본 {len(r)}, 비트 상승 비율 {base_up:.3f}")
    for a, b in [(0, 0), (0.1, 0.2), (0.2, 0.3), (0.3, 0.5), (0.5, 0.8)]:
        if W == 4: a, b = a * 2, b * 2
        L = r[(r.nq > a) & (r.cl < -b)]
        S = r[(r.nq < -a) & (r.cl > b)]
        n = len(L) + len(S)
        hit = ((L.bt > 0).sum() + (S.bt < 0).sum()) / max(n, 1)
        nxt = ((L.nx > 0).sum() + (S.nx < 0).sum()) / max(n, 1)
        # 비교: 나스닥만 봤을 때
        NL = r[r.nq > a]; NS = r[r.nq < -a]
        nqonly = ((NL.bt > 0).sum() + (NS.bt < 0).sum()) / max(len(NL) + len(NS), 1)
        line = dict(W=W, nq_th=a, cl_th=b, long_n=len(L), short_n=len(S),
                    long_hit=round((L.bt > 0).mean(), 3) if len(L) else None,
                    short_hit=round((S.bt < 0).mean(), 3) if len(S) else None,
                    hit=round(hit, 3), next_hit=round(nxt, 3),
                    nq_only_hit=round(nqonly, 3), share=round(n / len(r), 3))
        print(json.dumps(line))
        out[f"W{W}_{a}_{b}"] = line
    print("corr bt~nq", round(r.bt.corr(r.nq), 3), "bt~cl", round(r.bt.corr(r.cl), 3))
# 연도별 안정성 (1시간, 0.1/0.2)
r = (df.pct_change() * 100).dropna()
for y, g in r.groupby(r.index.year):
    L = g[(g.nq > .1) & (g.cl < -.2)]; S = g[(g.nq < -.1) & (g.cl > .2)]
    n = len(L) + len(S)
    if n: print("year", y, n, round(((L.bt > 0).sum() + (S.bt < 0).sum()) / n, 3))
json.dump(out, open("coupling_result.json", "w"), ensure_ascii=False, indent=1)
