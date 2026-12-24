#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
저장소에 파일이 올라오면 텔레그램으로 한 줄 보고를 보낸다.
깃허브 액션이 실행한다. 토큰은 저장소 금고(Secrets)에서 읽고, 파일에는 쓰지 않는다.

환경변수
  TG_TOKEN   봇 토큰      (secrets.TELEGRAM_TOKEN)
  TG_CHAT    보낼 주소    (secrets.TELEGRAM_CHAT)
  CHANGED    바뀐 파일들  (공백으로 구분)
"""

import json, os, subprocess, sys, urllib.parse, urllib.request

SITE = "https://dykingsbox.com"
TOKEN = os.environ.get("TG_TOKEN", "").strip()
CHAT = os.environ.get("TG_CHAT", "").strip()
CHANGED = os.environ.get("CHANGED", "").split()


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

def _stale(s, hours):
    import datetime as _dt
    try:
        t = _dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=_dt.timezone(_dt.timedelta(hours=9)))
        return (_dt.datetime.now(_dt.timezone.utc) - t).total_seconds() > hours * 3600
    except Exception:
        return True


def msg_brief():
    """앱 '지금 시장 읽기'와 같은 글을 그대로 보낸다 (사용자 지시: 앱과 텔레그램 내용 일치)."""
    d = load("brief.json")
    if not d:
        return None
    L = ["<b>🏆 킹스박스 · 지금 시장 읽기</b>  <i>%s</i>" % esc(when(d.get("updated")))]
    face = {"pos": "🟢", "neg": "🔴"}.get(d.get("stance"), "🟠")
    L += ["", "%s <b>%s</b>" % (face, esc(d.get("headline", "")))]
    for x in d.get("lines") or []:
        L += ["", esc(x)]
    news = d.get("news") or []
    if news:
        L += ["", "<b>주요 소식</b>"]
        for n in news[:6]:
            L.append("")
            L.append("[%s] <b>%s</b>" % (esc(n.get("tag", "중립")), esc(n.get("t", ""))))
            if n.get("why"):
                L.append(esc(n["why"]))
    # 순서·소제목은 앱 index.html brFill 과 똑같이 맞춘다. 한쪽을 바꾸면 다른 쪽도 같이 바꾼다.
    ta = d.get("ta4h") or {}
    if _stale(ta.get("updated"), 9):
        ta = {}  # 앱처럼 9시간 넘은 분석은 뺀다
    if ta.get("lines") or ta.get("up") or ta.get("down"):
        L += ["", "<b>📊 비트코인 4시간봉</b>"]
        for x in (ta.get("lines") or [])[:2]:
            L.append(esc(x))
        for k, face in (("up", "🟢"), ("down", "🔴")):
            o = ta.get(k) or {}
            if o.get("range"):
                L += ["", "%s <b>%s</b>" % (face, esc(o["range"]))]
                if o.get("t"):
                    L.append(esc(o["t"]))
        if ta.get("src"):
            L += ["", "<i>시세: %s</i>" % esc(ta["src"])]
    tips = [x if isinstance(x, dict) else {"t": x} for x in (d.get("tips") or [])]
    if tips:
        L += ["", "<b>💡 오늘의 꿀팁</b>"]
        for x in tips[:6]:
            L.append("• " + (("[%s] " % esc(x["when"])) if x.get("when") else "") + esc(x.get("t", "")))
    w = d.get("watch") or []
    if w:
        L += ["", "<b>오늘 조심할 것</b>"]
        for x in w[:4]:
            L.append("• " + esc(x))
    L += ["", SITE]
    return "\n".join(L)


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


_SHOW = ("sl", "vol", "scap", "roi", "wr", "n")


def _vsame(a, b):
    """회원이 보는 숫자가 같으면 True (잰 날짜·미결 비율만 다른 줄은 '반영'으로 보고하지 않는다)."""
    if a is None or b is None:
        return a is b
    return all(a.get(k) == b.get(k) for k in _SHOW)


NM_ALL = {"1m": "1분", "3m": "3분", "5m": "5분", "15m": "15분", "30m": "30분",
          "1h": "1시간", "4h": "4시간", "1d": "1일"}
KN_ALL = {"range": "역추세", "brk": "추세", "scR": "역추세 단타", "scB": "추세 단타"}


def _roi(o):
    return "권하지 않음" if o is None else "%+.1f%%" % o.get("roi", 0)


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
    NM = NM_ALL
    L = ["<b>🏆 킹스박스 · 전략 수치 재측정</b>  <i>%s</i>" % esc(when(d.get("updated")))]
    rows = []
    for k, v in (d.get("tf") or {}).items():
        o = pt.get(k) or {}
        for key, label in (("range", "역추세"), ("brk", "추세")):
            a, b = v.get(key), o.get(key)
            if k not in pt or _vsame(a, b):            # 날짜·미결 비율만 다른 줄은 안 바뀐 것
                continue
            rows.append("• <b>%s %s</b>\n  %s → %s" % (
                esc(NM.get(k, k)), label, esc(_one(b)), esc(_one(a))))
    L.append("")
    if rows:
        L += rows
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


def _row(o, key):
    if o is None:
        return "권하지 않음"
    s = "승률 %d%% · %+.1f%%" % (o.get("wr", 0), o.get("roi", 0))
    if key in ("range", "brk") and o.get("sl"):
        s += " · 손절 %d%%" % round(o["sl"] * 100)
    if key == "brk" and o.get("vol"):
        s += " · 거래량 %g배" % o["vol"]
    return s + " (%d건)" % o.get("n", 0)


def cap_calib():
    """calib.json 이 올라왔을 때 그림과 함께 보낼 짧은 설명."""
    d = load("calib.json")
    if not d:
        return None
    pt = (prev("calib.json") or {}).get("tf") or {}
    ch = []
    for k, v in (d.get("tf") or {}).items():
        if k not in pt:
            continue
        for key in ("range", "brk"):
            a, b = v.get(key), (pt.get(k) or {}).get(key)
            if not _vsame(a, b):
                ch.append("%s %s %s→%s" % (NM_ALL.get(k, k), KN_ALL[key], _roi(b), _roi(a)))
    L = ["<b>🏆 전략 수치 재측정</b>  <i>%s</i>" % esc(when(d.get("updated")))]
    L.append("✅ 바뀜 %d줄" % len(ch) + (": " + esc(", ".join(ch)) if ch else " (지난번과 같음)"))
    L.append(SITE)
    t = "\n".join(L)
    return t if len(t) <= 1000 else t[:990] + "…"


def cap_calib_gate():
    """그림과 함께 보낼 짧은 설명 (텔레그램 사진 설명 한도 1024자)."""
    d = load("calib-pending.json")
    if not d:
        return None
    ap = [a for a in (d.get("applied") or []) if not a.get("quiet") and not _vsame(a.get("cur"), a.get("new"))]
    held = sorted([h for h in (d.get("held") or []) if not h.get("quiet")], key=lambda h: not h.get("ok"))
    nm = lambda a: "%s %s" % (NM_ALL.get(a["tf"], a["tf"]), KN_ALL.get(a["key"], a["key"]))
    L = ["<b>🏆 주간 재측정</b>  <i>%s</i>" % esc(when(d.get("updated")))]
    L.append("✅ 바뀜 %d줄" % len(ap) + (": " + esc(", ".join("%s %s→%s" % (nm(a), _roi(a.get("cur")), _roi(a.get("new")))
                                                            for a in ap[:6])) if ap else ""))
    L.append("⏸ 승인 대기 %d줄" % len(held) + (": " + esc(", ".join("%s(%s)" % (nm(h), h.get("why", "")) for h in held[:5]))
                                         if held else ""))
    if held:
        L.append("앱은 그대로입니다. 넣으시려면 Claude에게 <b>\"반영\"</b> (기준 통과한 줄만 들어갑니다)")
    L.append(SITE)
    t = "\n".join(L)
    return t if len(t) <= 1000 else t[:990] + "…"


def msg_calib_gate():
    """주간 재측정 뒤 calib_gate.py 가 남긴 결과. 자동 반영한 줄과 보류한 줄을 나눠 보고한다."""
    d = load("calib-pending.json")
    if not d:
        return None
    NM = {"1m": "1분", "3m": "3분", "5m": "5분", "15m": "15분",
          "1h": "1시간", "4h": "4시간", "1d": "1일"}
    KN = {"range": "역추세", "brk": "추세", "scR": "역추세 단타", "scB": "추세 단타"}
    L = ["<b>🏆 킹스박스 · 주간 재측정 결과</b>  <i>%s</i>" % esc(when(d.get("updated")))]
    ap = [a for a in (d.get("applied") or []) if a.get("by") != "owner" and not a.get("quiet")
          and not _vsame(a.get("cur"), a.get("new"))]
    quiet = [a for a in (d.get("applied") or []) if a.get("quiet")]
    heldq = [h for h in (d.get("held") or []) if h.get("quiet")]
    L.append("")
    L.append("<b>✅ 앱에 들어간 줄</b>")
    if ap:
        for a in ap:
            L.append("• %s %s\n  %s → <b>%s</b>" % (esc(NM.get(a["tf"], a["tf"])), KN.get(a["key"], a["key"]),
                                                  esc(_row(a["cur"], a["key"])), esc(_row(a["new"], a["key"]))))
    else:
        L.append("없음")
    if quiet:
        L.append("<i>(이미 '권하지 않습니다'인 %d줄은 숫자만 새로 고침 — 회원이 보는 결론은 같음)</i>" % len(quiet))
    held = sorted([h for h in (d.get("held") or []) if not h.get("quiet")], key=lambda h: not h.get("ok"))
    L.append("")
    L.append("<b>⏸ 승인 대기 (앱은 그대로)</b>")
    if held:
        for h in held[:14]:
            L.append("• %s %s\n  %s → %s\n  <i>%s</i>" % (
                esc(NM.get(h["tf"], h["tf"])), KN.get(h["key"], h["key"]),
                esc(_row(h["cur"], h["key"])), esc(_row(h["new"], h["key"])), esc(h.get("why", ""))))
        if len(held) > 14:
            L.append("… 외 %d줄" % (len(held) - 14))
        L.append("")
        L.append("넣으시려면 Claude에게 <b>\"반영\"</b>이라고 보내주세요. 기준을 통과한 줄만 들어갑니다.")
    else:
        L.append("없음")
    if heldq:
        L.append("<i>(이미 '권하지 않습니다'인 줄의 숫자 %d개도 승인 때 함께 새로 고칩니다)</i>" % len(heldq))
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


HANDLERS = [("brief.json", msg_brief),
            ("calib.json", msg_calib),
            ("calib-pending.json", msg_calib_gate),
            ("schedule.json", msg_schedule)]


def send(text):
    url = "https://api.telegram.org/bot%s/sendMessage" % TOKEN
    body = urllib.parse.urlencode({
        "chat_id": CHAT, "parse_mode": "HTML",
        "disable_web_page_preview": "true", "text": text}).encode()
    req = urllib.request.Request(url, data=body)
    with urllib.request.urlopen(req, timeout=25) as r:
        j = json.loads(r.read().decode())
    if not j.get("ok"):
        raise RuntimeError(j)
    return j


def send_photo(path, caption):
    """multipart 로 사진 한 장 + 설명 보내기 (표준 라이브러리만)."""
    import uuid
    url = "https://api.telegram.org/bot%s/sendPhoto" % TOKEN
    b = uuid.uuid4().hex
    parts = []
    for k, v in (("chat_id", CHAT), ("parse_mode", "HTML"), ("caption", caption)):
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (b, k, v)).encode())
    with open(path, "rb") as f:
        img = f.read()
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"calib.png\"\r\n"
                  "Content-Type: image/png\r\n\r\n" % b).encode() + img + b"\r\n")
    parts.append(("--%s--\r\n" % b).encode())
    req = urllib.request.Request(url, data=b"".join(parts),
                                 headers={"Content-Type": "multipart/form-data; boundary=%s" % b})
    with urllib.request.urlopen(req, timeout=40) as r:
        j = json.loads(r.read().decode())
    if not j.get("ok"):
        raise RuntimeError(j)
    return j


def main():
    if not TOKEN or not CHAT:
        print("TG_TOKEN 또는 TG_CHAT 이 비어 있습니다. 저장소 금고를 확인하세요.", file=sys.stderr)
        return 1
    sent = 0
    for name, fn in HANDLERS:
        if name not in CHANGED:
            continue
        chart = os.environ.get("CHART", "")
        caps = {"calib-pending.json": cap_calib_gate, "calib.json": cap_calib}
        if name in caps and chart and os.path.exists(chart):
            try:                                        # 그림 + 짧은 설명. 실패하면 아래 글 보고로.
                send_photo(chart, caps[name]())
                sent += 1
                print("보냈습니다(그림):", name)
                continue
            except Exception as e:                      # noqa: BLE001
                print("그림 보내기 실패, 글로 보냅니다:", e, file=sys.stderr)
        try:
            t = fn()
        except Exception as e:                          # noqa: BLE001
            t = "<b>🏆 킹스박스</b>\n%s 를 읽다가 문제가 있었습니다: %s" % (esc(name), esc(e))
        if not t:
            continue
        for part in chunks(t):
            send(part)
            sent += 1
        print("보냈습니다:", name)
    if not sent:
        print("보낼 것이 없습니다. 바뀐 파일:", CHANGED)
    return 0


if __name__ == "__main__":
    sys.exit(main())
