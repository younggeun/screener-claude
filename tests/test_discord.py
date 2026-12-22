"""디스코드 포럼 게시: 가짜 디스코드 API로 글 세우기·이어 달기·목록 저장·업로드 칸 확인 (네트워크 없음)."""
from __future__ import annotations

import itertools
import json
import re

import pytest
from starlette.testclient import TestClient

from kis_mcp import discord as dc
from kis_mcp import server

HOOK = "https://discord.com/api/webhooks/111/SECRET-token_abc"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


class Resp:
    def __init__(self, status, body=None, raw=None):
        self.status_code = status
        self._body = body
        self.content = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")

    def json(self):
        if self._body is None:
            return json.loads(self.content)
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise dc.requests.HTTPError(str(self.status_code))


class FakeDiscord:
    """웹훅이 할 수 있는 만큼만 흉내: 포럼 글 만들기, 글에 달기, 자기 메시지 읽기·고치기, 첨부 받기."""

    def __init__(self):
        self.ids = itertools.count(1000)
        self.threads: dict[str, list[str]] = {}       # thread → 메시지 id (순서)
        self.msgs: dict[str, dict] = {}
        self.cdn: dict[str, bytes] = {}
        self.log: list[tuple] = []
        self.rate_limit_once = False
        self.archived: set[str] = set()

    def _payload(self, json_=None, data=None, files=None):
        p = json.loads(data["payload_json"]) if data else (json_ or {})
        atts = []
        for k, (fname, blob, mime) in (files or {}).items():
            url = f"https://cdn.example/{next(self.ids)}/{fname}"
            self.cdn[url] = blob
            atts.append({"filename": fname, "url": url, "content_type": mime, "size": len(blob)})
        return p, atts

    def request(self, method, url, params=None, timeout=None, json=None, data=None, files=None):
        m = re.match(r"https://discord.com/api/v10/webhooks/(\d+)/([^/]+)(.*)$", url)
        assert m and m.group(2) == "SECRET-token_abc"
        path, params = m.group(3), params or {}
        self.log.append((method, path, dict(params)))
        if self.rate_limit_once:
            self.rate_limit_once = False
            return Resp(429, {"retry_after": 0.01})
        if method == "GET" and path == "":
            return Resp(200, {"id": "111", "guild_id": "999", "channel_id": "555"})
        if method == "POST" and path == "":
            p, atts = self._payload(json, data, files)
            assert p["allowed_mentions"] == {"parse": []}
            assert len(p.get("content", "")) <= 2000
            tid = params.get("thread_id")
            if tid:
                if tid not in self.threads:
                    return Resp(404, {"code": 10003, "message": "Unknown Channel"})
                if tid in self.archived:
                    return Resp(400, {"code": 50083, "message": "Thread is archived"})
            elif p.get("thread_name"):
                tid = str(next(self.ids))
                self.threads[tid] = []
            else:
                return Resp(400, {"code": 220001, "message": "Webhooks posted to forum channels must have a thread_name"})
            mid = tid if not self.threads[tid] else str(next(self.ids))   # 포럼 글 첫 메시지 id = 글 id
            self.threads[tid].append(mid)
            self.msgs[mid] = {"id": mid, "channel_id": tid, "content": p.get("content", ""), "attachments": atts,
                              "username": p.get("username"), "thread_name": p.get("thread_name")}
            return Resp(200, self.msgs[mid])
        mm = re.match(r"/messages/(\d+)$", path)
        if mm:
            mid = mm.group(1)
            if mid not in self.msgs or self.msgs[mid]["channel_id"] != params.get("thread_id"):
                return Resp(404, {"code": 10008, "message": "Unknown Message"})
            if method == "GET":
                return Resp(200, self.msgs[mid])
            if method == "PATCH":
                p, atts = self._payload(json, data, files)
                self.msgs[mid].update(content=p["content"], attachments=atts)
                return Resp(200, self.msgs[mid])
        raise AssertionError((method, path))

    def get(self, url, timeout=None):
        return Resp(200, raw=self.cdn[url])

    def thread_titles(self):
        return {t: self.msgs[t]["thread_name"] for t in self.threads}


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", HOOK)
    monkeypatch.delenv("DISCORD_INDEX_THREAD", raising=False)
    return FakeDiscord()


def poster(fake):
    return dc.Poster(session=fake, sleep=lambda s: None)


def test_first_post_creates_stock_and_index_then_appends(fake):
    p = poster(fake)
    a = p.post("005930", "삼성전자", "첫 분석", image=PNG)
    assert a["action"] == "created" and a["title"] == "삼성전자 (005930)" and a["image"]
    assert a["url"] == f"https://discord.com/channels/999/{a['thread_id']}"
    assert any("DISCORD_INDEX_THREAD" in n for n in a["notes"])
    titles = fake.thread_titles()
    assert sorted(titles.values()) == sorted([dc.INDEX_TITLE, "삼성전자 (005930)"])
    first = fake.msgs[a["thread_id"]]
    assert first["attachments"][0]["filename"] == "005930.png" and first["username"] == "Claude"

    b = p.post("005930", "삼성전자", "두 번째 분석")
    assert b["action"] == "appended" and b["thread_id"] == a["thread_id"] and "notes" not in b
    assert len(fake.threads[a["thread_id"]]) == 2
    assert len(fake.threads) == 2          # 목록 글 + 종목 글 하나


def test_index_survives_restart(fake, monkeypatch):
    a = poster(fake).post("123456", "가나다", "x")
    index_thread = p_index = next(t for t, n in fake.thread_titles().items() if n == dc.INDEX_TITLE)
    idx = json.loads(fake.cdn[fake.msgs[p_index]["attachments"][0]["url"]])
    assert idx["stocks"]["123456"] == {"thread": a["thread_id"], "name": "가나다"}
    assert f"가나다 (123456) <#{a['thread_id']}>" in fake.msgs[index_thread]["content"]

    monkeypatch.setenv("DISCORD_INDEX_THREAD", index_thread)   # 서버가 잠들었다 깸 = 새 Poster
    b = poster(fake).post("123456", "가나다", "y")
    assert b["action"] == "appended" and b["thread_id"] == a["thread_id"]
    c = poster(fake).post("654321", "라마바", "z")
    assert c["action"] == "created" and "notes" not in c   # 목록 글은 새로 안 만들고 고침
    assert sum(1 for n in fake.thread_titles().values() if n == dc.INDEX_TITLE) == 1
    idx = json.loads(fake.cdn[fake.msgs[index_thread]["attachments"][0]["url"]])
    assert set(idx["stocks"]) == {"123456", "654321"}


def test_deleted_or_archived_post_gets_new_one(fake):
    p = poster(fake)
    a = p.post("005930", "삼성전자", "x")
    del fake.threads[a["thread_id"]]
    b = p.post("005930", "삼성전자", "y")
    assert b["action"] == "created" and b["thread_id"] != a["thread_id"]
    assert any("새 글" in n for n in b["notes"])
    fake.archived.add(b["thread_id"])
    c = p.post("005930", "삼성전자", "z")
    assert c["action"] == "created" and c["thread_id"] != b["thread_id"]


def test_new_post_flag_and_us_ticker(fake):
    p = poster(fake)
    a = p.post("NVDA", "엔비디아", "x")
    b = p.post("NVDA", "엔비디아", "y", new_post=True)
    assert b["action"] == "created" and b["thread_id"] != a["thread_id"]
    assert p.post("NVDA", "엔비디아", "z")["thread_id"] == b["thread_id"]


def test_long_content_split_and_image_on_first(fake):
    p = poster(fake)
    text = "\n".join(f"{i:04d} " + "가" * 90 for i in range(60))   # 약 5,800자
    a = p.post("005930", "삼성전자", text, image=PNG)
    msgs = [fake.msgs[m] for m in fake.threads[a["thread_id"]]]
    assert a["messages"] == len(msgs) >= 3
    assert all(len(m["content"]) <= 2000 for m in msgs)
    assert "\n".join(m["content"] for m in msgs) == text
    assert msgs[0]["attachments"] and not any(m["attachments"] for m in msgs[1:])


def test_split_hard_cuts_long_line():
    parts = dc.split_content("a" * 4500)
    assert [len(x) for x in parts] == [2000, 2000, 500]


def test_rate_limit_retried(fake):
    fake.rate_limit_once = True
    assert poster(fake).post("005930", "삼성전자", "x")["action"] == "created"


def test_missing_or_bad_webhook_never_leaks(monkeypatch, fake):
    monkeypatch.delenv("DISCORD_WEBHOOK_URL")
    with pytest.raises(dc.DiscordError, match="DISCORD_WEBHOOK_URL"):
        poster(fake).post("005930", "삼성전자", "x")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://evil.example/api/webhooks/1/SECRET")
    with pytest.raises(dc.DiscordError) as e:
        poster(fake).post("005930", "삼성전자", "x")
    assert "SECRET" not in str(e.value)


def test_connection_error_message_has_no_url(fake):
    class Boom(FakeDiscord):
        def request(self, *a, **k):
            raise dc.requests.ConnectionError(f"failed {HOOK}")
    with pytest.raises(dc.DiscordError) as e:
        poster(Boom()).post("005930", "삼성전자", "x")
    assert "SECRET" not in str(e.value) and "webhooks" not in str(e.value)


def test_slots():
    sid = dc.new_slot()
    assert dc.fill_slot(sid, b"<html>") == "type"
    with pytest.raises(dc.DiscordError, match="아직"):
        dc.take_slot(sid)
    sid = dc.new_slot()
    assert dc.fill_slot(sid, PNG) == "ok"
    assert dc.take_slot(sid) == PNG
    with pytest.raises(dc.DiscordError):
        dc.take_slot(sid)                         # 한 번만
    assert dc.fill_slot("nope", PNG) == "unknown"


def test_render_svg_korean_and_no_external_fetch():
    pytest.importorskip("cairosvg")
    png = dc.render_svg('<svg xmlns="http://www.w3.org/2000/svg" width="120" height="40">'
                        '<text x="4" y="24">삼성전자 72,000</text></svg>')
    assert png.startswith(b"\x89PNG")
    evil = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="10" height="10">'
            '<image xlink:href="http://169.254.169.254/latest" width="10" height="10"/></svg>')
    assert dc.render_svg(evil).startswith(b"\x89PNG")   # 외부 주소는 안 읽고 그냥 빈칸
    with pytest.raises(dc.DiscordError):
        dc.render_svg("not svg")


# ---------- MCP 서버에 붙은 모습 ----------
TOKEN = "t" * 40
H = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


@pytest.fixture
def http(monkeypatch, fake):
    monkeypatch.setenv("MCP_TOKEN", TOKEN)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://kis.example")
    monkeypatch.setattr(dc, "poster", poster(fake))
    server.mcp._session_manager = None
    with TestClient(server.build_app()) as c:
        yield c


def call(http, name, args):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
    res = http.post(f"/mcp/{TOKEN}", headers=H, content=json.dumps(body)).json()["result"]
    return res, (json.loads(res["content"][0]["text"]) if not res.get("isError") else res["content"][0]["text"])


def test_tool_upload_slot_then_post(http, fake):
    _, slot = call(http, "discord_image_slot", {})
    assert slot["upload_url"].startswith("https://kis.example/discord/upload/")
    path = slot["upload_url"].removeprefix("https://kis.example")
    assert http.get(path).status_code == 405
    assert http.post(path, content=b"text").status_code == 415
    assert http.post(path, content=PNG).status_code == 200
    res, out = call(http, "discord_post", {"code": "005930", "name": "삼성전자", "content": "본문",
                                           "image_id": slot["image_id"], "author": "Claude 분석"})
    assert not res.get("isError"), out
    assert out["action"] == "created" and out["image"]
    assert fake.msgs[out["thread_id"]]["username"] == "Claude 분석"
    assert http.post("/discord/upload/unknown", content=PNG).status_code == 404


def test_tool_svg_and_bad_args(http, fake, monkeypatch):
    monkeypatch.setattr(dc, "render_svg", lambda s: PNG)
    _, out = call(http, "discord_post", {"code": "005930", "name": "삼성전자", "content": "x", "svg": "<svg/>"})
    assert out["image"]
    for args in ({"code": "삼성", "name": "a", "content": "x"},
                 {"code": "005930", "name": "", "content": "x"},
                 {"code": "005930", "name": "a", "content": "x", "svg": "<svg/>", "image_id": "abc"}):
        res, _ = call(http, "discord_post", args)
        assert res["isError"], args


def test_tool_error_hides_webhook(http, monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "nope")
    res, text = call(http, "discord_post", {"code": "005930", "name": "삼성전자", "content": "x"})
    assert res["isError"] and "DISCORD_WEBHOOK_URL" in text


def test_korean_font_fallback_config():
    """SVG 글꼴 이름이 서버에 없어도 한글 글꼴(Noto CJK KR)을 고르도록 fontconfig 설정이 이미지에 들어간다."""
    import pathlib
    import xml.etree.ElementTree as ET

    root = pathlib.Path(__file__).resolve().parents[1]
    conf = root / "kis_mcp" / "fonts" / "99-korean-fallback.conf"
    tree = ET.parse(conf)          # 깨진 XML이면 fontconfig가 조용히 무시하므로 여기서 잡는다
    rules = {}
    for m in tree.getroot().iter("match"):
        generic = m.find("test/string").text
        edit = m.find("edit")
        assert edit.get("mode") == "prepend_first"
        rules[generic] = [s.text for s in edit.findall("string")]
    assert rules["sans-serif"][0] == "Noto Sans CJK KR"
    assert "Noto Sans CJK KR" in rules["serif"] and "Noto Sans CJK KR" in rules["monospace"]

    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")
    assert "fonts-noto-cjk" in dockerfile
    assert "COPY kis_mcp/fonts/99-korean-fallback.conf /etc/fonts/conf.d/" in dockerfile
