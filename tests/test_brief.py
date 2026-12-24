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
    assert t.startswith("🤖 <b>Claude 스크리너 · 12/17(목) 마감</b>\n\n")
    assert "<b>돌파</b> 2 · <b>픽</b> 2" in t
    assert "오늘 돌파 2종목" in t and "주도 업종" in t and "오늘 픽 2" in t
    assert "S2↑5" in t and "기계·장비 주도" in t and t.endswith('<a href="https://x">x</a>')
    assert "\n\n\n" not in t                            # 섹션 사이 빈 줄은 하나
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
    assert t.startswith("🤖 <b>Claude 스크리너 · 주간 12/15~12/19</b> (4일)\n\n<b>실제 승률</b> 25%")
    assert "<b>이번 주 픽</b> 3 · 2R 1 · 손절 1 · 보유 1" in t
    assert "• 12/17 에이" in t and "• 12/18 비" in t and "디" not in t
    assert "• 코스피 ▲ S2 7→2" in t and "삼성전기 1,030억" in t and "표본 적음" in t
    assert "주도:" not in t                              # 주간 글엔 주도 업종 목록 없음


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
    assert "<b>체력</b> 코스피 양호 4·약화 1 (/6)" in brief.telegram_text(rep, None)


def test_telegram_breakout_followup():
    rep = _rep() | {"breakout_check": {"from_date": "2026-12-16", "items": [
        {"name": "한국피아이엠", "status": "실패", "next_close": 91600, "level": 92000, "gap_pct": -0.43},
        {"name": "가", "status": "확인 전", "next_close": None, "level": 1, "gap_pct": None}]}}
    t = brief.telegram_text(rep, None)
    assert "12/16 돌파 다음 날 종가 확인</b> 1종목 중 실패 1" in t and "한국피아이엠 ❌ 실패 · 종가 91,600 / 기준선 92,000 (-0.4%)" in t


def test_telegram_html_escape_and_plain_fallback(monkeypatch):
    from screener import telegram as tg
    rep = _rep()
    rep["picks"][0]["name"] = "A&B<우>"
    t = brief.telegram_text(rep, None, "https://x/?a=1&b=2")
    assert "A&amp;B&lt;우&gt;" in t and "A&B<우>" not in t and 'href="https://x/?a=1&amp;b=2"' in t
    plain = tg._plain(t)
    assert "A&B<우>" in plain and "<b>" not in plain and plain.endswith("🔗 https://x/?a=1&b=2")
    calls = []

    def fake(method, tok, **p):
        calls.append(p)
        return {"ok": "parse_mode" not in p, "description": "can't parse entities"}
    monkeypatch.setattr(tg, "call", fake)
    assert tg.send(t, "tok", "1", html=True)
    assert calls[0]["parse_mode"] == "HTML" and "parse_mode" not in calls[1] and "<b>" not in calls[1]["text"]
    assert tg._test_mark(t).startswith("🤖 <b>Claude 스크리너 [테스트] · ")


def test_long_text_cut_on_line_boundary():
    t = brief._fit(["<b>제목</b>"] + [f"• <b>종목{i}</b> 진입 1,000 · 손절 950" for i in range(400)])
    assert len(t) <= 4000 and t.endswith("\n…") and t.count("<b>") == t.count("</b>")


def test_telegram_lead_groups_replace_sectors():
    from kis.brief import telegram_text
    rep = {"date": "2026-12-21", "picks": [], "watch": [], "near": []}
    grp = {"groups": [{"name": "소프트웨어", "rank": 1, "of": 44, "tier": "주도", "rank_prev": 6, "rs_med": 90, "above50": 93.9,
                       "counts": {"W": 2}},
                      {"name": "철강", "rank": 30, "of": 44, "tier": "약세", "rs_med": 20, "above50": 10, "counts": {}}]}
    t = telegram_text(rep, {"KOSPI": {}}, "", grp)
    assert "주도 그룹" in t and "소프트웨어" in t and "↑5" in t and "관심 2" in t and "철강" not in t and "주도 업종" not in t


def test_held_note_explains_overlap_between_today_pick_and_earlier_pick():
    from kis import brief
    def note(state, action):
        rep = {"picks": [{"code": "a", "action": action, "risk": {"entry": 361000}}], "holding": [{"code": "a", "state": state, "pick_date": "2026-12-22"}]}
        return brief.held_note(rep, "a")
    assert note("내일 매도", "대기") == "12/22 픽을 들고 있다면 다음 거래일 시가 매도 (종가 10일선 아래) · 새로 사는 건 361,000원을 돌파할 때만"
    assert "엇갈리니" in note("내일 매도", "눌림") and "더 사라는 뜻은 아님" in note("유지", "눌림")
    assert note("손절", "눌림") == "12/22 픽은 손절로 끝남 · 오늘 새로 나온 픽" and note("진입 대기", "대기") == "12/22부터 돌파 대기 중"
    assert brief.held_note({"picks": [{"code": "a"}]}, "a") == ""


def test_week_without_friday_scan_is_sent_on_next_first_scan():
    from datetime import date
    from screener.telegram import week_to_send as w
    wk = ["2026-12-24", "2026-12-23", "2026-12-22", "2026-12-21"]
    assert w(wk, date(2026, 12, 24)) == []                                     # 목요일엔 아직
    assert w(["2026-12-28"] + wk, date(2026, 12, 28)) == sorted(wk)            # 금요일 휴장 → 월요일에
    assert w(["2026-12-29", "2026-12-28"] + wk, date(2026, 12, 29)) == []      # 한 번만
    assert w(["2026-12-18", "2026-12-17"], date(2026, 12, 18)) == ["2026-12-17", "2026-12-18"]
    assert w(["2026-12-21", "2026-12-18"], date(2026, 12, 21)) == []           # 금요일에 이미 보냄
    assert w(wk, date(2026, 12, 25)) == [] and w([], date(2026, 12, 25)) == []


def test_weekly_going_lines():
    from kis import brief
    g = lambda c, st, d, gain: {"code": c, "name": c, "state": st, "date": d, "gain": gain}  # noqa: E731
    reps = [{"date": "2026-12-21", "going": [g("a", "끝남", "2026-12-01", 5), g("b", "끝남", "2026-12-01", -3)]},
            {"date": "2026-12-24", "going": [g("a", "진행", "2026-12-23", 7), g("c", "쉬는 중", "2026-12-01", 30)]}]
    t = "\n".join(brief.weekly_going(["2026-12-21", "2026-12-24"], reps))
    assert "이어지는 추세 2" in t and "이번 주 시작 1: a +7%" in t and "이번 주 끝남 1: b -3%" in t
    part = "\n".join(brief.weekly_going(["2026-12-21", "2026-12-24"], [{"date": "2026-12-21"}, {**reps[0], "date": "2026-12-24"}]))
    assert "• 끝남 2 (12/24 하루 기록): a +5%" in part and "이번 주 끝남" not in part
    part = "\n".join(brief.weekly_going(["2026-12-21", "2026-12-22", "2026-12-24"], reps))
    assert "• 끝남 1 (12/21·12/24 기록): b -3%" in part
    assert brief.weekly_going(["2026-12-21"], []) == [] and brief.weekly_going(["2026-12-21"], [{}]) == []
