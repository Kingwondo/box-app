#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
주간 재측정 결과 중 '자동으로 앱에 넣어도 되는 줄'만 calib.json 에 넣는다.

소유자 규칙 (2026-12-05)
  · 승률 70% 이상 · 1회 평균 플러스 · 표본 30건 이상인 줄만 자동 반영
  · 지금 "권하지 않습니다"인 줄이 1회 평균 플러스·30건 이상·승률 30% 이상으로 나오면 자동으로 연다
    (회원에게 자리를 주는 쪽. 소유자 12/5: 너무 방어적이면 안 된다)
  · 손절·거래량 조건이 그대로이고 승률·평균이 둘 다 나아진 줄은 70% 미만이어도 자동 반영
  · 지금 화면에 보이는 승률보다 낮아지는 줄, "권하지 않습니다"로 바뀌는 줄은 자동 반영하지 않음
  · (12/8) 계좌 낙폭 대비 누적 수익(score)이 지금보다 나아진 줄은 손절 조건이 바뀌어도 자동 반영
  · 나머지는 보류. calib-pending.json 에 남기고 소유자 텔레그램으로 보고.
    소유자가 "반영"이라고 하면  --apply-pending  으로 넣는다.

★ 2026-12-25 소유자 결정: 전략 숫자는 승인 없이 앱에 넣지 않는다 (AUTO = False).
  위 '자동 반영' 기준을 통과한 줄도 calib.json 에 쓰지 않고 '기준 통과'(ok) 표시로 보류에 남긴다.
  승인을 받으면  --apply-pending good (기준 통과분만) / all / 줄 이름  으로 넣는다.

줄 = 봉(1분~1일) × 역추세(range)·추세(brk)·역추세 단타(scR)·추세 단타(scB).

calib.json 이 아직 없으면 index.html 의 CFG(12/4 측정값)를 현재값으로 본다.
앱은 calib.json 의 봉을 통째로 읽고(range·brk 가 null 이면 '권하지 않습니다'),
봉이 4개 이상 있어야 파일을 쓴다. 그래서 보류한 줄도 현재값을 그대로 적어 둔다.

사용법
  python3 tools/calib_gate.py --new calib-new.json          (측정 직후)
  python3 tools/calib_gate.py --apply-pending [good|all|1h.range,4h.brk,...]
"""

import argparse, json, os, re, sys, time

TFS = ["1m", "3m", "5m", "15m", "30m", "1h", "4h", "1d"]
KEYS = ["range", "brk", "scR", "scB"]
AUTO = False                 # True 면 기준을 통과한 줄을 승인 없이 바로 넣는다 (12/25 소유자: 끔)
MIN_WR, MIN_N = 70, 30
MIN_OPEN_WR = 30             # 막혀 있던 자리를 자동으로 열 때의 최소 승률


def load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:                                   # noqa: BLE001
        return None


def save(p, d):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
        f.write("\n")


def defaults(index="index.html"):
    """index.html 의 var CFG={...}; 를 읽어 파이썬 dict 로."""
    s = open(index, encoding="utf-8").read()
    m = re.search(r"var CFG=(\{.*?\n\});", s, re.S)
    if not m:
        raise SystemExit("index.html 에서 CFG 를 못 찾았습니다")
    js = m.group(1).replace("'", '"')
    js = re.sub(r"([{,\s])([A-Za-z_]\w*)\s*:", r'\1"\2":', js)
    return json.loads(js)


def app_ok(key, o):
    """앱의 applyCalib 가 받아주는 값인지 (index.html 의 chk 와 같은 조건)."""
    if o is None or o.get("keep"):
        return True
    if key in ("scR", "scB"):
        return (o.get("n") or 0) >= 30
    if not ((o.get("n") or 0) >= 30 and (o.get("roi") or 0) > 0):
        return False
    if not (0 < (o.get("sl") or 0) <= 0.6 and 0 <= (o.get("wr") or -1) <= 100):
        return False
    if key == "brk" and not (0 <= o.get("vol", -1) <= 5):
        return False
    return True


def same(a, b):
    # at(잰 날)·op(미결 비율)는 앱이 안 쓰는 값이라 비교에서 뺀다. 안 빼면 숫자가 그대로인 줄도
    # '자동 반영'으로 보고된다 (12/9 03:00 보고에서 4시간·1일 줄이 그렇게 잘못 보였음).
    strip = lambda o: None if o is None else {k: v for k, v in o.items() if k not in ("at", "op")}
    return json.dumps(strip(a), sort_keys=True) == json.dumps(strip(b), sort_keys=True)


def current():
    """지금 앱이 쓰는 값: calib.json 이 있으면 그것, 없는 봉·줄은 index.html 기본값."""
    base = defaults()
    cur = load("calib.json") or {}
    out = {}
    for tf in TFS:
        t = (cur.get("tf") or {}).get(tf)
        row = dict(base.get(tf) or {})
        if t and (t.get("bars") or 0) >= 400:
            for k in KEYS:
                if k in ("scR", "scB") and not (t.get(k) and t[k].get("n", 0) >= 30):
                    continue                            # 앱도 이건 기본값을 둔다
                row[k] = t.get(k)
            row["_bars"], row["_src"] = t.get("bars"), t.get("src")
        out[tf] = row
    return out


def is_open(key, o):
    """회원 화면에서 그 줄이 '자리'로 열려 있는지. 스윙은 값이 있으면, 단타는 1회 평균이 플러스면."""
    if o is None:
        return False
    return (o.get("roi") or 0) > 0


def why_hold(key, cur, new):
    """자동 반영하면 None, 보류하면 그 이유."""
    if not is_open(key, new) or (new.get("n") or 0) < MIN_N:
        if new is None:
            return "쓸 조합 없음 → 앱이 '권하지 않습니다'로 바뀜"
        if (new.get("n") or 0) < MIN_N:
            return "표본 %d건 (30건 미만)" % new.get("n", 0)
        return "1회 평균 마이너스 → '권하지 않습니다'로 바뀜"
    if not is_open(key, cur):
        # 지금 막혀 있던 줄이 플러스로 나오면 연다 (참고용). 다만 10번 중 7번 넘게 지는 줄은
        # 회원이 보기에 신뢰를 깎으니 소유자 확인을 받는다. 지금 열려 있는 줄 중 가장 낮은 승률이 36%.
        if new.get("wr", 0) < MIN_OPEN_WR:
            return "새로 여는 자리인데 승률 %d%% (%d%% 미만)" % (new["wr"], MIN_OPEN_WR)
        return None
    # 소유자 12/8 "자동으로 체크하고 더 나은 쪽으로": 계좌 낙폭 대비 누적 수익(score, 교차·시드 10%)이
    # 지금 줄보다 나아지면 손절 조건이 바뀌어도 자동 반영 (플러스·30건·승률 30% 이상일 때만)
    ns, cs_ = new.get("score"), cur.get("score")
    if ns is not None and new.get("wr", 0) >= MIN_OPEN_WR and (cs_ is None or ns > cs_):
        return None
    if (new.get("wr", 0) >= cur.get("wr", 0) and new.get("roi", 0) >= cur.get("roi", 0)
            and new.get("sl") == cur.get("sl") and new.get("vol") == cur.get("vol")
            and new.get("scap") == cur.get("scap")):
        return None             # 손절·거래량 조건은 같고 승률·평균이 둘 다 나아진 줄: 회원에게 손해 없음
    if new.get("wr", 0) < MIN_WR:
        if new.get("sl") != cur.get("sl") or new.get("vol") != cur.get("vol"):
            return "승률 %d%% (70%% 미만) · 손절·거래량 조건이 바뀜" % new["wr"]
        return "승률 %d%% (70%% 미만) · 평균이나 승률이 내려감" % new["wr"]
    if new.get("wr", 0) < cur.get("wr", 0):
        return "승률이 지금(%d%%)보다 낮아짐" % cur["wr"]
    return None


def write_calib(cur, bars, measured_at):
    """cur(봉→줄) 를 calib.json 으로. 앱이 다르게 읽을 봉(기본값이 앱 기준에 안 맞는 봉)은 빼서
    앱이 index.html 값을 그대로 쓰게 둔다. 그런 봉이 많아 4개가 안 되면 쓰지 않는다."""
    tf_out, skipped = {}, []
    for tf in TFS:
        r = dict(cur[tf])
        for k in ("range", "brk"):
            o = r.get(k)
            # 지금 화면에 '표본이 적어 참고만'으로 보이는 줄(1분 추세 22건)은 그대로 두라는 표시
            if o and (o.get("n") or 0) < 30 and (o.get("roi") or 0) > 0 and "at" not in o:
                r[k] = dict(o, keep=True)
        if not all(app_ok(k, r.get(k)) for k in KEYS):
            skipped.append(tf)
            continue
        b = r.get("_bars") or bars.get(tf)
        if not b:
            skipped.append(tf)
            continue
        e = {k: r.get(k) for k in KEYS}
        e["bars"], e["src"] = b, r.get("_src") or "binance"
        tf_out[tf] = e
    if len(tf_out) < 4:
        return False, skipped
    save("calib.json", {"updated": measured_at, "minN": MIN_N, "gate": {"minWr": MIN_WR},
                        "tf": tf_out})
    return True, skipped


def gate(new_path):
    new = load(new_path)
    if not new or not new.get("tf"):
        raise SystemExit("측정 결과가 없습니다: %s" % new_path)
    at = new.get("updated") or time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    day = at[:10]
    cur = current()
    applied, held = [], []
    bars = {}
    for tf in TFS:
        m = new["tf"].get(tf)
        if not m:
            continue
        bars[tf] = m.get("bars")
        for k in KEYS:
            c, n = cur[tf].get(k), m.get(k)
            if same(c, n):
                continue
            if not is_open(k, c) and not is_open(k, n):
                # 지금도 막혀 있고 새로 재도 막힌 줄: 회원이 보는 결론은 같으니 숫자만 조용히 갱신
                if n is None or (k in ("scR", "scB") and (n.get("n") or 0) < MIN_N):
                    continue
                if not AUTO:
                    held.append({"tf": tf, "key": k, "cur": c, "new": n, "ok": True, "quiet": True,
                                 "why": "막힌 줄의 숫자만 새로 고침"})
                    continue
                n = dict(n, at=day)
                applied.append({"tf": tf, "key": k, "cur": c, "new": n, "quiet": True})
                cur[tf][k] = n
                continue
            w = why_hold(k, c, n)
            if w is None and not app_ok(k, n):
                w = "앱 검사 기준에 안 맞음"
            if w:
                held.append({"tf": tf, "key": k, "cur": c, "new": n, "why": w})
            elif not AUTO:
                held.append({"tf": tf, "key": k, "cur": c, "new": n, "ok": True,
                             "why": "기준 통과 · 승인하시면 반영"})
            else:
                n = dict(n, at=day)
                applied.append({"tf": tf, "key": k, "cur": c, "new": n})
                cur[tf][k] = n
    for tf in bars:                                     # 이번에 잰 봉은 건수·출처도 새로
        if new["tf"][tf].get("bars"):
            cur[tf]["_bars"] = new["tf"][tf]["bars"]
            cur[tf]["_src"] = new["tf"][tf].get("src")
    # 적용 못 하는 봉(기본값이 앱 기준에 안 맞는 봉)에 들어간 자동 반영은 보류로 돌린다
    for a in list(applied):
        tf = a["tf"]
        if not all(app_ok(k, cur[tf].get(k)) or (cur[tf].get(k) or {}).get("roi", 0) > 0
                   for k in KEYS):
            applied.remove(a)
            cur[tf][a["key"]] = a["cur"]
            a["new"] = {k: v for k, v in a["new"].items() if k != "at"}
            a["why"] = "같은 봉의 다른 줄이 표본 30건 미만이라 이 봉은 손대지 않음"
            held.append(a)
    wrote = False
    if applied:
        wrote, _ = write_calib(cur, bars, at)
        if not wrote:
            for a in applied:
                a["why"] = "앱에 넣을 수 있는 봉이 4개 미만"
                a["new"] = {k: v for k, v in a["new"].items() if k != "at"}
            held += applied
            applied = []
    save("calib-pending.json", {"updated": at, "minWr": MIN_WR, "applied": applied,
                                "held": held, "measured": new["tf"]})
    print("자동 반영 %d줄 · 보류 %d줄 · calib.json %s" % (
        len(applied), len(held), "갱신" if wrote else "그대로"))
    return 0


def apply_pending(which):
    p = load("calib-pending.json")
    if not p:
        raise SystemExit("calib-pending.json 이 없습니다")
    good = which == "good"                              # 기준을 통과한 줄만
    want = None if which in ("", "all", "good") else {w.strip() for w in which.split(",") if w.strip()}
    at = p.get("updated") or time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    day = (time.strftime("%Y-%m-%d") if not at else at[:10])
    cur = current()
    done, left = [], []
    for h in p.get("held") or []:
        name = "%s.%s" % (h["tf"], h["key"])
        if (good and not h.get("ok")) or (want is not None and name not in want):
            left.append(h)
            continue
        n = h["new"]
        cur[h["tf"]][h["key"]] = None if n is None else dict(n, at=day)
        done.append(h)
    bars = {tf: (v or {}).get("bars") for tf, v in (p.get("measured") or {}).items()}
    for tf, v in (p.get("measured") or {}).items():
        if v and v.get("bars") and tf in cur:
            cur[tf]["_bars"], cur[tf]["_src"] = v["bars"], v.get("src")
    ok, skipped = write_calib(cur, bars, at)
    if not ok:
        raise SystemExit("앱에 넣을 수 있는 봉이 4개 미만이라 쓰지 않았습니다")
    p["applied"] = (p.get("applied") or []) + [dict(h, by="owner") for h in done]
    p["held"] = left
    save("calib-pending.json", p)
    print("보류분 %d줄 반영 · 남은 보류 %d줄%s" % (
        len(done), len(left), (" · 앱 기준에 안 맞아 뺀 봉: " + ",".join(skipped)) if skipped else ""))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--new")
    ap.add_argument("--apply-pending", nargs="?", const="all")
    a = ap.parse_args()
    if a.apply_pending is not None:
        sys.exit(apply_pending(a.apply_pending))
    if not a.new:
        ap.error("--new 또는 --apply-pending")
    sys.exit(gate(a.new))
