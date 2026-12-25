import numpy as np
import pandas as pd

from screener.exits import Prep
from tools import vcp_prob_lab as V


def test_touch_no_time_limit():
    n = 200
    o = np.full((n, 5), 100.)
    h, lo = o + 1, o - 1
    h[150, 0] = 121                                  # 한참 뒤에 위
    lo[30, 1], h[90, 1] = 79, 130                    # 아래가 먼저
    h[60, 2], lo[60, 2] = 125, 70                    # 같은 날 둘 다 → 못 오름
    h[0, 3] = 200                                    # 신호일 값은 안 봄, 그 뒤 안 닿음
    o[1, 4] = np.nan                                 # 못 삼
    r = V.touch(o, h, lo, 0, .2)
    assert r[:3].tolist() == [1, 0, 0] and np.isnan(r[3]) and np.isnan(r[4])


def test_ride_sells_next_open_after_close_break():
    c = np.r_[np.full(30, 100.), np.linspace(101, 150, 50), np.linspace(148, 130, 10), np.linspace(131, 160, 20), np.linspace(155, 100, 20)]
    d = pd.DataFrame({"open": c, "high": c * 1.001, "low": c * .999, "close": c, "volume": 1.}, index=pd.bdate_range("2024-01-01", periods=len(c)))
    P = Prep(d)
    ret, k, live = V.ride(P, 30, 95.)
    line = 130 * .999                                # 확정된 스윙 저점으로 올라간 파는 선
    first = next(i for i in range(100, len(c)) if c[i] < line)
    assert k == first + 1 and not live and abs(ret - ((c[k] / c[31] - 1) * 100 - .2)) < 1e-9
    assert V.ride(Prep(d.iloc[:105]), 30, 95.)[2]


def _answer(code, date):
    d = pd.read_csv(f"tests/data/answer_{code}.csv", index_col="date", parse_dates=True).astype(float)
    return V.stairs(Prep(d), d.index.get_loc(date)), d


def test_stairs_on_answers():
    (ret, k, live, ups), d = _answer("150900", "2026-11-03")          # 다음 날 장중에 첫 손절
    assert (round(ret, 1), live, ups) == (-10.2, False, 0) and str(d.index[k].date()) == "2026-11-04"
    (ret, k, live, ups), d = _answer("236200", "2026-12-04")          # 고점 한 번 넘고 들고 있음
    assert live and ups == 1 and k == len(d) - 1


def test_stairs_steps():
    #        신호 산날 고점 쉼 쉼 넘음 쉼 쉼 넘음 | 넘은 고점 130 의 -10% = 117
    c = np.array([100, 100, 110, 105, 106, 120, 112, 113, 125, 118, 116, 90.])
    h = np.array([100, 101, 112, 106, 107, 130, 113, 114, 126, 119, 118, 90.])
    d = pd.DataFrame({"open": c, "high": h, "low": c - 1, "close": c, "volume": 1.}, index=pd.bdate_range("2024-01-01", periods=12))
    ret, k, live, ups = V.stairs(Prep(d), 0)                          # 125 는 130 을 못 넘음 → 선은 112×0.9
    assert (ups, k, live) == (1, 11, True) and abs(ret + 10.2) < 1e-9
    d.loc[d.index[8], ["close", "high"]] = 131
    ret, k, live, ups = V.stairs(Prep(d), 0)                          # 130 을 넘음 → 117, 종가 116 → 다음 날 시가
    assert (ups, k, live) == (2, 11, False) and abs(ret + 10.2) < 1e-9
