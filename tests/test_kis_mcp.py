"""원격 MCP 서버: 가짜 한투 클라이언트로 접속 비밀값·도구 호출 확인 (네트워크 없음)."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest
from starlette.testclient import TestClient

from kis_mcp import server

TOKEN = "t" * 40
DAYS = pd.bdate_range("2025-09-01", periods=300)


def frame(start=100.0, drift=0.002):
    c = start * np.exp(np.cumsum(np.full(len(DAYS), drift)))
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c,
                         "volume": np.full(len(DAYS), 1e6), "value": 1.0}, index=DAYS)


class FakeClient:
    calls = 0

    def price(self, code):
        FakeClient.calls += 1
        return {"code": code, "price": 105.0, "market": "KOSDAQ"}

    def daily(self, code, count=300, period="D", adjusted=True):
        return frame().iloc[-count:]

    def index_daily(self, index, count=300, period="D"):
        return frame(2500, 0.0005).iloc[-count:]

    def investor(self, code):
        d = DAYS[-30:]
        return pd.DataFrame({"foreign_amt": 10.0, "inst_amt": -5.0, "retail_amt": -5.0}, index=d)


@pytest.fixture
def http(monkeypatch):
    monkeypatch.setenv("MCP_TOKEN", TOKEN)
    monkeypatch.setattr(server, "_client", lambda: FakeClient())
    server._cache.clear()
    server.mcp._session_manager = None  # 테스트마다 새 세션 매니저
    with TestClient(server.build_app()) as c:
        yield c


H = {"accept": "application/json, text/event-stream", "content-type": "application/json"}


def rpc(http, url, method, params=None, headers=None):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return http.post(url, headers={**H, **(headers or {})}, content=json.dumps(body))


def test_rejects_without_token(http):
    assert rpc(http, "/mcp", "tools/list").status_code == 404
    assert rpc(http, "/mcp/" + "x" * 40, "tools/list").status_code == 404
    assert http.get("/healthz").text == "ok"


def test_lists_tools_with_path_token(http):
    init = rpc(http, f"/mcp/{TOKEN}", "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                       "clientInfo": {"name": "t", "version": "1"}})
    assert init.status_code == 200
    r = rpc(http, f"/mcp/{TOKEN}", "tools/list")
    names = {t["name"] for t in r.json()["result"]["tools"]}
    assert {"kis_price", "kis_daily", "kis_analyze", "kis_us_daily", "kis_investor"} <= names


def test_analyze_with_bearer(http):
    r = rpc(http, "/mcp", "tools/call", {"name": "kis_analyze", "arguments": {"code": "123456"}},
            {"authorization": f"Bearer {TOKEN}"})
    res = r.json()["result"]
    assert not res.get("isError"), res
    out = json.loads(res["content"][0]["text"])
    assert out["technical"]["trend_template"]["passed"] >= 6
    assert out["technical"]["vs_index"]["index"] == "KOSDAQ"
    assert out["flows_amt_million_krw"]["foreign_5d"] == 50.0


def test_bad_code_is_tool_error(http):
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_daily", "arguments": {"code": "삼성"}})
    assert r.json()["result"]["isError"]


def test_price_cached(http):
    FakeClient.calls = 0
    for _ in range(3):
        rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_price", "arguments": {"code": "005930"}})
    assert FakeClient.calls == 1


def test_base64_token_accepted_raw_and_urlsafe(monkeypatch):
    tok = "Ab+cd/EF" * 5 + "xyz="
    monkeypatch.setenv("MCP_TOKEN", tok)
    monkeypatch.setattr(server, "_client", lambda: FakeClient())
    server.mcp._session_manager = None
    with TestClient(server.build_app()) as c:
        safe = tok.replace("+", "-").replace("/", "_").rstrip("=")
        for url in (f"/mcp/{tok}", f"/mcp/{safe}"):
            assert rpc(c, url, "tools/list").status_code == 200, url
        assert rpc(c, "/mcp/" + safe[:-1], "tools/list").status_code == 404
