import numpy as np
import pandas as pd

from screener.exits import Prep
from tools import dryup_lab as D


def frame(c, v):
    c = np.array(c, float)
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": np.array(v, float)},
                        index=pd.bdate_range("2026-01-05", periods=len(c)))


def case():
    c = [100 + i * .5 for i in range(70)] + [135, 135, 134.5, 134, 133.5, 133, 133, 136, 137, 137.5]
    v = [1000] * 70 + [300] * 7 + [2000, 900, 900]
    return frame(c, v)


def test_dry_then_surge():
    df = case()
    P, v = Prep(df), df["volume"].to_numpy()
    dry, _ = D.volumes(v)
    assert np.flatnonzero(dry).tolist() == [73, 74, 75, 76]
    sig, ctrl = D.signals(P, v, [(60, len(df))])
    got = {s["way"]: s for s in sig}
    assert got["가"]["i"] == 77 and got["나"]["i"] == 77          # 종가 136 > 마른 구간 최고가 135
    assert got["가"]["low"] == 132 and got["가"]["age"] == 17     # 73일부터 신호일까지 최저가
    assert "다" not in got
    assert ctrl and max(ctrl) == 70                       # 70일(135)까지 오름, 그 뒤엔 마른 날이 섞임


def test_quiet_buy_needs_dry_day_and_prior_high():
    df = case()
    df.iloc[76, df.columns.get_loc("close")] = 134.6             # 전날 고가 134 를 넘음, 아직 마른 날
    sig, _ = D.signals(Prep(df), df["volume"].to_numpy(), [(60, len(df))])
    assert [s["i"] for s in sig if s["way"] == "다"] == [76]


def test_no_signal_after_trend_end_or_dry_before_start():
    df = case()
    P, v = Prep(df), df["volume"].to_numpy()
    assert D.signals(P, v, [(60, 77)])[0] == []
    assert D.signals(P, v, [(76, len(df))])[0] == []              # 마른 날이 모두 시작 전(시작일 포함)


def test_halt_is_not_dry_and_no_lookahead():
    df = case()
    v = df["volume"].to_numpy().copy()
    full = D.signals(Prep(df), v, [(60, len(df))])[0]
    cut = D.signals(Prep(df.iloc[:78]), v[:78], [(60, 78)])[0]
    assert [(s["way"], s["i"], s["low"]) for s in cut] == [(s["way"], s["i"], s["low"]) for s in full if s["i"] < 78]
    v[72] = 0
    assert not D.volumes(v)[0][:77].any()
