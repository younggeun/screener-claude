"""텔레그램 봇 연결 (보내기 공용). 토큰·채팅 ID는 환경변수로만 받고 로그에 찍지 않는다.

  python -m screener.telegram check              → 봇 확인(getMe) + 채팅 ID 확인 + 연결 확인 메시지 1통
  python -m screener.telegram scan --site site    → 오늘 스캔 요약(돌파·픽·주도 그룹) 1통. 오늘 스캔이 없으면 안 보냄
  python -m screener.telegram weekly --site site  → 금요일(금요일 스캔이 없던 주는 다음 주 첫 스캔)에 주간 요약 1통 (이번 주 픽 결과·업종 변화·5일 누적 수급)
  python -m screener.telegram missing --site site --why "..." → 개장일인데 오늘 스캔 결과가 없으면 알림 1통

환경변수: TELEGRAM_BOT_TOKEN (또는 TELEGRAM_TOKEN), TELEGRAM_CHAT_ID (없으면 봇이 받은 최근 대화에서 찾는다)
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

import requests

API = "https://api.telegram.org/bot{token}/{method}"


def token() -> str | None:
    return os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_TOKEN") or None


def call(method: str, tok: str, **params) -> dict:
    try:
        r = requests.post(API.format(token=tok, method=method), json=params, timeout=15)
        return r.json()
    except (requests.RequestException, ValueError) as e:
        return {"ok": False, "description": type(e).__name__}


def chat_id(tok: str) -> tuple[str | None, str]:
    """(채팅 ID, 어디서 찾았는지). 환경변수 → 봇이 받은 최근 메시지(개인 대화) 순."""
    cid = os.environ.get("TELEGRAM_CHAT_ID")
    if cid:
        return cid, "secret"
    j = call("getUpdates", tok, limit=100, timeout=0)
    if not j.get("ok"):
        return None, f"getUpdates 실패: {j.get('description')}"
    chats = [u.get(k, {}).get("chat") for u in j.get("result", []) for k in ("message", "edited_message")]
    chats = [c for c in chats if c and c.get("type") == "private"]
    if not chats:
        return None, "봇이 받은 최근 개인 메시지가 없음 (봇에게 아무 말이나 보낸 뒤 다시 실행)"
    return str(chats[-1]["id"]), "updates"


def _plain(html_text: str) -> str:
    import html
    import re
    t = re.sub(r'<a href="([^"]*)">[^<]*</a>', lambda m: html.unescape(m.group(1)), html_text)
    return html.unescape(re.sub(r"</?b>", "", t))


def send(text: str, tok: str | None = None, cid: str | None = None, html: bool = False) -> bool:
    """html=True 면 parse_mode=HTML 로 보내고, 텔레그램이 서식을 못 읽으면 태그를 뺀 일반 글로 한 번 더 보낸다."""
    tok = tok or token()
    if not tok:
        return False
    cid = cid or chat_id(tok)[0]
    if not cid:
        return False
    if html:
        j = call("sendMessage", tok, chat_id=cid, text=text, parse_mode="HTML", disable_web_page_preview=True)
        if j.get("ok"):
            return True
        print(f"[telegram] 서식 적용 실패 → 일반 글로 다시 보냄: {j.get('description')}")
        text = _plain(text)
    j = call("sendMessage", tok, chat_id=cid, text=text, disable_web_page_preview=True)
    return bool(j.get("ok"))


def _test_mark(text: str) -> str:
    return text.replace("Claude 스크리너", "Claude 스크리너 [테스트]", 1)


def mask(x: str) -> str:
    return x[:2] + "…" + x[-2:] if len(x) > 4 else "…"


def check() -> int:
    tok = token()
    if not tok:
        print("[telegram] 토큰 없음: Secrets에 TELEGRAM_BOT_TOKEN(또는 TELEGRAM_TOKEN)이 없어요")
        return 1
    me = call("getMe", tok)
    if not me.get("ok"):
        print(f"[telegram] 토큰이 맞지 않아요: {me.get('description')}")
        return 1
    print(f"[telegram] 봇 확인: @{me['result'].get('username')}")
    hook = call("getWebhookInfo", tok).get("result", {}).get("url")
    if hook:
        print("[telegram] 이 봇은 다른 곳에 웹훅이 걸려 있어 최근 메시지로 채팅 ID를 찾을 수 없어요 → TELEGRAM_CHAT_ID를 등록해 주세요")
    cid, how = chat_id(tok)
    if not cid:
        print(f"[telegram] 채팅 ID 못 찾음: {how}")
        return 1
    print(f"[telegram] 채팅 ID 확인 ({'Secret' if how == 'secret' else '최근 대화에서 찾음'}): {mask(cid)}")
    text = "🤖 Claude 스크리너\n연결 확인 ✅ 이 봇으로 스캔 알림을 보낼 수 있어요."
    if how != "secret":
        text += f"\n\nGitHub Secrets에 TELEGRAM_CHAT_ID = {cid} 로 등록해 주세요."
    ok = send(text, tok, cid)
    print(f"[telegram] 확인 메시지 {'보냄' if ok else '실패'}")
    return 0 if ok else 1


SITE_URL = os.environ.get("SITE_URL", "https://screener-claude.pages.dev/")


def scan_summary(site: Path, force: bool = False, test: bool = False) -> int:
    from datetime import timedelta, timezone

    from kis.brief import telegram_text
    KST = timezone(timedelta(hours=9))
    today = datetime.now(KST).date().isoformat()
    try:
        d = json.loads((site / "dates.json").read_text())[0]
        rep = json.loads((site / "reports" / f"{d}.json").read_text())
    except (OSError, ValueError, IndexError):
        print("[telegram] 스캔 결과 없음 → 안 보냄")
        return 0
    if d != today and not force:
        print(f"[telegram] 오늘({today}) 스캔 아님 (최신 {d}) → 안 보냄")
        return 0
    try:
        sec = json.loads((site / "sectors" / f"{d}.json").read_text())
    except (OSError, ValueError):
        sec = None
    if not token():
        print("[telegram] 토큰 없음 → 안 보냄")
        return 0
    try:
        grp = json.loads((site / "groups" / f"{d}.json").read_text())
    except (OSError, ValueError):
        grp = None
    extra = {}
    for k, p in (("mood", f"mood/{d}.json"), ("series", "mood/series.json"), ("cal", "cal/latest.json")):   # 시장 수급·변동성·일정. 없으면 그 줄만 빠진다
        try:
            extra[k] = json.loads((site / p).read_text())
        except (OSError, ValueError):
            pass
    try:
        text = telegram_text(rep, sec, SITE_URL, grp, **extra)
    except Exception as e:  # noqa: BLE001  새로 넣은 수급 줄 때문에 요약이 통째로 안 가는 일이 없게
        print(f"[telegram] 수급 줄 빼고 보냄: {type(e).__name__}")
        text = telegram_text(rep, sec, SITE_URL, grp)
    ok = send(_test_mark(text) if test else text, html=True)
    print(f"[telegram] {d} 스캔 요약 {'보냄' if ok else '실패'}")
    return 0


def _kst():
    from datetime import timedelta, timezone
    return datetime.now(timezone(timedelta(hours=9)))


def week_to_send(dates: list[str], today, force: bool = False, opens: set[str] | None = None, sent: str | None = None) -> list[str]:
    """오늘 보낼 주간 요약의 스캔 날짜들(오름차순), 없으면 [].
    그 주 마지막 거래일 스캔이면 이번 주 (금요일이 휴장이면 목요일, 목·금 휴장이면 수요일). opens: 앞으로 열리는 날들(한투 달력), 모르면 None → 금요일만.
    그날 못 보낸 주는 다음 주 첫 스캔 때 보낸다. sent: 마지막으로 보낸 주의 마지막 날 (같은 주를 두 번 보내지 않게)."""
    from datetime import date, timedelta
    mon = lambda d: date.fromisoformat(d) - timedelta(days=date.fromisoformat(d).weekday())  # noqa: E731
    ds = sorted(dates, reverse=True)
    if not ds or (ds[0] != today.isoformat() and not force):
        return []
    left = [(today + timedelta(days=i)).isoformat() for i in range(1, 5 - today.weekday())]     # 이번 주 남은 평일
    last = not left or (opens is not None and not any(d in opens for d in left))
    done = lambda d: bool(sent) and mon(d) <= mon(sent)  # noqa: E731
    if force or (last and not done(ds[0])):
        end = ds[0]
    elif len(ds) > 1 and mon(ds[1]) != mon(ds[0]) and (not done(ds[1]) if sent else date.fromisoformat(ds[1]).weekday() != 4):
        end = ds[1]
    else:
        return []
    return sorted(d for d in ds if mon(d) == mon(end))


def open_days(today) -> set[str] | None:
    """앞으로 열리는 날들 (한투 휴장일 달력, 하루 한 번). 금요일이거나 못 받으면 None."""
    if today.weekday() >= 4:
        return None
    try:
        from kis.client import KisClient
        rows = KisClient().holidays(today)
        if not any(r["date"] > today.isoformat() for r in rows):
            raise ValueError("빈 달력")
        return {r["date"] for r in rows if r["open"]}
    except Exception as e:  # noqa: BLE001
        print(f"[telegram] 휴장일 달력 못 받음: {type(e).__name__} (금요일이나 다음 주 첫 스캔 때 보냄)")
        return None


def weekly(site: Path, force: bool = False, test: bool = False) -> int:
    from kis.brief import weekly_text
    now = _kst()
    try:
        dates = json.loads((site / "dates.json").read_text())
    except (OSError, ValueError):
        dates = []
    mark = site / "weekly.json"
    try:
        sent = json.loads(mark.read_text())["to"]
    except (OSError, ValueError, KeyError):
        sent = None
    fresh = bool(dates) and max(dates) == now.date().isoformat()
    week = week_to_send(dates, now.date(), force, open_days(now.date()) if fresh and not force else None, sent)
    if not week:
        print(f"[telegram] 주간 요약 보낼 날 아님 (최신 스캔 {dates[0] if dates else '없음'}) → 안 보냄")
        return 0
    last = week[-1]

    def load(p):
        try:
            return json.loads((site / p).read_text())
        except (OSError, ValueError):
            return None
    text = weekly_text(week, load("track.json"), load(f"sectors/{last}.json"), load(f"flows/{last}.json"), SITE_URL,
                       [r for r in (load(f"reports/{d}.json") for d in week) if r])
    if test:
        text = _test_mark(text)
    if not token():
        print("[telegram] 토큰 없음 → 안 보냄")
        return 0
    ok = send(text, html=True)
    if ok and not test:
        mark.write_text(json.dumps({"to": last}))
    print(f"[telegram] 주간 요약 {week[0]}~{last} {'보냄' if ok else '실패'}")
    return 0


def market_open_today() -> bool | None:
    """코스피 일봉에 오늘 봉이 있으면 개장일. 확인 못 하면 None. (한투 토큰을 쓰지 않으려고 네이버 일봉으로 본다)"""
    try:
        from .data import _ohlcv_naver
        df = _ohlcv_naver("KOSPI", 5)
        return df.index[-1].date() == _kst().date()
    except Exception:  # noqa: BLE001
        return None


def missing(site: Path, why: str) -> int:
    today = _kst().date().isoformat()
    if (site / "reports" / f"{today}.json").exists():
        print(f"[telegram] {today} 스캔 결과 있음 → 알림 없음")
        return 0
    is_open = market_open_today()
    if is_open is False:
        print(f"[telegram] {today} 휴장일 → 알림 없음")
        return 0
    text = (f"🤖 Claude 스크리너\n⚠️ {int(today[5:7])}/{int(today[8:10])} 스캔 결과가 아직 없어요\n{why}"
            + ("\n(오늘 개장 여부는 확인하지 못했어요)" if is_open is None else "")
            + "\n\n직접 돌리려면 GitHub → Actions → nightly-scan → Run workflow")
    if not token():
        print("[telegram] 토큰 없음 → 안 보냄")
        return 0
    print(f"[telegram] 누락 알림 {'보냄' if send(text) else '실패'}")
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["check", "scan", "weekly", "missing"])
    ap.add_argument("--why", default="오늘 스캔이 아직 없어요")
    ap.add_argument("--site", default="site")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--test", action="store_true", help="최신 스캔으로 [테스트] 표시를 붙여 보냄")
    a = ap.parse_args()
    if a.cmd == "check":
        sys.exit(check())
    if a.cmd == "weekly":
        sys.exit(weekly(Path(a.site), a.force or a.test, a.test))
    if a.cmd == "missing":
        sys.exit(missing(Path(a.site), a.why))
    sys.exit(scan_summary(Path(a.site), a.force or a.test, a.test))
