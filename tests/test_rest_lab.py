import numpy as np
import pandas as pd

from tools.rest_lab import shape


def bars():
    c = np.r_[np.linspace(50, 100, 260), np.full(12, 97.)]             # 오르다가 고점 뒤 12일 쉼
    d = pd.DataFrame({"open": c, "high": c * 1.001, "low": c * .999, "close": c, "volume": 100.}, index=pd.bdate_range("2023-01-02", periods=len(c)))
    return d


def add(d, close, vol):
    t = d.index[-1] + pd.offsets.BDay()
    d.loc[t] = [97., close * 1.001, 96.9, close, vol]
    return d


def test_shapes():
    r = shape(add(bars(), 98.5, 200)).iloc[-1]                          # 10일 고점 넘고 큰 고점 아래, 거래량 늘음
    assert r["rest"] == 12 and r["나"] and r["다"] and not r["가"]
    assert not shape(add(bars(), 98.5, 90)).iloc[-1]["다"]              # 거래량 안 늘음
    r = shape(add(bars(), 102, 200)).iloc[-1]
    assert r["가"] and not r["나"] and not r["다"]
    a = bars()
    assert not shape(a.iloc[:263]).iloc[-1]["나"]                       # 덜 쉼
    x, y = shape(add(bars(), 98.5, 200)), shape(add(add(bars(), 98.5, 200), 500, 1))
    pd.testing.assert_frame_equal(x, y.iloc[:-1])                       # 미래를 안 봄
