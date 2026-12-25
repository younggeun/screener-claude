"""MCP 스크리너 읽기 함수 (mcp 패키지 없이): 주수 계산·조건 요약·돌파 확인."""
from __future__ import annotations

from kis_mcp import screener as scr


def test_shares_from_loss_budget():
    # 진입 98,400 · 손절 90,528 · 왕복 0.20% → 주당 손실 7,872 + 196.8 = 8,068.8원
    s = scr.shares({"entry": 98400, "stop": 90528}, 500_000)
    assert s["shares"] == 61 and s["per_share_loss"] == 8068.8 and s["max_loss"] == 492197 and s["amount"] == 6002400
    assert scr.shares({"entry": 98400, "stop": 90528}, 0) is None          # 한도 없으면 계산 안 함
    assert scr.shares({"entry": 98400, "stop": 90528}, 5000)["shares"] == 0
    assert scr.shares({"entry": 100, "stop": 90}, 1000, cost_pct=0)["shares"] == 100


def test_today_rows_carry_checks_breakout_and_sizing(monkeypatch):
    ck = {"counts": {"pass": 2, "fail": 1, "unknown": 1}, "groups": [{"title": "g", "items": [
        {"label": "a", "value": "1", "status": "pass"}, {"label": "b", "value": "2", "status": "pass"},
        {"label": "RS선", "value": "아니요", "status": "fail"}, {"label": "기관", "value": "미확인", "status": "unknown"}]}]}
    rep = {"date": "2026-12-17", "regime": {}, "counts": {},
           "picks": [{"code": "448900", "name": "한국피아이엠", "score": {"total": 70, "grade": "B"}, "setups": [{"kind": "돌파"}],
                      "risk": {"entry": 98400, "stop": 90528}, "checklist": ck,
                      "breakout": {"level": 92000, "setup": "55일 신고가 돌파", "method": "터틀"}}],
           "watch": [{"code": "1", "name": "w", "kinds": ["눌림"], "risk": {"entry": 10, "stop": 9},
                      "check_counts": {"pass": 3, "fail": 0, "unknown": 2}}],
           "breakout_check": {"from_date": "2026-12-16", "items": [{"code": "448900", "status": "실패", "level": 92000, "next_close": 91600}]}}
    files = {"dates.json": ["2026-12-17"], "reports/2026-12-17.json": rep}
    monkeypatch.setattr(scr, "fetch", lambda path, ttl=300: files[path])
    out = scr.today(loss_budget=500_000)
    it = out["items"][0]
    assert it["checks"] == {"pass": 2, "fail": 1, "unknown": 1, "failed": ["RS선 (아니요)"], "unknown": ["기관"]}
    assert it["breakout"]["level"] == 92000 and it["breakout_followup"]["status"] == "실패"
    assert it["sizing"]["shares"] == 61 and "500,000원" in out["sizing_rule"]
    assert scr.today()["items"][0]["sizing"] is None and "비어 있음" in scr.today()["sizing_rule"]
    assert scr.today(tier="watch")["items"][0]["checks"] == {"pass": 3, "fail": 0, "unknown": 2}
    assert scr.pending_breakouts(rep) == [{"code": "448900", "name": "한국피아이엠", "tier": "픽", "rank": 1,
                                           "level": 92000, "setup": "55일 신고가 돌파", "method": "터틀"}]
    st = scr.stock("448900")
    assert st["breakout_followup"]["status"] == "실패" and st["detail"]["checklist"] == ck


def test_breakout_from_setups_for_older_reports():
    old = {"code": "448900", "name": "한국피아이엠", "setups": [
        {"kind": "돌파", "setup": "EP 당일", "method": "쿨라메기", "pivot": 98400.0},
        {"kind": "돌파", "setup": "55일 신고가 돌파", "method": "터틀", "pivot": 92000.0}]}
    assert scr._breakout(old) == {"level": 92000, "setup": "55일 신고가 돌파", "method": "터틀"}
    assert scr.pending_breakouts({"picks": [old]})[0]["level"] == 92000
    assert scr._breakout({"setups": [{"kind": "눌림", "setup": "10일선 눌림", "pivot": 1}]}) is None
