"""추세 안 눌림 측정: 신호 정의와 단타 청산이 문서(research/trend-pullback-2026-12)대로인지."""
import numpy as np
import pandas as pd

from screener.exits import Prep
from tools import trend_lab as T


def _p(closes, lows=None, highs=None, opens=None):
    c = [100.0] * 30 + [float(x) for x in closes]
    df = pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=pd.bdate_range("2026-01-01", periods=len(c)))
    for col, d in (("low", lows), ("high", highs), ("open", opens)):
        for k, v in (d or {}).items():
            df.iloc[30 + k, df.columns.get_loc(col)] = float(v)
    return Prep(df)


def _sig(P, bos):
    s, c = T.signals(P, bos)
    return {w: [x["i"] - 30 for x in s if x["way"] == w] for w in "ABC"}, [x - 30 for x in c], s


def test_pullback_confirm_and_control():
    # 0일 돌파(돌파선 101) → 고점 2일 → 4일에 10일선 근처 → 5일 전날 고가 넘음
    P = _p([105, 108, 112, 110, 106, 111, 115], lows={4: 103})
    w, ctrl, s = _sig(P, [(30, 101.0)])
    a = [x for x in s if x["way"] == "A"][0]
    assert w["A"] == [4] and a["low"] == 103 and a["pk"] == 32
    assert w["B"] == [5] and [x for x in s if x["way"] == "B"][0]["low"] == 103
    assert ctrl == [2, 3, 5, 6] and w["C"] == []


def test_reclaim_after_ma10_break_needs_pivot_held():
    up = [105, 108, 111, 112, 113, 114, 115, 116, 109, 108, 114]
    w, _, s = _sig(_p(up), [(30, 101.0)])
    assert w["C"] == [10] and [x for x in s if x["way"] == "C"][0]["low"] == 108
    w, _, _ = _sig(_p(up), [(30, 108.5)])                  # 회복 전에 종가가 돌파선 아래
    assert w["C"] == []


def test_nothing_after_pivot_lost_or_window():
    w, ctrl, _ = _sig(_p([105, 108, 100, 112, 115]), [(30, 101.0)])
    assert w == {"A": [], "B": [], "C": []} and ctrl == []
    P = _p([105 + k for k in range(40)])
    _, ctrl, _ = _sig(P, [(30, 101.0)])
    assert max(ctrl) == 20


def test_no_lookahead():
    c = list(105 + np.cumsum(np.random.default_rng(3).normal(.3, 2, 40)))
    full = T.signals(_p(c), [(30, 95.0)])[0]
    for cut in range(3, 40):
        part = T.signals(_p(c[:cut]), [(30, 95.0)])[0]
        assert part == [x for x in full if x["i"] < 30 + cut]


def test_short_exit():
    P = _p([105, 106, 107, 108, 109, 110, 111], opens={1: 100})
    assert T.short(P, 30, 95) == ((110 / 100 - 1) * 100, 5, "5일")
    r = T.short(_p([105, 106, 107], opens={1: 100, 2: 90}, lows={1: 99, 2: 89}), 30, 95)   # 갭하락은 시가
    assert round(r[0], 6) == -10 and r[1:] == (2, "손절")
    assert T.short(_p([105, 106, 107]), 30, 95) is None


def test_matched_uses_same_month_and_bin():
    ctrl = pd.DataFrame({"month": ["2026-01", "2026-01", "2026-02"], "bin": [3, 3, 3], "date": ["2026-01-05", "2026-01-06", "2026-02-02"], "R": [1.0, 3.0, 9.0]})
    g = pd.DataFrame({"date": ["2026-01-09", "2026-03-02"], "risk": [3.4, 3.9]})
    assert list(T.matched(g, ctrl, "2026-01-20")) == [2.0, 9.0]
