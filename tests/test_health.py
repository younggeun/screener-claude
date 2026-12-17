import numpy as np
import pandas as pd

from screener import health


def _px(trend, n=300, seed=0):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2025-09-01", periods=n)
    c = pd.Series(100 * np.cumprod(1 + trend + rng.normal(0, 0.01, n)), index=idx)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)


def test_uptrend_is_mostly_good_and_downtrend_mostly_weak():
    up = {f"{i:06d}": _px(0.003, seed=i) for i in range(40)}
    dn = {f"{i:06d}": _px(-0.003, seed=i) for i in range(40)}
    h_up = health.market(up, _px(0.003, seed=99), 1)
    h_dn = health.market(dn, _px(-0.003, seed=98), 6)
    assert h_up["good"] >= 4 and h_up["headline"] == "강세 근거가 우세해요"
    assert h_dn["weak"] >= 4 and h_dn["headline"] == "약세 근거가 우세해요"
    assert [i["key"] for i in h_up["items"]] == ["trend", "ad", "hl", "breadth", "vol", "dist"]
    assert len(h_up["items"][0]["hist"]) == health.HIST and h_up["stocks"] == 40
    assert health.line(h_up).startswith("양호 ")


def test_mcap_parsing():
    from screener import data, scan
    assert data._num("4,437,011") == 4437011.0 and data._num(None) is None
    assert scan._mcap(float("nan")) is None and scan._mcap(0) is None and scan._mcap(1234.0) == 1234.0
