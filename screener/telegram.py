"""텔레그램 봇 연결 (보내기 공용). 토큰·채팅 ID는 환경변수로만 받고 로그에 찍지 않는다.

  python -m screener.telegram check   → 봇 확인(getMe) + 채팅 ID 확인 + 연결 확인 메시지 1통

환경변수: TELEGRAM_BOT_TOKEN (또는 TELEGRAM_TOKEN), TELEGRAM_CHAT_ID (없으면 봇이 받은 최근 대화에서 찾는다)
"""
from __future__ import annotations

import os
import sys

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


def send(text: str, tok: str | None = None, cid: str | None = None) -> bool:
    tok = tok or token()
    if not tok:
        return False
    cid = cid or chat_id(tok)[0]
    if not cid:
        return False
    j = call("sendMessage", tok, chat_id=cid, text=text, disable_web_page_preview=True)
    return bool(j.get("ok"))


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
    text = "스크리너 연결 확인 ✅ 이 봇으로 스캔 알림을 보낼 수 있어요."
    if how != "secret":
        text += f"\n\nGitHub Secrets에 TELEGRAM_CHAT_ID = {cid} 로 등록해 주세요."
    ok = send(text, tok, cid)
    print(f"[telegram] 확인 메시지 {'보냄' if ok else '실패'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(check() if sys.argv[1:] == ["check"] else 2)
