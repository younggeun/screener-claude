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
