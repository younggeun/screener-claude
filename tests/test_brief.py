import json

import pandas as pd

from kis import brief, flowsnap


def _rep():
    pk = lambda code, kind, sec=None: {"code": code, "name": "N" + code, "market": "KOSDAQ", "close": 1000,  # noqa: E731
                                       "main_setup": "VCP", "setups": [{"kind": kind}],
                                       "score": {"total": 88.5, "grade": "A"}, "sector": sec,
                                       "risk": {"entry": 1010, "stop": 950, "stop_pct": 5.9, "target_2r": 1130}}
    return {"date": "2026-12-17", "regime": {"KOSPI": {"state": "주의", "size": 0.5, "reasons": []}},
            "picks": [pk("000001", "돌파", {"name": "기계·장비", "tier": "주도"}), pk("000002", "눌림")],
            "watch": [{"code": "000003", "name": "W", "market": "KOSPI", "main_setup": "컵", "kinds": ["돌파", "대기"],
                       "score": 70, "grade": "B", "risk": {"entry": 1, "stop": 1, "stop_pct": 3}}]}


def _sec():
    rows = [{"name": f"S{i}", "rank": i, "of": 9, "tier": "주도" if i <= 3 else "약세" if i > 6 else "중립",
             "rank_prev": i + (5 if i == 2 else 0)} for i in range(1, 10)]
    return {"markets": {"KOSPI": {"sectors": rows}}}


def test_breakouts_from_picks_and_watch():
    bo = brief.breakouts(_rep())
    assert [(b["code"], b["tier"]) for b in bo] == [("000001", "픽"), ("000003", "관심")]


def test_sectors_leaders_laggards_rising():
    s = brief.sectors(_sec())["KOSPI"]
    assert [r["name"] for r in s["leaders"]] == ["S1", "S2", "S3"]
    assert s["laggards"][0]["name"] == "S9"
    assert [r["name"] for r in s["rising"]] == ["S2"]


def test_telegram_text_has_three_parts():
    t = brief.telegram_text(_rep(), _sec(), "https://x")
    assert t.startswith("🤖 Claude 스크리너\n")
    assert "오늘 돌파 2종목" in t and "주도 업종" in t and "오늘 픽 2" in t
    assert "S2↑5" in t and "기계·장비 주도" in t and t.endswith("https://x")
    assert len(brief.telegram_text(_rep(), None)) < 4000


def test_flow_candidates_and_cumulative(tmp_path):
    d = tmp_path / "flows"
    d.mkdir()
    (d / "dates.json").write_text(json.dumps(["2026-12-16"]))
    (d / "2026-12-16.json").write_text(json.dumps({"lists": {"foreign_buy_KOSPI": [{"code": "A", "name": "a"}]}}))
    today = {"inst_buy_KOSPI": [{"code": "A", "name": "a"}, {"code": "B", "name": "b"}]}
    cand = flowsnap.candidates(tmp_path, "2026-12-17", today)
    assert cand["KOSPI"] == {"A": ("a", 2), "B": ("b", 1)} and cand["KOSDAQ"] == {}

    class C:
        def investor(self, code):
            idx = pd.date_range("2026-12-10", periods=7)
            v = 10.0 if code == "A" else -1.0
            return pd.DataFrame({"foreign_amt": [v] * 6 + [0.0], "inst_amt": [1.0] * 6 + [0.0], "close": [100.0] * 7}, index=idx)
    cum = flowsnap.cumulative(C(), cand)
    assert cum["lists"]["foreign_KOSPI"][0] == {"code": "A", "name": "a", "foreign_amt": 50.0, "inst_amt": 5.0,
                                                "close": 100.0, "days_in_top": 2}
    assert [r["code"] for r in cum["lists"]["inst_KOSPI"]] == ["A", "B"]
    assert cum["to"] == "2026-12-15"


def test_weekly_text_sections():
    track = {"line": 30, "groups": {"픽": {"all": {"n": 4, "win_rate": 25.0, "small": True}}},
             "records": [
                 {"tier": "픽", "code": "A", "name": "에이", "date": "2026-12-15", "status": "승", "win_date": "2026-12-17"},
                 {"tier": "픽", "code": "B", "name": "비", "date": "2026-12-16", "status": "패", "exit_date": "2026-12-18"},
                 {"tier": "픽", "code": "C", "name": "씨", "date": "2026-12-18", "status": "진행중"},
                 {"tier": "픽", "code": "D", "name": "디", "date": "2026-12-08", "status": "패", "exit_date": "2026-12-10"},
                 {"tier": "관심", "code": "E", "name": "이", "date": "2026-12-16", "status": "승", "win_date": "2026-12-17"}]}
    flows = {"cum5": {"from": "2026-12-15", "to": "2026-12-19",
                      "lists": {"foreign_KOSPI": [{"name": "삼성전기", "foreign_amt": 103000.0}]}}}
    t = brief.weekly_text(["2026-12-15", "2026-12-16", "2026-12-18", "2026-12-19"], track, _sec(), flows, "https://x")
    assert t.startswith("🤖 Claude 스크리너\n📅 12/15~12/19 주간 요약 (스캔 4일)")
    assert "이번 주 픽 3종목" in t and "2R 도달 1 · 손절 1" in t
    assert "에이(12/17)" in t and "비(12/18)" in t and "디" not in t
    assert "S2 7→2" in t and "삼성전기 +1,030억" in t and "표본 적음" in t


def test_missing_alert_skips_when_report_or_holiday(tmp_path, monkeypatch):
    from screener import telegram as tg
    sent = []
    monkeypatch.setattr(tg, "send", lambda text, *a, **k: sent.append(text) or True)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    today = tg._kst().date().isoformat()
    (tmp_path / "reports").mkdir()
    monkeypatch.setattr(tg, "market_open_today", lambda: False)
    tg.missing(tmp_path, "why")
    assert sent == []                                   # 휴장일
    monkeypatch.setattr(tg, "market_open_today", lambda: True)
    tg.missing(tmp_path, "실패")
    assert len(sent) == 1 and "실패" in sent[0] and sent[0].startswith("🤖 Claude 스크리너")
    (tmp_path / "reports" / f"{today}.json").write_text("{}")
    tg.missing(tmp_path, "why")
    assert len(sent) == 1                               # 결과 있으면 안 보냄


def test_health_in_brief_and_telegram():
    from kis import brief
    rep = {"date": "2026-12-17", "picks": [], "watch": [],
           "regime": {"KOSPI": {"state": "공격", "size": 1.0, "reasons": []}},
           "health": {"KOSPI": {"good": 4, "weak": 1, "n": 6, "headline": "강세 근거가 우세해요",
                                "items": [{"label": "지수 추세", "value": "4/4", "sub": "", "state": "양호", "hist": [1, 2]}]}}}
    rg = brief.regime(rep)
    assert rg["KOSPI"]["health"]["good"] == 4 and "hist" not in rg["KOSPI"]["health"]["items"][0]
    assert "체력 코스피 양호 4·약화 1/6" in brief.telegram_text(rep, None)


def test_telegram_breakout_followup():
    rep = _rep() | {"breakout_check": {"from_date": "2026-12-16", "items": [
        {"name": "한국피아이엠", "status": "실패", "next_close": 91600, "level": 92000, "gap_pct": -0.43},
        {"name": "가", "status": "확인 전", "next_close": None, "level": 1, "gap_pct": None}]}}
    t = brief.telegram_text(rep, None)
    assert "12/16 돌파 다음 날 종가 확인: 1종목 중 실패 1" in t and "한국피아이엠 ❌ 실패 · 종가 91,600 / 기준선 92,000 (-0.4%)" in t
