import numpy as np
import pandas as pd

from screener.exits import Prep
from tools import low_pivot_lab as L


def frame(c, v=1000.):
    c = np.array(c, float)
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": np.full(len(c), v)},
                        index=pd.bdate_range("2019-01-01", periods=len(c)))


def case():
    #   전고점 200 → 150 까지 하락 → 170 까지 반등(작은 고점) → 쉬고 → 다시 넘음
    c = [180.] * 200 + [200.] + list(np.linspace(198, 150, 60)) + list(np.linspace(151, 170, 20)) + [168, 167, 167, 168, 172, 175, 178, 170, 165]
    return frame(c)


def test_signal_day_pivot_and_stop():
    df = case()
    sig, _ = L.signals(df, 0)
    assert len(sig) == 1
    s = sig[0]
    assert s["i"] == 285 and s["top"] == 201 and not s["vol"]          # 피벗 171, 종가 172
    assert s["low"] == 166
    assert L.signals(df.iloc[:286], 0)[0] == sig                       # 앞날을 보지 않음
    assert L.signals(df, 1e12) == ([], [])


def test_volume_and_near_top_excluded():
    df = case()
    df.iloc[285, 4] = 1500
    assert L.signals(df, 0)[0][0]["vol"]
    df.iloc[230, 1] = 175                                               # 전고점이 더 낮으면 5% 안이라 제외
    df["high"] = df["high"].clip(upper=180)
    df["close"] = df["close"].clip(upper=179)
    assert L.signals(df, 0)[0] == []


def test_short_exit_order():
    df = case()
    P, ma5 = Prep(df), df["close"].rolling(5).mean().to_numpy()
    e = P.o[286]
    assert L.short(P, ma5, 285, 160, 178)[1:] == (2, "전고점")          # 287일 고가 179
    assert L.short(P, ma5, 285, 160, 300) == ((165 / e - 1) * 100, 4, "5일선 이탈")   # 288일 종가 170 < 172.6 → 다음 날 시가
    assert L.short(P, ma5, 285, e - 1, 300)[1:] == (1, "손절")
