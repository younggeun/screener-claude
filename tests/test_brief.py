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
