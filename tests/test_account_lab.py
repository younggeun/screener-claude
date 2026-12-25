import numpy as np
import pandas as pd

from tools import account_lab as A

PX = np.array([100., 110, 120, 130, 140, 150])


def tr(code, ed, xd, e, x, at="open", size=1., rs=90., risk=.05, px=PX):
    return A.Trade(code, f"s{ed}", ed, xd, e, x, at, size, rs, 1., risk, px)


def test_account_by_hand():
    # 자리 2개 (한 자리 50%). a: 1일 시가 100 에 0.5 → 3일 시가 120 에 팜 = 0.5*1.2*0.998 = 0.5988. b: 1일에 삼, 장중 손절 95
    r = A.account([tr("a", 1, 3, 100, 120), tr("b", 1, 2, 100, 95, "mid")], 0, 4, slots=2)
    assert abs(r["eq"][1] - (.5 * 1.1 + .5 * 1.1)) < 1e-12                       # 1일 종가 110
    assert abs(r["eq"][2] - (.5 * 1.2 + .5 * .95 * .998)) < 1e-12
    assert abs(r["eq"][-1] - (.5988 + .47405)) < 1e-12 and r["took"] == 2


def test_slots_held_and_size_zero():
    ts = [tr("a", 1, 5, 100, 150), tr("a", 2, 5, 100, 150), tr("b", 1, 3, 100, 100, rs=95), tr("c", 1, 3, 100, 100, rs=80), tr("d", 1, 3, 100, 100, size=0.)]
    r = A.account(ts, 0, 4, slots=2)
    assert set(r["pnl"]) == {("a", "s1"), ("b", "s1")} and r["full"] == 1          # c 는 자리 없음, 가진 a 는 더 안 삼, 비중 0 은 안 삼
    # 시가에 판 자리는 같은 날 쓸 수 있고, 장중 손절한 자리는 다음 날부터
    assert A.account([tr("a", 1, 2, 100, 90, "open"), tr("b", 2, 4, 100, 100)], 0, 4, slots=1)["took"] == 2
    assert A.account([tr("a", 1, 2, 100, 90, "mid"), tr("b", 2, 4, 100, 100)], 0, 4, slots=1)["took"] == 1


def test_idle_in_index_and_weight():
    on = np.array([True, True, True, False, False, False])
    r = A.account([], 0, 4, idx=(PX, PX, on))
    assert abs(r["eq"][-1] - (1 - .0005) * 130 / 110 * (1 - .0005)) < 1e-12        # 1일에 사고 3일 시가에 팜
    w = A.account([tr("a", 1, 3, 100, 100, risk=.08)], 0, 2, weight=lambda x: min(A.CAP, A.RISK / x.risk) * x.size)
    assert abs(w["eq"][1] - (1 + .0625 * .1)) < 1e-12


def test_perf_better_chain():
    d = pd.to_datetime(["2020-01-01", "2020-07-01", "2021-12-31"])
    p = A.perf(np.array([1., .8, 1.21]), d)
    assert abs(p["mdd"] + .2) < 1e-12 and abs(p["cagr"] - .1) < .001
    assert A.better({"cagr": .1, "mdd": -.1}, {"cagr": .15, "mdd": -.3}) and not A.better({"cagr": -.01, "mdd": -.3}, {"cagr": -.02, "mdd": -.2})
    y = A.chain([(np.array([1., .8, 1.21]), d)], "%Y")
    assert abs(np.exp(y.sum()) - 1.21) < 1e-12 and list(y.index) == ["2020", "2021"]


def test_build_uses_next_open_and_ledger_rules():
    n = 40
    c = np.r_[np.full(30, 100.), [105, 110, 115, 120, 100, 98, 97, 96, 95, 94]]
    d = pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": 1.}, index=pd.bdate_range("2020-01-01", periods=n))
    p = pd.DataFrame([{"code": "x", "date": str(d.index[30].date()), "stop": 50., "entry": 220., "size_": 1., "rs": 90, "vol_x": 2}])   # 장부는 액면 분할 전 값
    t = A.build(p, {"x": d}, d.index, "card")[0]
    assert (t.ed, t.e, t.why, t.at, t.xd, t.x) == (31, 110., "손절", "open", 34, 100.) and abs(t.risk - .08) < 1e-9


def test_monthly_equal_weight_and_tax():
    days = pd.bdate_range("2020-01-30", periods=6)                                 # 2월 3일(위치 2)에 다시 맞춤
    c = np.array([[10., 10, 10]] * 3 + [[20., 10, 10]] * 3)
    px = {"o": c, "c": c, "raw": np.ones_like(c, bool), "liq": np.ones_like(c, bool), "rank": np.array([[3., 2, 1]] + [[1., 2, 3]] * 5)}
    r = A.monthly(px, days, np.ones(6, bool), 0, 5, 1)
    assert abs(r["eq"][-1] - (1 - A.TAX)) < 1e-12                                  # 0번을 팔고 2번으로: 2배가 되기 전에 갈아탐
    r = A.monthly(px, days, np.zeros(6, bool), 0, 5, 1)
    assert (r["eq"] == 1).all()
