#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
주간 재측정 결과를 그림 한 장으로 만든다 (대표님 텔레그램 보고용, 회원 화면과 무관).

  python3 tools/calib_chart.py --out /tmp/calib-chart.png

읽는 것: calib-pending.json (calib_gate.py 결과) + calib.json (지금 앱이 쓰는 값)
그리는 것: 봉별 역추세·추세 자리마다
  왼쪽 = 1회 평균 (증거금 대비 %, 수수료 포함), 오른쪽 = 승률 (70% 선 표시)
  색 = 이번에 바뀜(초록) / 그대로(회색) / 보류(노랑, 점선 = 새로 잰 값, 앱엔 아직 안 들어감)
"""

import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calib_gate  # noqa: E402

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

MODE = "gate"   # gate = 주간 재측정(calib-pending.json) / prev = calib.json 이 올라왔을 때 직전과 비교
NM = {"1m": "1분", "3m": "3분", "5m": "5분", "15m": "15분", "30m": "30분",
      "1h": "1시간", "4h": "4시간", "1d": "1일"}
KN = {"range": "역추세", "brk": "추세"}
SHOW = ("sl", "vol", "scap", "roi", "wr", "n")   # 회원 화면에 영향 주는 값

BG, PANEL, LINE = "#0B1211", "#141D1B", "#283734"
TX1, TX2, TX3 = "#EAF0EE", "#96A6A2", "#64756F"
C_NEW, C_SAME, C_HOLD = "#4ADE9E", "#5E7A73", "#F2C879"


def font():
    for name in ("NanumGothic", "Noto Sans CJK KR", "NanumBarunGothic", "Malgun Gothic", "AppleGothic"):
        if any(f.name == name for f in font_manager.fontManager.ttflist):
            return name
    return None


def visible_same(a, b):
    """회원이 보는 숫자(손절·거래량·상한·평균·승률·건수)가 같으면 True."""
    if a is None or b is None:
        return a is b
    return all(a.get(k) == b.get(k) for k in SHOW)


def prev_calib():
    """직전 커밋의 calib.json (없으면 {})."""
    import subprocess
    try:
        o = subprocess.run(["git", "show", "HEAD^:calib.json"], capture_output=True, text=True, timeout=20)
        return json.loads(o.stdout) if o.returncode == 0 else {}
    except Exception:                                   # noqa: BLE001
        return {}


def rows_vs_prev():
    """calib.json 이 올라온 커밋 기준: 직전 calib.json 과 비교 (전략 수치 재측정 보고용)."""
    now = calib_gate.load("calib.json") or {}
    app = calib_gate.current()
    pt = prev_calib().get("tf") or {}
    out = []
    for tf in calib_gate.TFS:
        for k in ("range", "brk"):
            cur = (app.get(tf) or {}).get(k)
            r = {"name": "%s %s" % (NM.get(tf, tf), KN[k]), "cur": cur, "prev": None, "prop": None, "st": "same"}
            if tf in pt and not visible_same((pt.get(tf) or {}).get(k), (now.get("tf", {}).get(tf) or {}).get(k)):
                r["st"], r["prev"] = "new", (pt.get(tf) or {}).get(k)
            out.append(r)
    return {"updated": now.get("updated")}, out


def rows():
    if MODE == "prev":
        return rows_vs_prev()
    pend = calib_gate.load("calib-pending.json") or {}
    app = calib_gate.current()                       # calib.json 이 반영된 지금 앱 값
    held = {(h["tf"], h["key"]): h for h in pend.get("held") or [] if not h.get("quiet")}
    chg = {(a["tf"], a["key"]): a for a in pend.get("applied") or []
           if not a.get("quiet") and not visible_same(a.get("cur"), a.get("new"))}
    out = []
    for tf in calib_gate.TFS:
        for k in ("range", "brk"):
            cur = (app.get(tf) or {}).get(k)
            r = {"name": "%s %s" % (NM.get(tf, tf), KN[k]), "cur": cur, "prev": None, "prop": None}
            if (tf, k) in held:
                r["st"], r["prop"] = "hold", held[(tf, k)].get("new")
                r["why"] = held[(tf, k)].get("why", "")
            elif (tf, k) in chg:
                r["st"], r["prev"] = "new", chg[(tf, k)].get("cur")
            else:
                r["st"] = "same"
            out.append(r)
    return pend, out


def draw(out_path):
    pend, R = rows()
    f = font()
    if f:
        plt.rcParams["font.family"] = f
    plt.rcParams["axes.unicode_minus"] = False
    n = len(R)
    H = 1.95 + 0.5 * n
    fig = plt.figure(figsize=(10.8, H), dpi=110, facecolor=BG)
    top = 1 - 1.15 / H
    bot = 0.95 / H
    axL = fig.add_axes([0.19, bot, 0.38, top - bot], facecolor=BG)
    axR = fig.add_axes([0.61, bot, 0.17, top - bot], facecolor=BG)
    col = {"new": C_NEW, "same": C_SAME, "hold": C_SAME}   # 보류 줄은 앱 값이 그대로라 막대도 회색

    vals = [x for r in R for o in (r["cur"], r["prop"], r["prev"]) if o for x in [o.get("roi", 0)]]
    lo, hi = min([0] + vals), max([1] + vals)
    pad = (hi - lo) * 0.08
    axL.set_xlim(lo - pad if lo < 0 else 0, hi + pad)
    axR.set_xlim(0, 100)

    for i, r in enumerate(R):
        y = n - 1 - i
        c = col[r["st"]]
        cur = r["cur"]
        txt_c = TX1 if r["st"] != "same" else TX2
        if r["st"] == "hold":
            txt_c = C_HOLD
        fig.text(0.02, bot + (y + 0.5) / n * (top - bot), r["name"], color=txt_c,
                 fontsize=12.5, va="center", fontweight=600 if r["st"] != "same" else "normal")
        if cur and cur.get("roi") is not None:
            axL.barh(y, cur["roi"], height=0.56, color=c, zorder=3)
            axR.barh(y, cur.get("wr", 0), height=0.56, color=c, zorder=3)
            side = "%d건 · 낙폭 %d%%" % (cur.get("n", 0), round(cur.get("mdd", 0))) if cur.get("mdd") is not None \
                else "%d건" % cur.get("n", 0)
            pv = r["prev"] or {}
            xl = max(cur["roi"], 0, pv.get("roi") or 0)
            xr = max(cur.get("wr", 0), pv.get("wr") or 0)
            tl = "%+.1f%%" % cur["roi"] + ("  (전 %+.1f)" % pv["roi"] if pv.get("roi") is not None else "")
            tr = "%d%%" % cur.get("wr", 0) + (" (전 %d)" % pv["wr"] if pv.get("wr") is not None else "")
            axL.text(xl + (hi - lo) * 0.015, y, tl, color=TX1, fontsize=11, va="center", zorder=4)
            axR.text(xr + 2, y, tr, color=TX1, fontsize=10.5 if pv else 11, va="center", zorder=4)
            fig.text(0.865, bot + (y + 0.5) / n * (top - bot), side, color=TX3, fontsize=10, va="center")
        else:
            axL.text(0.0 + (hi - lo) * 0.01, y, "권하지 않음", color=TX3, fontsize=11, va="center")
        if r["prev"] and r["prev"].get("roi") is not None:     # 바뀌기 전 값 = 흰 세로 눈금
            axL.plot([r["prev"]["roi"]] * 2, [y - 0.36, y + 0.36], color=TX1, lw=2, zorder=5)
            axR.plot([r["prev"].get("wr", 0)] * 2, [y - 0.36, y + 0.36], color=TX1, lw=2, zorder=5)
        p = r["prop"]
        if p and p.get("roi") is not None:                     # 보류 = 점선 테두리(새로 잰 값)
            axL.barh(y, p["roi"], height=0.56, fill=False, edgecolor=C_HOLD, ls=(0, (3, 2)), lw=1.6, zorder=4)
            axR.barh(y, p.get("wr", 0), height=0.56, fill=False, edgecolor=C_HOLD, ls=(0, (3, 2)), lw=1.6, zorder=4)
            axL.text(max(p["roi"], 0) + (hi - lo) * 0.015, y - 0.42,
                     "새로 잰 값 %+.1f%% · 승률 %d%% (승인 대기)" % (p["roi"], p.get("wr", 0)),
                     color=C_HOLD, fontsize=9.5, va="center", ha="left", zorder=5)

    for ax in (axL, axR):
        ax.set_ylim(-0.6, n - 0.4)
        ax.set_yticks([])
        for s in ax.spines.values():
            s.set_visible(False)
        ax.tick_params(colors=TX3, labelsize=10, length=0)
        ax.grid(axis="x", color=LINE, lw=0.8, zorder=0)
    axL.axvline(0, color=TX3, lw=1, zorder=2)
    axR.axvline(70, color=TX2, lw=1, ls=(0, (2, 2)), zorder=2)
    axR.text(70, n - 0.35, "70%", color=TX2, fontsize=9.5, ha="center", va="bottom")
    axL.set_xticks([t for t in axL.get_xticks() if axL.get_xlim()[0] <= t <= axL.get_xlim()[1]])
    axL.set_xticklabels(["%+g%%" % t if t else "0" for t in axL.get_xticks()])
    axR.set_xticks([0, 50, 100])
    axR.set_xticklabels(["0", "50", "100%"])

    upd = str(pend.get("updated") or "")
    when = upd[5:16].replace("T", " ") if len(upd) >= 16 else ""
    nn = sum(r["st"] == "new" for r in R)
    nh = sum(r["st"] == "hold" for r in R)
    fig.text(0.02, 1 - 0.38 / H, "킹스박스 · 주간 재측정" if MODE == "gate" else "킹스박스 · 전략 수치 재측정", color=TX1, fontsize=17, fontweight=600, va="center")
    fig.text(0.98, 1 - 0.38 / H, "%s KST" % when, color=TX2, fontsize=12, ha="right", va="center")
    fig.text(0.19, 1 - 0.86 / H, "1회 평균 (증거금 대비, 수수료 포함)", color=TX2, fontsize=11, va="center")
    fig.text(0.61, 1 - 0.86 / H, "승률", color=TX2, fontsize=11, va="center")
    fig.text(0.865, 1 - 0.86 / H, "표본 · 최대낙폭", color=TX2, fontsize=11, va="center")
    # 범례
    lx = 0.02
    leg = [(C_NEW, "이번에 바뀜 %d (흰 눈금 = 전 값)" % nn, False), (C_SAME, "그대로", False)]
    if MODE == "gate":
        leg.append((C_HOLD, "승인 대기 %d (점선=새로 잰 값, 앱엔 안 들어감)" % nh, True))
    for c, t, dash in leg:
        fig.patches.append(matplotlib.patches.Rectangle(
            (lx, 0.17 / H), 0.016, 0.2 / H, transform=fig.transFigure, figure=fig,
            facecolor="none" if dash else c, edgecolor=c, ls=(0, (3, 2)) if dash else "-", lw=1.4))
        fig.text(lx + 0.022, 0.27 / H, t, color=TX2, fontsize=10.5, va="center")
        lx += 0.04 + 0.0115 * len(t)
    fig.savefig(out_path, facecolor=BG)
    print("그림:", out_path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/calib-chart.png")
    ap.add_argument("--vs-prev", action="store_true", help="calib.json 을 직전 커밋과 비교")
    a = ap.parse_args()
    if a.vs_prev:
        MODE = "prev"
    draw(a.out)
