import numpy as np
import pandas as pd

from kis import brief
from kis_mcp import screener as ms
from screener import scan


def _df(closes, high_bump=0.0):
    idx = pd.bdate_range("2025-01-01", periods=len(closes))
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"open": c, "high": c * (1 + high_bump), "low": c * 0.99, "close": c, "volume": 1e6})


def test_flat_then_breakout_is_squeeze_breakout():
    closes = [10000.0] * 80 + [10500.0]           # 80일 횡보(이평 한 점) → 오늘 20일 고가 돌파
    q = scan.squeeze(_df(closes, 0.002))
    assert q and q["breakout"] and q["strong"] and q["spread"] <= 2


def test_flat_no_breakout_is_squeeze_only():
    q = scan.squeeze(_df([10000.0] * 80, 0.002))
    assert q and not q["breakout"]


def test_trending_stock_has_no_squeeze():
    closes = list(10000 * np.exp(np.linspace(0, 0.6, 80)))   # 꾸준한 급등 → 이평이 벌어짐
    assert scan.squeeze(_df(closes)) is None


def test_squeeze_in_telegram_and_mcp():
    p = {"code": "000001", "name": "가", "market": "KOSPI", "close": 1, "main_setup": "x",
         "score": {"total": 80, "grade": "A"}, "risk": {"entry": 100, "stop": 95},
         "squeeze": {"spread": 1.6, "breakout": True, "strong": True}}
    assert brief._row(p, "picks", 1)["squeeze"]["breakout"]
    assert "수렴 후 돌파" in ms._squeeze(p) and "강한 수렴" in ms._squeeze(p)
    assert ms._squeeze({"squeeze": None}) is None
