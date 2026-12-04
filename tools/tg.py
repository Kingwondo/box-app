#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
저장소에 파일이 올라오면 텔레그램으로 한 줄 보고를 보낸다.
깃허브 액션이 실행한다. 토큰은 저장소 금고(Secrets)에서 읽고, 파일에는 쓰지 않는다.

환경변수
  TG_TOKEN   봇 토큰      (secrets.TELEGRAM_TOKEN)
  TG_CHAT    보낼 주소    (secrets.TELEGRAM_CHAT)
  CHANGED    바뀐 파일들  (공백으로 구분)
  TG_CHANNEL 회원 채널 주소 (secrets.TELEGRAM_CHANNEL, 없어도 됨)
             alert.json 의 to 가 "members" 이고 이 값이 있을 때만 회원 채널로 보낸다.
"""

import json, os, subprocess, sys, urllib.parse, urllib.request

SITE = "https://dykingsbox.com"
TOKEN = os.environ.get("TG_TOKEN", "").strip()
CHAT = os.environ.get("TG_CHAT", "").strip()
CHANGED = os.environ.get("CHANGED", "").split()
CHANNEL = os.environ.get("TG_CHANNEL", "").strip()

# 회원에게 가는 글에 들어가면 안 되는 말 (운영노트 5장).
# 하나라도 있으면 회원 채널로 보내지 않고 사장님께만 보낸다.
BANNED = ["매수", "매도", "털리", "털렸", "날아가", "날아갔", "무조건", "확실히 오",
          "확실히 내", "수익 보장", "지금 사", "여기가 바닥", "게임"]


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def prev(path):
    """직전 커밋의 같은 파일. 없으면 None."""
    try:
        out = subprocess.run(["git", "show", "HEAD^:" + path],
                             capture_output=True, text=True, timeout=20)
        if out.returncode != 0:
            return None
        return json.loads(out.stdout)
    except Exception:                                   # noqa: BLE001
        return None


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:                                   # noqa: BLE001
        return None


def when(s):
    s = str(s or "")
    return s[5:16].replace("T", " ") if len(s) >= 16 else ""


# ───────────────────────────── 파일별 메시지

def msg_brief():
    d = load("brief.json")
    if not d:
        return None
    L = ["<b>🏆 킹스박스 · 시장 읽기</b>  <i>%s</i>" % esc(when(d.get("updated")))]
    face = {"pos": "🟢", "neg": "🔴"}.get(d.get("stance"), "🟠")
    L.append("")
    L.append("%s <b>%s</b>" % (face, esc(d.get("headline", ""))))
    news = d.get("news") or []
    cnt = {}
    for n in news:
        cnt[n.get("tag", "중립")] = cnt.get(n.get("tag", "중립"), 0) + 1
    if cnt:
        L.append("  " + " · ".join("%s %d" % (esc(k), v) for k, v in cnt.items()))
    big = [n for n in news if n.get("tag") in ("호재", "악재")]
    if big:
        L.append("")
        L.append("• " + esc(big[0].get("t", "")))
    w = d.get("watch") or []
    if w:
        L.append("")
        L.append("<b>오늘 조심할 것</b>")
        L.append(esc(w[0]))
    L.append("")
    L.append(SITE)
    return "\n".join(L)


def _one(o):
    if not o:
        return "없음"
    s = "손절 %d%%" % round(o["sl"] * 100)
    if o.get("vol"):
        s += " · 거래량 %s배" % (("%g" % o["vol"]))
    s += " → %+.1f%% (승률 %d%%, %d건)" % (o["roi"], o["wr"], o["n"])
    return s


def msg_calib():
    d = load("calib.json")
    if not d:
        return None
    p = prev("calib.json") or {}
    pt = p.get("tf") or {}
    NM = {"1m": "1분", "3m": "3분", "5m": "5분", "15m": "15분",
          "1h": "1시간", "4h": "4시간", "1d": "1일"}
    L = ["<b>🏆 킹스박스 · 전략 수치 재측정</b>  <i>%s</i>" % esc(when(d.get("updated")))]
    rows = []
    for k, v in (d.get("tf") or {}).items():
        o = pt.get(k) or {}
        for key, label in (("range", "역추세"), ("brk", "추세")):
            a, b = v.get(key), o.get(key)
            if json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True):
                continue
            rows.append("• <b>%s %s</b>\n  %s → %s" % (
                esc(NM.get(k, k)), label, esc(_one(b)), esc(_one(a))))
    L.append("")
    if rows:
        L += rows[:8]
        if len(rows) > 8:
            L.append("… 외 %d건" % (len(rows) - 8))
    else:
        L.append("지난번과 같습니다.")
    good = [(v["scB"]["roi"], NM.get(k, k) + " 추세 단타") for k, v in (d.get("tf") or {}).items()
            if v.get("scB") and v["scB"]["roi"] > 0]
    good += [(v["scR"]["roi"], NM.get(k, k) + " 역추세 단타") for k, v in (d.get("tf") or {}).items()
             if v.get("scR") and v["scR"]["roi"] > 0]
    if good:
        good.sort(reverse=True)
        L.append("")
        L.append("단타가 되는 조합: " + esc(", ".join(g[1] for g in good[:4])))
    L.append("")
    L.append(SITE)
    return "\n".join(L)


def msg_schedule():
    d = load("schedule.json")
    if not d:
        return None
    ev = d.get("events") or []
    L = ["<b>🏆 킹스박스 · 다음 주 일정</b>  <i>%s</i>" % esc(when(d.get("updated")))]
    L.append("")
    L.append("%d건이 올라갔습니다." % len(ev))
    hi = [e for e in ev if e.get("impact") == "high"]
    for e in hi[:4]:
        L.append("• <b>%s</b>  %s" % (esc(str(e.get("at", ""))[5:16].replace("T", " ")),
                                      esc(e.get("title", ""))))
    if not hi:
        L.append("크게 흔들 만한 일정은 없습니다.")
    L.append("")
    L.append(SITE)
    return "\n".join(L)


# ───────────────────────────── 발표 속보 (alert.json)

def _kst(s):
    """2026-12-10T22:30:00+09:00 → 12/10 22:30"""
    s = str(s or "")
    if len(s) < 16:
        return ""
    return "%d/%d %s" % (int(s[5:7]), int(s[8:10]), s[11:16])


def alert_text(d):
    """회원이 그대로 읽는 본문. 사장님이 그대로 전달할 수 있게 검수용 표시는 넣지 않는다."""
    L = ["%s <b>%s</b>" % (esc(d.get("flag") or "🇺🇸"), esc(d.get("title", "")))]
    if d.get("at"):
        L.append("<i>한국시간 %s 발표</i>" % esc(_kst(d["at"])))
    if d.get("intro"):
        L += ["", esc(d["intro"])]
    for it in d.get("items") or []:
        L += ["", "📌 <b>%s</b>" % esc(it.get("name", "")), ""]
        for key, label in (("actual", "실제"), ("forecast", "예상"), ("previous", "이전")):
            v = it.get(key)
            if v is None or str(v).strip() == "":
                if key == "actual":
                    L.append("%s : 확인 중" % label)
                continue
            L.append("%s : %s" % (label, esc(v)))
        if it.get("note"):
            L += ["", esc(it["note"])]
    lines = d.get("lines") or []
    if lines:
        L += ["", "🏆 <b>킹스박스 해석</b>"]
        for x in lines:
            L += ["", esc(x)]
    if d.get("source"):
        L += ["", "<i>출처: %s</i>" % esc(d["source"])]
    L += ["", SITE]
    return "\n".join(L)


def banned_in(d):
    blob = json.dumps(d, ensure_ascii=False)
    return [w for w in BANNED if w in blob]


def chunks(text, limit=3900):
    """텔레그램 한 통 한도(4096자)를 넘으면 빈 줄 기준으로 나눈다."""
    out, cur = [], ""
    for para in text.split("\n\n"):
        add = para if not cur else cur + "\n\n" + para
        if len(add) <= limit:
            cur = add
            continue
        if cur:
            out.append(cur)
        cur = para[:limit]
    if cur:
        out.append(cur)
    return out


def do_alert():
    """alert.json 을 보낸다. 보낸 통수를 돌려준다."""
    d = load("alert.json")
    if not d:
        return 0
    p = prev("alert.json") or {}
    if p.get("id") and p.get("id") == d.get("id") and p.get("rev") == d.get("rev"):
        print("같은 속보라 다시 보내지 않습니다:", d.get("id"))
        return 0
    body = alert_text(d)
    bad = banned_in(d)
    want_members = d.get("to") == "members"
    to_members = want_members and CHANNEL and not bad

    n = 0
    for part in chunks(body):
        send(part, CHANNEL if to_members else CHAT)
        n += 1

    # 사장님께 드리는 짧은 메모 (회원 채널에는 안 감)
    memo = ["<b>🏆 킹스박스 · 속보 메모</b>"]
    if to_members:
        memo.append("회원 채널로 보냈습니다.")
    else:
        memo.append("검수용으로 사장님께만 보냈습니다. 괜찮으면 위 글을 회원들에게 전달해 주세요.")
    if want_members and not CHANNEL:
        memo.append("⚠️ 회원 채널 주소(TELEGRAM_CHANNEL)가 금고에 없어 회원 채널로 못 보냈습니다.")
    if bad:
        memo.append("⚠️ 금지어가 있어 회원 채널로 보내지 않았습니다: " + esc(", ".join(bad)))
    if d.get("check"):
        memo.append("")
        memo.append(esc(d["check"]))
    send("\n".join(memo), CHAT)
    return n + 1


HANDLERS = [("brief.json", msg_brief),
            ("calib.json", msg_calib),
            ("schedule.json", msg_schedule)]


def send(text, chat=None):
    url = "https://api.telegram.org/bot%s/sendMessage" % TOKEN
    body = urllib.parse.urlencode({
        "chat_id": chat or CHAT, "parse_mode": "HTML",
        "disable_web_page_preview": "true", "text": text}).encode()
    req = urllib.request.Request(url, data=body)
    with urllib.request.urlopen(req, timeout=25) as r:
        j = json.loads(r.read().decode())
    if not j.get("ok"):
        raise RuntimeError(j)
    return j


def main():
    if not TOKEN or not CHAT:
        print("TG_TOKEN 또는 TG_CHAT 이 비어 있습니다. 저장소 금고를 확인하세요.", file=sys.stderr)
        return 1
    sent = 0
    if "alert.json" in CHANGED:
        try:
            sent += do_alert()
        except Exception as e:                          # noqa: BLE001
            send("<b>🏆 킹스박스</b>\n속보(alert.json)를 보내다가 문제가 있었습니다: %s" % esc(e))
            sent += 1
    for name, fn in HANDLERS:
        if name not in CHANGED:
            continue
        try:
            t = fn()
        except Exception as e:                          # noqa: BLE001
            t = "<b>🏆 킹스박스</b>\n%s 를 읽다가 문제가 있었습니다: %s" % (esc(name), esc(e))
        if not t:
            continue
        send(t)
        sent += 1
        print("보냈습니다:", name)
    if not sent:
        print("보낼 것이 없습니다. 바뀐 파일:", CHANGED)
    return 0


if __name__ == "__main__":
    sys.exit(main())
