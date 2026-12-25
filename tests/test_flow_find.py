import numpy as np
import pandas as pd

from tools.flow_find import find


def make(dip):
    """옛 고점 110 → 100 근처 횡보 → 거래량 늘며 150 → 조정(dip) → 거래량 붙으며 고점 아래."""
    c = np.r_[np.full(200, 100.), np.linspace(100, 109, 10), np.linspace(108, 100, 10), np.full(40, 100.), np.linspace(101, 150, 25), np.linspace(148, dip, 12), np.linspace(dip * 1.02, 146, 12)]
    v = np.r_[np.full(260, 100.), np.full(25, 300.), np.full(12, 100.), np.linspace(110, 400, 12)]
    return pd.DataFrame({"open": c, "high": c * 1.005, "low": c * .995, "close": c, "volume": v * 1e6}, index=pd.bdate_range("2023-01-02", periods=len(c)))


def test_holds_old_high():
    a = [x for x in find(make(111.), 1e6) if x["kind"] == "A"]
    assert len(a) == 1 and a[0]["why"] == "이전 고점" and abs(a[0]["sup"] - 109 * 1.005) < .01
    assert not [x for x in find(make(100.), 1e6) if x["kind"] == "A"]           # 지지를 깨면 안 나옴


def test_no_future():
    d = make(111.)
    n = len(d) - 2
    assert [x for x in find(d, 1e6) if x["i"] < n] == find(d.iloc[:n], 1e6)
