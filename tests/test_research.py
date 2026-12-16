import pandas as pd

from screener import research as R


def _df(closes):
    idx = pd.bdate_range("2026-01-01", periods=len(closes))
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"open": c, "high": c * 1.001, "low": c * 0.999, "close": c, "volume": 1e6}, index=idx)


def test_exits_target_and_stop():
    up = _df([100] * 2 + [100 + 2 * k for k in range(60)])      # 꾸준히 상승 → 목표 도달
    ma10 = up["close"].rolling(10, min_periods=1).mean()
    x = R.exits(up, ma10, 1, 95.0)                               # 진입 100, 손절 95 → 1R = 5
    assert x["r2"] > 1.9 and x["r3"] > 2.9 and x["r3"] >= x["r2"]
    assert x["ma10"] > x["r3"]                                   # 추세가 계속되면 10일선 추적이 더 큼
    down = _df([100] * 2 + [100 - k for k in range(60)])         # 바로 하락 → 손절 −1R 근처
    ma10 = down["close"].rolling(10, min_periods=1).mean()
    y = R.exits(down, ma10, 1, 95.0)
    assert all(-1.1 < y[k] < -0.9 for k in ("r3", "r2", "be_r3"))


def test_exits_cancel_when_open_below_stop():
    d = _df([100, 100, 90] + [90] * 50)
    d.loc[d.index[2], "open"] = 90
    assert R.exits(d, d["close"].rolling(10, min_periods=1).mean(), 1, 95.0) == {"cancel": True}
