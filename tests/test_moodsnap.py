"""시장 분위기·시장 수급·연속 매수 저장."""
import json

import pandas as pd

from kis import moodsnap as M

DAYS = pd.bdate_range("2026-12-15", "2026-12-24")      # 8일
DAY = "2026-12-24"


def df(f, p, close=None, days=DAYS):
    n = len(days)
    return pd.DataFrame({"close": close or [100.0 + i for i in range(n)], "foreign_amt": f, "pension_fund_amt": p, "invtrust_amt": [0.0] * n}, index=days)


def test_run():
    assert [M.run(v) for v in ([], [1, 0], [-1, 2, 3], [5, -1, -2], [1, 1])] == [0, 0, 2, -2, 2]


def test_lists():
    fr = {"A": df([-1] + [1000] * 7, [-5] * 4 + [500] * 4),
          "B": df([10] * 8, [-1] * 8),                                     # 이어졌지만 합계 30억 안 됨
          "C": df([9000] * 7, [9000] * 7, days=DAYS[:-1])}                 # 그날 값이 없는 종목
    L = M.lists(fr, {"A": "에이"}, DAY)
    assert [(x["c"], x["n"], x["run"], x["amt"]) for x in L["foreign"]] == [("A", "에이", 7, 7000)] and L["pension"] == [] == L["invtrust"]
    assert L["foreign"][0]["chg"] == 7.0 and len(L["foreign"][0]["b"]) == 8
    assert [(x["c"], x["f"], x["p"], x["days"]) for x in L["both"]] == [("A", 5000, 1995, 4)]
    assert M.lists({"A": df([1000] * 8, [float("nan")] * 8)}, {}, DAY)["foreign"][0]["chg"] is None   # 자료 처음부터 계속 샀으면 시작 가격을 모름


def mk(last=1.0):
    return pd.DataFrame({f"{k}_amt": [1.0] * 7 + [last] for k in ("foreign", "inst", "pension", "invtrust", "securities", "indiv")}, index=DAYS)


def test_market_skips_unpublished_day():
    assert M.market(mk(), DAY)["d"][-1] == DAY and M.market(mk(), DAY)["w"]["inst"]["run"] == 8
    assert M.market(mk(0.0), DAY)["d"][-1] == "2026-12-23"


class C:
    def market_investor(self, m, d):
        if m == "KOSDAQ":
            raise RuntimeError
        return mk()

    def vkospi(self, end, n):
        return {"2026-12-24": 41.0, "2026-12-28": 99.0}

    def market_funds(self, d):
        raise RuntimeError


def test_save_accumulates(tmp_path, monkeypatch):
    monkeypatch.setattr(M.series, "__defaults__", (lambda p, n=1: {"2026-12-23": 14.0},))
    (tmp_path / "mood").mkdir()
    (tmp_path / "mood/series.json").write_text(json.dumps({"vkospi": {"d": ["2026-12-23"], "v": [40.0]}, "deposit": {"d": ["2026-12-22"], "v": [88.0]}}))
    msg = M.save(tmp_path, C(), {"A": df([1000] * 8, [0] * 8)}, {}, DAY)
    S = json.loads((tmp_path / "mood/series.json").read_text())
    assert S["vkospi"] == {"d": ["2026-12-23", "2026-12-24"], "v": [40.0, 41.0]}       # 이어 붙이고, 뒷날 값은 안 넣음
    assert S["deposit"]["v"] == [88.0] and "deposit(RuntimeError)" in msg and "KOSDAQ" in msg   # 실패하면 앞 값이 남음
    D = json.loads((tmp_path / f"mood/{DAY}.json").read_text())
    assert list(D["market"]) == ["KOSPI"] and D["lists"]["foreign"][0]["run"] == 8


def test_daily_fetches_only_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(M.series, "__defaults__", (lambda p, n=1: {"2026-12-23": 14.0},))
    (tmp_path / "reports").mkdir()
    (tmp_path / f"reports/{DAY}.json").write_text(json.dumps({"picks": [{"code": "A", "name": "에이"}], "wide": [{"code": "B", "name": "비"}, {"code": "X", "name": "없음"}], "past": None}))

    class O:
        c, asked = C(), []
        got = {"A": df([300] * 8, [-1] * 7 + [10])}

        def investor(self, k):
            self.asked.append(k)
            if k == "X":
                raise RuntimeError
            self.got[k] = df([400] * 8, [-1] * 4 + [500] * 4)
    o = O()
    msg = M.daily(tmp_path, o, {}, DAY)
    assert sorted(o.asked) == ["B", "X"] and "흐름 표시 2/2종목" in msg
    D = json.loads((tmp_path / f"mood/{DAY}.json").read_text())
    assert D["own"] == {"A": [8, 0, 0, 0], "B": [8, 4, 0, 1]} and D["lists"]["foreign"][0]["n"] == "비"
    B = json.loads((tmp_path / "mood/own.json").read_text())
    assert B["date"] == DAY and B["c"]["B"][1] == [-1] * 4 + [500] * 4
    assert M.own({"A": df([1000] * 8, [1] * 8).drop(columns=["pension_fund_amt"])}, ["A"], DAY) == ({}, {})   # 세부 주체를 못 받은 종목은 뺀다


def test_telegram_lines():
    from kis import brief
    v = lambda x, r: {"v": [1, x], "run": r}  # noqa: E731
    mood = {"market": {"KOSPI": {"d": ["2026-12-23", DAY], "w": {"foreign": v(-398700, -1), "inst": v(1556441, 9), "pension": v(118900, 1)}},
                       "KOSDAQ": {"d": ["2026-12-22", "2026-12-23"], "w": {"foreign": v(4000, 1), "inst": v(-4800, -3), "pension": v(0, 0)}}},
            "own": {"A": [0, 4, 0, 1], "B": [0, 10, 0, 0], "Z": [9, 9, 9, 1]}}
    S = {"vkospi": {"d": ["2026-12-23", DAY, "2026-12-28"], "v": [41.59, 41.0, 99.0]}, "vix": {"d": ["2026-12-22", "2026-12-23"], "v": [15.0, 16.0]}}
    assert brief.mood_lines(mood, S, DAY) == [
        "", "<b>💰 수급</b>", "코스피", "  외국인 −3,987억", "  기관 +1.6조 · 9일 연속", "", "코스닥 (12/23)", "  외국인 +40억", "  기관 −48억 · 3일 연속",
        "", "VKOSPI 41.0 (−1.4%)", "VIX 16.0 (+6.7%) (12/23)"]
    x = lambda c, n: {"code": c, "name": n, "st": "오늘 돌파", "new": False, "change_pct": -0.2}  # noqa: E731
    rep = {"date": DAY, "picks": [], "regime": {}, "wide": [x("C", "씨"), x("A", "가&나"), x("B", "비")]}
    assert brief.flow_lines(rep, mood)[-3:] == ["  가&amp;나 0% · 연기금 4일째", "  비 0% · 연기금 10일째", "  씨 0%"]      # 사는 곳이 있는 종목 먼저
    t = brief.telegram_text(rep, None, "", None, mood, S)
    assert "💰 수급" in t and "\n\n\n" not in t and "오늘 픽 없음" in t
    assert brief.mood_lines(None, None, DAY) == [] and "수급" not in brief.telegram_text(rep, None)


def test_hot():
    import numpy as np
    i = pd.bdate_range(end=DAY, periods=25)
    fr = {f"K{n:02d}": pd.DataFrame({"foreign_amt": np.full(25, (n - 5) * 100.0)}, index=i) for n in range(12)}
    fr["Q00"] = pd.DataFrame({"foreign_amt": np.full(25, 900.0)}, index=i)                         # 코스닥은 한 종목뿐 → 상위를 안 매김
    fr["K12"] = pd.DataFrame({"foreign_amt": np.full(10, 9e5)}, index=i[-10:])                     # 20일이 안 됨
    w = [{"code": k, "market": "KOSDAQ" if k[0] == "Q" else "KOSPI", "value_eok": 100} for k in fr]
    h = M.hot(fr, w, DAY)
    assert h["K11"] == [6.0, 1] and h["K10"] == [5.0, 1] and h["K09"] == [4.0, 1] and h["K08"][1] == 0   # 12개 중 위 20%: 10·11·12번째
    assert h["K05"] == [0.0, 0] and h["Q00"] == [9.0, 0] and "K12" not in h and M.hot(fr, [], DAY) == {}
