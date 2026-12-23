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
    daily_calls = 0

    def program_daily(self, code, day=None):
        raise server.KisError("program", 500, "X", "skip")

    def price(self, code):
        FakeClient.calls += 1
        return {"code": code, "price": 105.0, "market": "KOSDAQ"}

    def daily(self, code, count=300, period="D", adjusted=True):
        FakeClient.daily_calls += 1
        return frame().iloc[-count:]

    def index_daily(self, index, count=300, period="D"):
        return frame(2500, 0.0005).iloc[-count:]

    def investor(self, code):
        d = DAYS[-30:]
        return pd.DataFrame({"close": 100.0, "foreign_amt": 10.0, "inst_amt": -5.0, "retail_amt": -5.0}, index=d)


@pytest.fixture
def http(monkeypatch):
    monkeypatch.setenv("MCP_TOKEN", TOKEN)
    monkeypatch.setattr(server, "_client", lambda: FakeClient())
    monkeypatch.setattr(server, "_site_hist", lambda kind, key: None)   # 테스트는 사이트에 안 나감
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
    assert out["flows"]["sum"]["foreign"]["5d"] == 50.0
    assert out["flows"]["streak_days"]["foreign"] == 30 and out["flows"]["streak_days"]["inst"] == -30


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


def test_streak_counts_signed_run():
    from kis_mcp.analysis import streak
    assert streak(pd.Series([1, -2, 3, 4, 5])) == 3
    assert streak(pd.Series([5, -1, -1])) == -2
    assert streak(pd.Series([1, 0])) == 0


def test_screener_tools_read_scan_json(monkeypatch, http):
    from kis_mcp import screener as scr
    files = {
        "dates.json": ["2026-12-16", "2026-12-15"],
        "reports/2026-12-16.json": {"date": "2026-12-16", "regime": {}, "counts": {},
            "picks": [{"code": "111111", "name": "A", "score": {"total": 60, "grade": "C", "parts": {}},
                       "setups": [{"kind": "돌파"}], "risk": {"entry": 10, "stop": 9}, "evidence": {"summary": "s", "sections": []}}],
            "watch": [], "near": [{"code": "222222", "name": "B", "why": "오늘 셋업 없음"}],
            "diff": {"prev_date": "2026-12-15", "marks": {"111111": {"status": "신규"}},
                     "dropped": [{"code": "222222", "name": "B", "prev_rank": 1, "reason": "손절선 이탈"}]}},
        "reports/2026-12-15.json": {"date": "2026-12-15", "picks": [{"code": "222222"}], "watch": [], "near": []},
        "track.json": {"groups": {}, "records": [{"code": "222222", "status": "패"}]},
    }
    monkeypatch.setattr(scr, "fetch", lambda path, ttl=300: files[path] if path in files else (_ for _ in ()).throw(ValueError(path)))
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "screener_stock", "arguments": {"code": "222222"}})
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["tier"] == "near" and out["dropped_from_picks"]["reason"] == "손절선 이탈"
    assert out["history"] == [{"date": "2026-12-16", "tier": "near", "rank": 1}, {"date": "2026-12-15", "tier": "picks", "rank": 1}]
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "screener_today", "arguments": {}})
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["items"][0]["kinds"] == ["돌파"] and out["items"][0]["vs_prev"]["status"] == "신규"


SNAP = {"date": "2026-12-16", "lists": {
    "foreign_buy_KOSPI": [{"rank": 1, "code": "009150", "name": "삼성전기", "foreign_amt": 25758.0}],
    "foreign_buy_KOSDAQ": [{"rank": 1, "code": "042700", "name": "X", "foreign_amt": 30000.0}],
    "inst_buy_KOSDAQ": [{"rank": 1, "code": "281740", "name": "레이크머티리얼즈", "inst_amt": 5952.0}]}}


def _flow_files(monkeypatch, files):
    from kis_mcp import screener as scr
    monkeypatch.setattr(scr, "fetch", lambda path, ttl=300: files[path] if path in files else (_ for _ in ()).throw(ValueError(path)))


def test_flow_rank_falls_back_to_snapshot_when_live_empty(monkeypatch, http):
    FakeClient.foreign_inst_rank = lambda self, *a: []
    _flow_files(monkeypatch, {"flows/dates.json": ["2026-12-16"], "flows/2026-12-16.json": SNAP})
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_flow_rank", "arguments": {}})
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["source"].startswith("2026-12-16") and "비어 있음" in out["note"]
    assert [x["code"] for x in out["items"]] == ["042700", "009150"]  # ALL → 두 시장 금액순


def test_flow_rank_by_date_and_live(monkeypatch, http):
    _flow_files(monkeypatch, {"flows/dates.json": ["2026-12-16"], "flows/2026-12-16.json": SNAP})
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_flow_rank",
             "arguments": {"who": "inst", "market": "KOSDAQ", "date": "2026-12-16"}})
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["items"][0]["code"] == "281740" and "note" not in out
    FakeClient.foreign_inst_rank = lambda self, *a: [{"rank": 1, "code": "000001"}]
    server._cache.clear()
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_flow_rank", "arguments": {}})
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["source"].startswith("실시간") and out["items"][0]["code"] == "000001"


def test_flow_rank_empty_everywhere_explains(monkeypatch, http):
    FakeClient.foreign_inst_rank = lambda self, *a: []
    _flow_files(monkeypatch, {})
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_flow_rank", "arguments": {}})
    out = json.loads(r.json()["result"]["content"][0]["text"])
    assert out["items"] == [] and "장 시작 전" in out["note"]


def test_flowsnap_writes_only_on_scan_day(tmp_path, monkeypatch):
    from kis import flowsnap
    from screener.day import label
    today = label()   # 코드와 같은 장 날짜 (새벽엔 전날) — 달력 날짜로 쓰면 새벽에 깨짐
    (tmp_path / "dates.json").write_text(json.dumps(["2000-01-01"]))
    assert flowsnap.main(["--out", str(tmp_path)]) == 0 and not (tmp_path / "flows").exists()

    class C:
        def __init__(self):
            pass

        def foreign_inst_rank(self, m, w, s, b):
            return [{"rank": 1, "code": f"{m}{w}{s}"}]
    monkeypatch.setattr(flowsnap, "KisClient", C)
    (tmp_path / "dates.json").write_text(json.dumps([today]))
    flowsnap.main(["--out", str(tmp_path)])
    snap = json.loads((tmp_path / "flows" / f"{today}.json").read_text())
    assert len(snap["lists"]) == 8 and snap["lists"]["inst_sell_KOSDAQ"][0]["code"] == "100121"
    assert json.loads((tmp_path / "flows" / "dates.json").read_text()) == [today]


def test_label_estimate_scales_rates_by_ten():
    est = {"years": ["2023.12", "2024.12"], "consensus": "매수",
           "income": [[2589355.0, 3008709.0], [-143.0, 162.0]], "ratios": [[452335.0, 1.0], [21310.0, 49500.0]]}
    out = server.label_estimate(est)
    assert out["income"]["매출액 증가율(%)"] == {"2023.12": -14.3, "2024.12": 16.2}
    assert out["income"]["매출액(억원)"]["2023.12"] == 2589355.0
    assert out["ratios"]["EPS(원)"]["2024.12"] == 4950.0


def test_sector_filter_keeps_industries_only():
    from kis.sectorsnap import is_industry
    assert is_industry("0013", "전기·전자", "KOSPI") and is_industry("1028", "전기·전자", "KOSDAQ")
    for code, name, m in (("0002", "대형주", "KOSPI"), ("0163", "고배당50", "KOSPI"), ("2001", "KOSPI200", "KOSPI"),
                          ("1003", "코스닥 중형주", "KOSDAQ"), ("1042", "우량기업", "KOSDAQ"), ("3016", "KSQ150 정보기술", "KOSDAQ"),
                          ("0013", "전기·전자", "KOSDAQ")):
        assert not is_industry(code, name, m), (code, name, m)


def test_report_bundles_parts_and_survives_failures(http, monkeypatch):
    # 스캔 결과는 못 읽고(사이트 없음), 실적·뉴스는 가짜 클라이언트에 없음 → 그 부분만 error, 나머지는 정상
    from kis_mcp import screener as scr
    monkeypatch.setattr(scr, "fetch", lambda path, ttl=300: (_ for _ in ()).throw(ValueError(path)))
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_report", "arguments": {"code": "123456", "bars": 30}})
    res = r.json()["result"]
    assert not res.get("isError"), res
    out = json.loads(res["content"][0]["text"])
    assert out["analysis"]["technical"]["trend_template"]["passed"] >= 6
    assert out["flow"].get("sum", {}).get("foreign", {}).get("5d") == 50.0, out["flow"]
    assert "error" in out["screener"] and "error" in out["regime"] and "error" in out["fundamentals"]
    assert len(out["daily"].strip().splitlines()) == 31          # 헤더 + 30줄


def test_daily_reuses_analyze_history(http):
    FakeClient.calls = FakeClient.daily_calls = 0
    rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_analyze", "arguments": {"code": "005930"}})
    n = FakeClient.calls
    assert FakeClient.daily_calls == 1
    r = rpc(http, f"/mcp/{TOKEN}", "tools/call", {"name": "kis_daily", "arguments": {"code": "005930", "count": 300}})
    assert not r.json()["result"].get("isError")
    assert FakeClient.calls == n and FakeClient.daily_calls == 1  # 일봉·현재가 다시 안 받음
