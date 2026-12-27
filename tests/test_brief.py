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
    assert t.startswith("🤖 <b>Claude 스크리너 · 12/17(목)</b>\n\n")
    assert "관심 종목 돌파 1</b>" in t and "강한 업종" in t and "오늘 픽 2" in t and "\n  S1\n  S2\n  S3\n" in t   # 픽의 돌파는 픽 줄에
    assert t.endswith('<a href="https://x">x</a>')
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
    assert t.startswith("🤖 <b>Claude 스크리너 · 주간 12/15~12/19</b>\n\n<b>⭐ 이번 주 픽</b>\n새 픽 3 · 진행 중 1\n목표 도달 1 · 손절 1\n지금까지 승률 25% (4건)\n")
    assert "\n에이 · 12/17\n" in t and "\n비 · 12/18\n" in t and "디" not in t
    assert "\n코스피 S2 7→2위\n" in t and "\n삼성전기 +1,030억\n" in t and "\n\n\n" not in t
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
    assert "코스피 <b>공격</b> · 비중 100%\n" in brief.telegram_text(rep, None)


def test_telegram_breakout_followup():
    rep = _rep() | {"breakout_check": {"from_date": "2026-12-16", "items": [
        {"name": "한국피아이엠", "status": "실패", "next_close": 91600, "level": 92000, "gap_pct": -0.43},
        {"name": "가", "status": "확인 전", "next_close": None, "level": 1, "gap_pct": None}]}}
    t = brief.telegram_text(rep, None)
    assert "12/16 돌파 실패 1</b>\n한국피아이엠" in t and "\n가\n" not in t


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
    assert "강한 업종</b>\n1. 소프트웨어" in t and "철강" not in t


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


def test_week_sent_on_last_trading_day():
    from datetime import date
    from screener.telegram import week_to_send as w
    wk = ["2026-12-24", "2026-12-23", "2026-12-22", "2026-12-21"]
    op = {"2026-12-28", "2026-12-29", "2026-12-30", "2027-01-04"}
    assert w(wk, date(2026, 12, 24), opens=op) == sorted(wk)                                  # 금요일 휴장 → 목요일
    nx = ["2026-12-28"] + wk
    assert w(nx, date(2026, 12, 28), opens=op, sent="2026-12-24") == []                       # 이미 보낸 주
    assert w(nx, date(2026, 12, 28), opens=op) == sorted(wk) == w(nx, date(2026, 12, 28), opens=op, sent="2026-12-18")   # 못 보냈으면 월요일
    nx = ["2026-12-30", "2026-12-29"] + nx
    assert w(nx, date(2026, 12, 30), opens=op, sent="2026-12-24") == sorted(nx[:3])           # 목·금 휴장 → 수요일
    assert w(nx, date(2026, 12, 30), opens=op, sent="2026-12-30") == []                       # 같은 날 다시 돌아도 한 번
    assert w(nx, date(2026, 12, 30), opens=op | {"2026-12-31"}, sent="2026-12-24") == []
    assert w(nx, date(2026, 12, 30), sent="2026-12-24") == []                                 # 달력을 못 받으면 다음 주 첫 스캔 때
    assert w(["2027-01-04"] + nx, date(2027, 1, 4), sent="2026-12-24") == sorted(nx[:3])


def test_weekly_mark_only_after_real_send(tmp_path, monkeypatch):
    from datetime import datetime
    from screener import telegram as tg
    (tmp_path / "dates.json").write_text(json.dumps(["2026-12-24", "2026-12-23"]))
    monkeypatch.setattr(tg, "_kst", lambda: datetime(2026, 12, 24, 19))
    monkeypatch.setattr(tg, "open_days", lambda d: {"2026-12-28"})
    monkeypatch.setattr(tg, "token", lambda: "x")
    out = []
    monkeypatch.setattr(tg, "send", lambda t, **k: out.append(t) or len(out) > 1)
    tg.weekly(tmp_path, True, True)
    tg.weekly(tmp_path, True, True)
    assert not (tmp_path / "weekly.json").exists()                                            # 테스트는 기록 안 함
    out.clear()
    tg.weekly(tmp_path)
    assert not (tmp_path / "weekly.json").exists()                                            # 보내기 실패
    tg.weekly(tmp_path)
    tg.weekly(tmp_path)
    assert json.loads((tmp_path / "weekly.json").read_text()) == {"to": "2026-12-24"} and len(out) == 2


def test_flow_lines():
    from kis import brief
    x = lambda n, st, new=False: {"name": n, "st": st, "new": new, "change_pct": 3.2}  # noqa: E731
    xs = [x("가", "오늘 돌파", True), x("나", "뚫기 직전"), x("다", "지지 중", True), x("라", "지지 중")]
    assert brief.flow_lines({"wide": xs}) == ["", "<b>📈 흐름 4</b>", "뚫기 직전 1 · 새로 2", "", "오늘 돌파 1", "  가 +3%"]
    assert brief.flow_lines({"wide": [x("가", "오늘 돌파")] * 8})[-1] == "  외 3개"
    assert brief.flow_lines({}) == [] and brief.flow_lines({"wide": []}) == []


class _Inv:
    """A: 가집계 순매수 → 확정 순매도, B: 그대로 순매수, C: 당일 행 없음, E: 최근 상위였던 종목(오늘 가집계엔 없음)."""
    V = {"A": (-46.0, 278.0), "B": (346.0, 0.0), "E": (500.0, -3.0)}

    def __init__(self):
        self.n = []

    def investor(self, code):
        self.n.append(code)
        if code == "X":
            raise RuntimeError
        idx = pd.to_datetime(["2026-12-23", "2026-12-24"])
        fo, ins = self.V.get(code, (float("nan"), float("nan")))
        return pd.DataFrame({"foreign_amt": [1.0, fo], "inst_amt": [1.0, ins], "foreign_qty": [1.0, fo], "inst_qty": [1.0, ins],
                             "close": [100.0, 110.0]}, index=idx)


def _row(code, fo, ins=0.0):
    return {"rank": 1, "code": code, "name": code, "price": 1.0, "change_pct": 0.0, "foreign_amt": fo, "inst_amt": ins, "invtrust_amt": 5.0}


def test_finalize_reranks_by_confirmed():
    lists = {"foreign_buy_KOSPI": [_row("A", 286.0), _row("B", 200.0), _row("C", 90.0), _row("X", 80.0)]}
    c = flowsnap.Once(_Inv(), "2026-12-24")
    new, ok, est = flowsnap.finalize(c, lists, "2026-12-24", {"KOSPI": {"A": ("A", 1), "E": ("이", 2), "Z": ("제", 1)}})
    buy = new["foreign_buy_KOSPI"]
    assert [(r["rank"], r["code"], r["foreign_amt"]) for r in buy] == [(1, "E", 500.0), (2, "B", 346.0), (3, "C", 90.0), (4, "X", 80.0)]
    assert [r["code"] for r in new["foreign_sell_KOSPI"]] == ["A"]          # 방향이 바뀐 종목은 순매도로
    assert [r["code"] for r in new["inst_buy_KOSPI"]] == ["A"]
    assert buy[1]["change_pct"] == 10.0 and buy[1]["price"] == 110.0 and "invtrust_amt" not in buy[1]
    assert [r["code"] for r in buy if r.get("est")] == ["C", "X"]           # 확정치 못 받은 종목만 가집계 표시, Z 는 빠짐
    assert (ok, est) == (3, 2) and "2종목은 가집계" in flowsnap.basis(ok, est) and "확정치" not in flowsnap.basis(0, 4)
    n = len(c.c.n)
    c.investor("B")
    assert len(c.c.n) == n                                                  # 같은 종목은 한 번만 받음


def test_once_prefers_detail_then_falls_back():
    class D(_Inv):
        def investor_detail(self, code, day):
            d = _Inv.investor(_Inv(), code)
            return d.assign(pension_fund_amt=[1.0, 7.0]) if code == "A" else d.iloc[:1]     # B 는 그날 세부 값이 아직 없음
    c = flowsnap.Once(D(), "2026-12-24")
    new, ok, est = flowsnap.finalize(c, {"foreign_buy_KOSPI": [_row("A", 286.0), _row("B", 200.0)]}, "2026-12-24")
    assert new["inst_buy_KOSPI"][0]["pension_fund_amt"] == 7.0 and "pension_fund_amt" not in new["foreign_buy_KOSPI"][0]
    assert c.c.n == ["B"] and (ok, est) == (2, 0)


def test_new_listing_has_no_nan(monkeypatch):
    """상장 첫날: 전날 행이 빈 값으로 와도 저장 파일에 NaN 이 없어야 화면이 읽는다."""
    from kis.client import KisClient
    c = KisClient("k", "s")
    rows = [{"stck_bsop_date": "20261224", "stck_clpr": "23150", "prdy_ctrt": "189.38", "frgn_ntby_tr_pbmn": "-3100", "orgn_ntby_tr_pbmn": "-22000"},
            {"stck_bsop_date": "20261223", "stck_clpr": "", "prdy_ctrt": "", "frgn_ntby_tr_pbmn": "", "orgn_ntby_tr_pbmn": ""}]
    monkeypatch.setattr(c, "get", lambda *a, **k: ({"output2": rows}, {}))
    new, ok, _ = flowsnap.finalize(flowsnap.Once(c, "2026-12-24"), {"inst_sell_KOSDAQ": [_row("N", 0.0, -8000.0)]}, "2026-12-24")
    assert new["inst_sell_KOSDAQ"][0]["change_pct"] == 189.38 and ok == 1
    json.dumps(new, allow_nan=False)


def test_sub_investor_rankings_and_wide(tmp_path):
    """연기금은 샀는데 금융투자가 팔아 기관 합계 순위에 없는 종목도, 시총 상위라 후보에 들어 연기금 순위에 나온다."""
    (tmp_path / "snap").mkdir()
    (tmp_path / "snap" / "map.json").write_text(json.dumps({"g": [], "c": {"P": [0, 900, 0], "Q": [0, 100, 1], "R": [0, 1, 0]}}))
    (tmp_path / "snap" / "2026-12-24.json").write_text(json.dumps({"c": {"P": ["피"], "Q": ["큐"]}}))
    w = flowsnap.wide(tmp_path)
    assert w == {"KOSPI": {"P": ("피", 0)}, "KOSDAQ": {"Q": ("큐", 0)}}
    assert flowsnap.wide(tmp_path / "none") == {"KOSPI": {}, "KOSDAQ": {}}
    assert flowsnap.merged({"KOSPI": {"P": ("피", 3)}}, w)["KOSPI"] == {"P": ("피", 3)}      # 상위권 날 수는 남김

    class D(_Inv):
        def investor_detail(self, code, day):
            i = pd.date_range("2026-12-18", periods=8)                       # 24일 다음 날도 들어 있음
            return pd.DataFrame({"foreign_amt": 1.0, "inst_amt": -1.0, "pension_fund_amt": 50.0, "securities_amt": -51.0,
                                 "invtrust_amt": 0.0, "close": 10.0, "change_pct": 1.0, "foreign_qty": 1.0, "inst_qty": 1.0}, index=i)
    c = flowsnap.Once(D(), "2026-12-24")
    new, _, _ = flowsnap.finalize(c, {}, "2026-12-24", w)
    assert [r["code"] for r in new["pension_buy_KOSPI"]] == ["P"] and new["inst_buy_KOSPI"] == []
    assert [r["code"] for r in new["securities_sell_KOSDAQ"]] == ["Q"] and new["invtrust_buy_KOSPI"] == []
    cum = flowsnap.cumulative(c, w, "2026-12-24")
    assert cum["to"] == "2026-12-24" and cum["lists"]["pension_KOSPI"][0]["pension_fund_amt"] == 250.0


def test_open_days_from_kis_calendar(monkeypatch):
    from datetime import date
    from kis import client
    from screener import telegram as tg
    monkeypatch.setenv("KIS_APP_KEY", "k")
    monkeypatch.setenv("KIS_APP_SECRET", "s")
    asked = []
    row = lambda d, o: {"bass_dt": d, "wday_dvsn_cd": "4", "opnd_yn": o}  # noqa: E731
    monkeypatch.setattr(client.KisClient, "get", lambda self, p, q, *a, **k: (asked.append(q["BASS_DT"]) or
                        {"output": [row("20261230", "Y"), row("20261231", "N"), row("20270104", "Y")]}, {}))
    assert tg.open_days(date(2026, 12, 30)) == {"2026-12-30", "2027-01-04"} and asked == ["20261230"]
    assert tg.open_days(date(2027, 1, 8)) is None and len(asked) == 1        # 금요일엔 안 물어봄
    monkeypatch.setattr(client.KisClient, "get", lambda *a, **k: ({"output": []}, {}))
    assert tg.open_days(date(2026, 12, 30)) is None
