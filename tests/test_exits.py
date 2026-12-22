import pandas as pd

from screener import exits as X

STRUCT = 95.0   # 구조 손절 → 실제 94.525, 진입 100 이면 1R = 5.475


def _df(path, pre=40):
    """앞 pre개 봉은 98~102 횡보, 신호일 종가 100, 그다음 path (각 원소 = 그날 종가, 시가 = 전날 종가, 고저 ±1)."""
    c = [100 + (2 if j % 10 < 5 else -2) for j in range(pre)] + [100.0] + list(path)
    o = [c[0]] + c[:-1]
    idx = pd.bdate_range("2025-01-01", periods=len(c))
    df = pd.DataFrame({"open": o, "high": [max(a, b) + 1 for a, b in zip(o, c)],
                       "low": [min(a, b) - 1 for a, b in zip(o, c)], "close": c, "volume": 1}, index=idx)
    return df, pre                                   # 신호일 위치 → 진입 = 다음 날 시가 = 100


def test_staircase_main_rides_trend_fix2r_cuts():
    path, x = [], 100.0
    for _ in range(12):                              # 5일 오르고 2일 쉬며 저점을 높임
        for _ in range(5):
            x *= 1.02; path.append(x)
        for _ in range(2):
            x *= 0.99; path.append(x)
    df, i = _df(path + [x] * 5)
    r = X.simulate(X.Prep(df), i, STRUCT)
    assert r["entry"] == 100 and r["fix2r"][3] == "2R"
    assert r["main"][0] > r["fix2r"][0] * 2 and r["main"][2] > 30   # 계단을 끝까지 탐


def test_gap_down_fills_at_open():
    df, i = _df([101, 101] + [80] * 70)
    df.iloc[i + 3, df.columns.get_loc("open")] = 85.0                # 셋째 날 손절가 아래로 갭하락
    r = X.simulate(X.Prep(df), i, STRUCT)
    for k in ("main", "fix2r", "choch"):
        assert r[k][3] == "손절" and abs(r[k][0] - (-15 - X.COST)) < 1e-6


def test_intraday_stop_fills_at_stop():
    df, i = _df([101, 101] + [101] * 70)
    df.iloc[i + 2, df.columns.get_loc("low")] = 90.0
    r = X.simulate(X.Prep(df), i, STRUCT)
    assert r["main"][3] == "손절" and abs(r["main"][0] - ((STRUCT * 0.995 / 100 - 1) * 100 - X.COST)) < 1e-6


def test_half_then_breakeven():
    df, i = _df([102, 106, 110, 104, 100.5] + [100.5] * 70)        # +1.5R(108.2) 찍고 본전까지
    df.iloc[i + 5, df.columns.get_loc("low")] = 99.0
    r = X.simulate(X.Prep(df), i, STRUCT)
    pnl, R, _, why = r["main"]
    assert why in ("본전", "저점 이탈")
    assert abs(pnl - (0.5 * (100 + 1.5 * 5.475 - 100) - X.COST)) < 0.6   # 절반 +1.5R, 나머지 본전 근처
    assert r["fix2r"][3] == "2R"                                   # 고가 111 ≥ 2R 110.95


def test_not_ready_returns_none():
    df, i = _df([101, 102, 103])
    assert X.simulate(X.Prep(df), i, STRUCT) is None


def test_cancel_when_open_below_stop():
    df, i = _df([90] * 70)
    df.iloc[i + 1, df.columns.get_loc("open")] = 90.0
    assert X.simulate(X.Prep(df), i, STRUCT)["cancel"]
