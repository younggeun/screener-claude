"""Claude 전용 Slack 봇으로 글·스레드 댓글 올리기 (Slack Web API).

읽기·검색은 기존 Slack MCP(사용자 계정)로 하고, 쓰기만 이 봇으로 한다.
봇 명의라서 Young 계정 글과 달리 휴대폰 알림이 오고, 실제 bot_id로 AI 발신자를 가를 수 있다.

환경변수
  CLAUDE_SLACK_BOT_TOKEN          Bot User OAuth Token (xoxb-…). 비밀값: 응답·로그·오류 문구에 절대 안 남긴다.
  CLAUDE_SLACK_ALLOWED_CHANNELS   올려도 되는 채널 id, 쉼표 구분 (예: C0CTZ9HNN75,C0CSVFKQ15F). 비어 있으면 아무 데도 안 올린다.

필요한 봇 스코프: chat:write 하나 (auth.test·chat.getPermalink는 스코프가 필요 없다).

중복 발송 방지
  idempotency_key별로 첫 결과를 서버 메모리에 24시간 기억해, 같은 키로 다시 부르면 보내지 않고 첫 결과를 돌려준다.
  보낸 뒤 응답을 못 받은 경우(연결 끊김)도 '불확실'로 기억해 같은 키로는 다시 보내지 않는다.
  한계: Render 무료 서버가 잠들거나 다시 배포되면 이 기억이 지워진다. 그래서 글마다 metadata에
  키를 같이 실어 두어, 나중에 채널 기록에서 어떤 키로 올라간 글인지 확인할 수 있게 한다.

실패하면 오류를 그대로 돌려준다. 다른 계정(사용자 계정)으로 대신 보내는 길은 없다.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time

import requests

API = "https://slack.com/api"
CHANNEL_RE = re.compile(r"^[CGD][A-Z0-9]{6,}$")
TS_RE = re.compile(r"^\d{9,11}\.\d{1,6}$")
KEY_RE = re.compile(r"^[\w.:\-]{1,128}$")
MAX_TEXT = 39_000            # Slack 상한 40,000자보다 조금 작게
IDEM_TTL = 24 * 3600
IDEM_MAX = 2000
EVENT_TYPE = "claude_bot_post"

AUTH_ERRORS = {"not_authed", "invalid_auth", "account_inactive", "token_revoked", "token_expired",
               "no_permission", "missing_scope", "not_allowed_token_type"}
HINTS = {
    "not_in_channel": "봇이 이 채널에 초대되지 않았어요 (채널 세부정보 → 에이전트 및 앱 → 추가)",
    "channel_not_found": "채널을 찾지 못했어요 (채널 id 확인, 비공개 채널이면 봇 초대 먼저)",
    "is_archived": "보관된 채널이에요",
    "thread_not_found": "thread_ts에 해당하는 스레드를 찾지 못했어요",
    "msg_too_long": "본문이 너무 길어요",
    "restricted_action": "워크스페이스 설정이 이 채널 게시를 막고 있어요",
}


class SlackError(Exception):
    pass


class SlackUncertain(SlackError):
    """보냈는지 알 수 없음 (요청은 나갔는데 응답을 못 받음)."""


def _token() -> str:
    tok = os.environ.get("CLAUDE_SLACK_BOT_TOKEN", "").strip()
    if not tok:
        raise SlackError("CLAUDE_SLACK_BOT_TOKEN이 비어 있어요 (Render 환경변수에 Bot User OAuth Token을 넣어 주세요)")
    if not tok.startswith("xoxb-"):
        raise SlackError("CLAUDE_SLACK_BOT_TOKEN은 봇 토큰(xoxb-로 시작)이어야 해요. 사용자 토큰(xoxp-)은 받지 않아요")
    return tok


def allowed_channels() -> list[str]:
    raw = os.environ.get("CLAUDE_SLACK_ALLOWED_CHANNELS", "")
    return [c.strip().upper() for c in raw.split(",") if c.strip()]


def _scrub(text: str, tok: str) -> str:
    text = text.replace(tok, "***") if tok else text
    return re.sub(r"xox[a-z]-[A-Za-z0-9\-]+", "***", text)


def _fingerprint(channel: str, text: str, thread_ts: str, broadcast: bool) -> str:
    h = hashlib.sha256()
    for part in (channel, thread_ts, "1" if broadcast else "0", text):
        h.update(part.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


class Bot:
    def __init__(self, session: requests.Session | None = None, sleep=time.sleep, clock=time.time):
        self.s = session or requests.Session()
        self.sleep = sleep
        self.clock = clock
        self.lock = threading.Lock()
        self.sent: dict[str, dict] = {}          # key → {"at", "fp", "result" | "uncertain" | "pending"}
        self.key_locks: dict[str, threading.Lock] = {}
        self.team_url: str | None = None

    # Web API 호출 하나. 토큰은 헤더로만, 예외 문구엔 남기지 않는다.
    def _call(self, method: str, payload: dict | None = None, *, http: str = "POST",
              uncertain_on_drop: bool = False) -> dict:
        tok = _token()
        headers = {"Authorization": f"Bearer {tok}"}
        kw: dict = {"headers": headers, "timeout": 20}
        if http == "GET":
            kw["params"] = payload or {}
        else:
            headers["Content-Type"] = "application/json; charset=utf-8"
            kw["json"] = payload or {}
        r = None
        for attempt in range(3):
            try:
                r = self.s.request(http, f"{API}/{method}", **kw)
            except requests.ConnectTimeout:
                raise SlackError("Slack에 연결하지 못했어요 (ConnectTimeout). 보내지 않았어요") from None
            except requests.ConnectionError as e:
                if uncertain_on_drop and not isinstance(e, requests.exceptions.SSLError):
                    raise SlackUncertain(f"Slack 응답을 받지 못해 발송 여부를 알 수 없어요 ({type(e).__name__})") from None
                raise SlackError(f"Slack에 연결하지 못했어요 ({type(e).__name__})") from None
            except requests.RequestException as e:
                if uncertain_on_drop:
                    raise SlackUncertain(f"Slack 응답을 받지 못해 발송 여부를 알 수 없어요 ({type(e).__name__})") from None
                raise SlackError(f"Slack 요청 실패 ({type(e).__name__})") from None
            if r.status_code == 429 and attempt < 2:      # 429는 처리 안 된 요청 → 다시 보내도 안전
                try:
                    wait = float(r.headers.get("Retry-After", "1"))
                except (TypeError, ValueError):
                    wait = 1.0
                self.sleep(min(max(wait, 0.5), 10))
                continue
            break
        if r.status_code == 429:
            raise SlackError("Slack이 요청 한도(rate limit)로 거절했어요. 잠시 뒤 같은 키로 다시")
        try:
            j = r.json()
        except ValueError:
            if uncertain_on_drop and r.status_code >= 500:
                raise SlackUncertain(f"Slack이 HTTP {r.status_code}로 답해 발송 여부를 알 수 없어요") from None
            raise SlackError(f"{method} 실패: HTTP {r.status_code}") from None
        if not j.get("ok"):
            err = _scrub(str(j.get("error", "unknown_error")), tok)[:80]
            if err in AUTH_ERRORS:
                extra = ""
                if err == "missing_scope":
                    extra = f" (필요: {str(j.get('needed', ''))[:60]})"
                raise SlackError(f"봇 토큰 인증·권한 문제: {err}{extra}. Render의 CLAUDE_SLACK_BOT_TOKEN과 앱 스코프를 확인해 주세요")
            hint = HINTS.get(err)
            raise SlackError(f"{method} 실패: {err}" + (f" — {hint}" if hint else ""))
        return j

    # ---------- 인증 확인 ----------
    def health(self) -> dict:
        j = self._call("auth.test")
        self.team_url = j.get("url") or self.team_url
        out = {"ok": True, "team": j.get("team"), "team_id": j.get("team_id"), "url": j.get("url"),
               "bot_id": j.get("bot_id"), "user_id": j.get("user_id"), "user": j.get("user"),
               "allowed_channels": allowed_channels()}
        if not j.get("bot_id"):
            out["warning"] = "토큰에 bot_id가 없어요. 봇 토큰(xoxb-)인지 확인해 주세요"
        if not out["allowed_channels"]:
            out["warning"] = "CLAUDE_SLACK_ALLOWED_CHANNELS가 비어 있어 어느 채널에도 올리지 않아요"
        return out

    # ---------- 링크 ----------
    def _link(self, channel: str, ts: str, thread_ts: str) -> str:
        try:
            p = self._call("chat.getPermalink", {"channel": channel, "message_ts": ts}, http="GET").get("permalink")
            if p:
                return p
        except SlackError:
            pass
        if self.team_url is None:
            try:
                self.team_url = self._call("auth.test").get("url") or ""
            except SlackError:
                self.team_url = ""
        if not self.team_url:
            return ""
        url = f"{self.team_url.rstrip('/')}/archives/{channel}/p{ts.replace('.', '')}"
        if thread_ts:
            url += f"?thread_ts={thread_ts}&cid={channel}"
        return url

    # ---------- 발송 ----------
    def _key_lock(self, key: str) -> threading.Lock:
        with self.lock:
            if len(self.sent) > IDEM_MAX:
                now = self.clock()
                for k in [k for k, v in self.sent.items() if now - v["at"] > IDEM_TTL]:
                    del self.sent[k]
                if len(self.sent) > IDEM_MAX:      # 그래도 많으면 오래된 것부터
                    for k in sorted(self.sent, key=lambda k: self.sent[k]["at"])[:len(self.sent) - IDEM_MAX // 2]:
                        del self.sent[k]
            if len(self.key_locks) > IDEM_MAX:     # 쓰는 중인 잠금은 남긴다
                for k in [k for k, lk in self.key_locks.items() if k not in self.sent and not lk.locked()]:
                    del self.key_locks[k]
            return self.key_locks.setdefault(key, threading.Lock())

    def post(self, channel_id: str, text: str, thread_ts: str = "", reply_broadcast: bool = False,
             idempotency_key: str = "") -> dict:
        channel = (channel_id or "").strip().upper()
        thread_ts = (thread_ts or "").strip()
        key = (idempotency_key or "").strip()
        text = (text or "").strip()
        if not CHANNEL_RE.match(channel):
            raise SlackError("channel_id는 Slack 채널 id여야 해요 (예: C0CTZ9HNN75)")
        allowed = allowed_channels()
        if channel not in allowed:
            if not allowed:
                raise SlackError("CLAUDE_SLACK_ALLOWED_CHANNELS가 비어 있어 어느 채널에도 올리지 않아요")
            raise SlackError(f"허용되지 않은 채널이에요 ({channel}). 허용 목록: {', '.join(allowed)}")
        if not text:
            raise SlackError("text가 비어 있어요")
        if len(text) > MAX_TEXT:
            raise SlackError(f"text가 너무 길어요 ({len(text):,}자, 최대 {MAX_TEXT:,}자)")
        if thread_ts and not TS_RE.match(thread_ts):
            raise SlackError("thread_ts 형식이 아니에요 (예: 1797727045.882209)")
        if reply_broadcast and not thread_ts:
            raise SlackError("reply_broadcast는 thread_ts와 함께만 써요")
        if not KEY_RE.match(key):
            raise SlackError("idempotency_key가 필요해요 (영문·숫자·_ . : - 로 1~128자, 글마다 새 값)")
        fp = _fingerprint(channel, text, thread_ts, bool(reply_broadcast))

        with self._key_lock(key):
            prev = self.sent.get(key)
            if prev and self.clock() - prev["at"] <= IDEM_TTL:
                if prev["fp"] != fp:
                    raise SlackError("같은 idempotency_key로 다른 내용을 보내려 했어요. 새 글이면 새 키를 써 주세요")
                if prev["state"] == "uncertain":
                    raise SlackError("이 키로 보낸 글은 발송 여부가 불확실해요. 스레드를 먼저 확인하고, "
                                     "안 올라갔으면 새 키로 다시 보내 주세요")
                return dict(prev["result"], duplicate=True)

            payload: dict = {"channel": channel, "text": text, "unfurl_links": False, "unfurl_media": False,
                             "metadata": {"event_type": EVENT_TYPE, "event_payload": {"idempotency_key": key}}}
            if thread_ts:
                payload["thread_ts"] = thread_ts
                payload["reply_broadcast"] = bool(reply_broadcast)
            try:
                j = self._call("chat.postMessage", payload, uncertain_on_drop=True)
            except SlackUncertain:
                self.sent[key] = {"at": self.clock(), "fp": fp, "state": "uncertain"}
                raise
            ts = str(j.get("ts") or (j.get("message") or {}).get("ts") or "")
            if not ts:
                self.sent[key] = {"at": self.clock(), "fp": fp, "state": "uncertain"}
                raise SlackError("Slack이 ok라고 했지만 메시지 ts가 없어요. 채널을 확인해 주세요")
            msg = j.get("message") or {}
            result = {"ok": True, "channel": j.get("channel") or channel, "ts": ts,
                      "thread_ts": thread_ts or None, "bot_id": msg.get("bot_id"),
                      "user_id": msg.get("user"), "idempotency_key": key, "duplicate": False}
            result["permalink"] = self._link(result["channel"], ts, thread_ts)
            self.sent[key] = {"at": self.clock(), "fp": fp, "state": "sent", "result": result}
            return result


bot = Bot()
