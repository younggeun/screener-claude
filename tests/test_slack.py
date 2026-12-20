"""Claude 전용 Slack 봇: 가짜 Slack API로 인증 확인·허용 채널·중복 키·토큰 숨김 확인 (네트워크 없음)."""
from __future__ import annotations

import itertools
import json

import pytest
from starlette.testclient import TestClient

from kis_mcp import slack as sb

TOKEN_SLACK = "xoxb-1111-2222-SECRETsecret"
ALLOWED = "C0CTZ9HNN75, C0CSVFKQ15F"


class Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code = status
        self._body = body
        self.headers = headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeSlack:
    def __init__(self):
        self.ts = itertools.count(1)
        self.posts: list[dict] = []
        self.log: list[str] = []
        self.rate_limit_once = False
        self.drop_next = False
        self.fail_permalink = False
        self.error: str | None = None

    def request(self, method, url, headers=None, timeout=None, json=None, params=None):
        assert headers["Authorization"] == f"Bearer {TOKEN_SLACK}"
        api = url.rsplit("/", 1)[1]
        self.log.append(api)
        if self.rate_limit_once:
            self.rate_limit_once = False
            return Resp(429, {"ok": False, "error": "ratelimited"}, {"Retry-After": "1"})
        if api == "auth.test":
            return Resp(200, {"ok": True, "url": "https://young.slack.com/", "team": "young", "team_id": "T1",
                              "user": "claude", "user_id": "U0BOT", "bot_id": "B0BOT"})
        if api == "chat.postMessage":
            if self.drop_next:
                self.drop_next = False
                self.posts.append(json)
                raise sb.requests.ReadTimeout("read timed out")
            if self.error:
                return Resp(200, {"ok": False, "error": self.error})
            self.posts.append(json)
            ts = f"1797800000.{next(self.ts):06d}"
            return Resp(200, {"ok": True, "channel": json["channel"], "ts": ts,
                              "message": {"ts": ts, "bot_id": "B0BOT", "user": "U0BOT", "text": json["text"]}})
        if api == "chat.getPermalink":
            if self.fail_permalink:
                return Resp(200, {"ok": False, "error": "message_not_found"})
            return Resp(200, {"ok": True, "permalink": f"https://young.slack.com/archives/{params['channel']}/p"
                                                       + params["message_ts"].replace(".", "")})
        raise AssertionError(api)


@pytest.fixture
def fake():
    return FakeSlack()


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("CLAUDE_SLACK_BOT_TOKEN", TOKEN_SLACK)
    monkeypatch.setenv("CLAUDE_SLACK_ALLOWED_CHANNELS", ALLOWED)


def bot(fake):
    return sb.Bot(session=fake, sleep=lambda s: None)


def test_health(env, fake):
    out = bot(fake).health()
    assert out["ok"] and out["bot_id"] == "B0BOT" and out["user_id"] == "U0BOT" and out["team_id"] == "T1"
    assert out["allowed_channels"] == ["C0CTZ9HNN75", "C0CSVFKQ15F"]
    assert TOKEN_SLACK not in json.dumps(out)


def test_no_token_or_user_token(monkeypatch, fake):
    monkeypatch.delenv("CLAUDE_SLACK_BOT_TOKEN", raising=False)
    monkeypatch.setenv("CLAUDE_SLACK_ALLOWED_CHANNELS", ALLOWED)
    with pytest.raises(sb.SlackError, match="비어"):
        bot(fake).post("C0CTZ9HNN75", "hi", idempotency_key="k1")
    monkeypatch.setenv("CLAUDE_SLACK_BOT_TOKEN", "xoxp-user-token")
    with pytest.raises(sb.SlackError, match="xoxb") as e:
        bot(fake).health()
    assert "xoxp-user-token" not in str(e.value)
    assert fake.log == []


def test_reply_in_thread(env, fake):
    out = bot(fake).post("C0CTZ9HNN75", "[CLAUDE BOT TEST] hi", thread_ts="1797727045.882209", idempotency_key="t-1")
    p = fake.posts[0]
    assert p["thread_ts"] == "1797727045.882209" and p["reply_broadcast"] is False
    assert p["metadata"]["event_payload"]["idempotency_key"] == "t-1"
    assert out["bot_id"] == "B0BOT" and out["duplicate"] is False
    assert out["permalink"].startswith("https://young.slack.com/archives/C0CTZ9HNN75/p1797800000")


def test_not_allowed_channel(env, fake, monkeypatch):
    with pytest.raises(sb.SlackError, match="허용되지 않은"):
        bot(fake).post("C0OTHER0001", "hi", idempotency_key="k")
    monkeypatch.setenv("CLAUDE_SLACK_ALLOWED_CHANNELS", "")
    with pytest.raises(sb.SlackError, match="비어"):
        bot(fake).post("C0CTZ9HNN75", "hi", idempotency_key="k")
    assert fake.posts == []


def test_bad_args(env, fake):
    b = bot(fake)
    for kw in ({"channel_id": "general", "text": "x", "idempotency_key": "k"},
               {"channel_id": "C0CTZ9HNN75", "text": " ", "idempotency_key": "k"},
               {"channel_id": "C0CTZ9HNN75", "text": "x", "idempotency_key": ""},
               {"channel_id": "C0CTZ9HNN75", "text": "x", "idempotency_key": "k", "thread_ts": "abc"},
               {"channel_id": "C0CTZ9HNN75", "text": "x", "idempotency_key": "k", "reply_broadcast": True}):
        with pytest.raises(sb.SlackError):
            b.post(**kw)
    assert fake.posts == []


def test_duplicate_key_sends_once(env, fake):
    b = bot(fake)
    first = b.post("C0CTZ9HNN75", "hello", idempotency_key="same")
    again = b.post("C0CTZ9HNN75", "hello", idempotency_key="same")
    assert len(fake.posts) == 1
    assert again["duplicate"] is True and again["ts"] == first["ts"]
    with pytest.raises(sb.SlackError, match="다른 내용"):
        b.post("C0CTZ9HNN75", "different", idempotency_key="same")
    assert len(fake.posts) == 1


def test_dropped_response_is_not_resent(env, fake):
    b = bot(fake)
    fake.drop_next = True
    with pytest.raises(sb.SlackUncertain):
        b.post("C0CTZ9HNN75", "hello", idempotency_key="drop")
    with pytest.raises(sb.SlackError, match="불확실"):
        b.post("C0CTZ9HNN75", "hello", idempotency_key="drop")
    assert len(fake.posts) == 1


def test_rate_limit_retry_and_errors(env, fake):
    b = bot(fake)
    fake.rate_limit_once = True
    assert b.post("C0CTZ9HNN75", "x", idempotency_key="r1")["ok"]
    fake.error = "not_in_channel"
    with pytest.raises(sb.SlackError, match="초대"):
        b.post("C0CSVFKQ15F", "x", idempotency_key="r2")
    fake.error = "invalid_auth"
    with pytest.raises(sb.SlackError, match="인증") as e:
        b.post("C0CSVFKQ15F", "x", idempotency_key="r3")
    assert TOKEN_SLACK not in str(e.value)
    fake.error = None   # 실패한 키는 기억하지 않으니 같은 키로 다시 보낼 수 있다
    assert b.post("C0CSVFKQ15F", "x", idempotency_key="r3")["ok"]


def test_permalink_fallback(env, fake):
    fake.fail_permalink = True
    out = bot(fake).post("C0CTZ9HNN75", "x", thread_ts="1797727045.882209", idempotency_key="pl")
    assert out["permalink"] == (f"https://young.slack.com/archives/C0CTZ9HNN75/p{out['ts'].replace('.', '')}"
                                "?thread_ts=1797727045.882209&cid=C0CTZ9HNN75")


def test_connection_error_hides_token(env):
    class Boom(FakeSlack):
        def request(self, *a, **k):
            raise sb.requests.ConnectionError(f"failed with {TOKEN_SLACK}")
    with pytest.raises(sb.SlackError) as e:
        bot(Boom()).health()
    assert "SECRET" not in str(e.value)


# ---------- MCP 서버에 붙은 모습 ----------
TOKEN = "t" * 40
H = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


@pytest.fixture
def http(monkeypatch, env, fake):
    server = pytest.importorskip("kis_mcp.server")
    monkeypatch.setenv("MCP_TOKEN", TOKEN)
    monkeypatch.setattr(sb, "bot", bot(fake))
    server.mcp._session_manager = None
    with TestClient(server.build_app()) as c:
        yield c


def call(http, name, args):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    res = http.post(f"/mcp/{TOKEN}", headers=H, content=json.dumps(body)).json()["result"]
    return res, (json.loads(res["content"][0]["text"]) if not res.get("isError") else res["content"][0]["text"])


def test_tools(http, fake):
    _, h = call(http, "slack_bot_health", {})
    assert h["bot_id"] == "B0BOT"
    res, out = call(http, "slack_bot_post", {"channel_id": "C0CTZ9HNN75", "text": "hi",
                                             "thread_ts": "1797727045.882209", "idempotency_key": "tool-1"})
    assert not res.get("isError"), out
    assert out["permalink"] and out["thread_ts"] == "1797727045.882209"
    res, text = call(http, "slack_bot_post", {"channel_id": "C0NOPE00001", "text": "hi", "idempotency_key": "tool-2"})
    assert res["isError"] and "허용" in text and TOKEN_SLACK not in text
    assert len(fake.posts) == 1
