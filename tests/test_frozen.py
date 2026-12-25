import pandas as pd

from screener import data
from tools import frozen


def test_roundtrip(tmp_path, monkeypatch):
    df = pd.DataFrame({k: [1.5, 2., 3.] for k in ("open", "high", "low", "close", "volume")}, index=pd.bdate_range("2026-12-22", periods=3))
    u = pd.DataFrame({"code": ["005930"], "name": ["삼성전자"], "market": ["KOSPI"], "mcap_eok": [1.]})
    monkeypatch.setattr(data, "universe", lambda: u)
    monkeypatch.setattr(data, "ohlcv", lambda s, n=300: df)
    frozen.save(tmp_path)
    monkeypatch.setattr(data, "ohlcv", None)
    frozen.install(tmp_path)
    assert data.universe()["code"].tolist() == ["005930"]
    pd.testing.assert_frame_equal(data.ohlcv("KOSPI", 2), df.iloc[-2:], check_freq=False, check_names=False)
