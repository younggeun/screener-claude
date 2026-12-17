import numpy as np
import pandas as pd

from screener import track
from screener.indicators import choch_level, swing_lows


def _df(lows, rise=1.0):
    idx = pd.bdate_range("2026-10-01", periods=len(lows))
    lo = pd.Series(lows, index=idx, dtype=float)
    return pd.DataFrame({"open": lo + rise, "high": lo + 2 * rise, "low": lo, "close": lo + 1.5 * rise, "volume": 1e6})


def test_swing_low_confirmed_only_after_k_bars():
    lows = [10, 9, 8, 7, 6, 5, 6, 7, 8, 9, 10, 11]      # 5번째(값 5)가 스윙 저점, 5봉 뒤 확정
    assert swing_lows(lows, 5) == [(5, 5.0, 10)]
    assert choch_level(lows, 9, 5) is None               # 아직 확정 전 (미래 참조 없음)
    assert choch_level(lows, 10, 5) == 5.0


def test_exit_choch_trails_up_and_exits_on_break():
    # 저점 50 → 상승 → 새 저점 70 확정 → 기준 70으로 올라감 → 종가 70 아래로 깨지면 청산
    up = list(np.linspace(55, 80, 10))
    dip = [75, 72, 70, 72, 75, 78, 80, 82, 84, 86, 88]
    lows = [60, 58, 56, 54, 52, 50, 52, 54, 56, 58, 60] + up + dip + [60, 58]
    df = _df(lows)
    date = df.index[10].strftime("%Y-%m-%d")
    after = df[df.index > pd.Timestamp(date)]
    out = track.exit_choch(df, after, 0, entry=float(after["open"].iloc[0]), stop=45.0)
    assert out.get("exitch_why") == "스윙 저점 이탈"
    assert out["rch"] > 0                                 # 올라간 기준(70) 덕에 이익을 지키고 나옴


def test_stats_has_choch_and_mix():
    rs = [{"status": "패", "r10": -1.0, "rch": 2.0, "rmix": 0.5}, {"status": "패", "r10": 0.5, "rch": -1.0, "rmix": -0.25}]
    s = track.stats(rs)
    assert s["n_ch"] == 2 and s["sum_ch"] == 1.0 and s["n_mix"] == 2 and s["sum_mix"] == 0.25
