"""연구용 오닐 셋업: 3주 타이트, 쌍바닥 (C.RESEARCH_SETUPS 일 때만 스캔에 들어감)."""
import numpy as np
import pandas as pd

from screener import config as C, patterns as P


def _frame(closes, vols=None, start="2025-01-06", spread=0.004):
    c = np.asarray(closes, float)
    o = np.r_[c[0], c[:-1]]
    v = np.full(len(c), 1e5) if vols is None else np.asarray(vols, float)
    idx = pd.bdate_range(start, periods=len(c))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * (1 + spread), "low": np.minimum(o, c) * (1 - spread),
                         "close": c, "volume": v}, index=idx)


def _breakout_day(df, pivot, vol=4e5):
    """마지막 봉을 피벗 +2% 종가, 거래량 4배, 고가 근처 마감으로."""
    c = pivot * 1.02
    df.iloc[-1, df.columns.get_indexer(["open", "high", "low", "close", "volume"])] = [pivot * 0.995, c * 1.003, pivot * 0.99, c, vol]
    return df


def test_three_weeks_tight_breakout():
    up = list(np.linspace(100, 140, 80))                       # 16주 상승 (+40%)
    flat = [140 + (0.3 if i % 2 else -0.3) for i in range(15)]  # 3주 횡보 (종가 ±0.3)
    df = _frame(up + flat + [141])                               # 2025-01-06(월) 시작 → 주 단위로 딱 떨어짐
    pivot = float(df["high"].iloc[80:95].max())
    df = _breakout_day(df, pivot)
    x = P.three_weeks_tight(df, 1e5)
    assert x and x["setup"] == "3주 타이트 돌파" and x["kind"] == "돌파"
    assert abs(x["pivot"] - pivot) < 1e-6 and x["stop"] < x["pivot"]


def test_three_weeks_loose_is_not_tight():
    up = list(np.linspace(100, 140, 80))
    loose = [140 + (3 if (i // 5) % 2 else -3) for i in range(15)]  # 주봉 종가 137 → 143 → 137 (4% 넘게 차이)
    df = _breakout_day(_frame(up + loose + [141]), 145)
    assert P.three_weeks_tight(df, 1e5) is None


def _w_path(second_low):
    run = list(np.linspace(80, 120, 60))                         # 선행 상승 +50%
    a_to_b = list(np.linspace(120, 96, 15))                      # A 120 → B 96 (−20%)
    b_to_c = list(np.linspace(96, 110, 12))                      # C 110
    c_to_d = list(np.linspace(110, second_low, 12))
    d_up = list(np.linspace(second_low, 109, 10))
    return run + a_to_b + b_to_c + c_to_d + d_up + [109.5]


def test_double_bottom_breakout_over_middle_peak():
    df = _frame(_w_path(94))                                     # D 94: B 96을 약 2% 깸
    pivot = float(df["high"].iloc[60:100].max())                 # 가운데 고점 근처
    pts = P.zigzag(df.iloc[:-1].iloc[-140:], C.DB_ZIGZAG)
    c_high = [p for p in pts if p[1] == "H"][-2][2]
    df = _breakout_day(df, c_high)
    x = P.double_bottom(df, 1e5)
    assert x and x["setup"] == "쌍바닥 돌파"
    assert abs(x["pivot"] - c_high) < 1e-6 and x["stop"] < x["pivot"]
    assert pivot >= c_high


def test_double_bottom_rejects_second_low_far_below():
    df = _frame(_w_path(80))                                     # D가 B보다 17% 아래 → W 아님
    pts = P.zigzag(df.iloc[:-1].iloc[-140:], C.DB_ZIGZAG)
    df = _breakout_day(df, [p for p in pts if p[1] == "H"][-2][2])
    assert P.double_bottom(df, 1e5) is None


def test_research_flag_off_by_default():
    assert C.RESEARCH_SETUPS is False
