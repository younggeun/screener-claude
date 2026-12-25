import numpy as np

from tools.cand_wide import flags


def make(dip, end):
    c = np.r_[np.full(260, 100.), np.linspace(101, 150, 25), np.linspace(148, dip, 10), np.linspace(dip + 1, end, 5)]
    v = np.r_[np.full(260, 100.), np.full(25, 300.), np.full(15, 120.)]
    return c * 1.002, c * .998, c, v


def test_on_only_when_held():
    assert flags(*make(130, 140))["on"].iloc[-1]
    assert not flags(*make(110, 140))["on"].iloc[-1]          # 오른 폭의 60% 넘게 토함
    assert not flags(*make(125, 126))["on"].iloc[-1]          # 고점에서 15% 넘게 떨어져 있음
    x = make(130, 140)
    assert not flags(*x[:3], np.full(300, 100.))["on"].any()  # 거래량이 안 붙음


def test_no_future():
    x = make(130, 140)
    a, b = flags(*x), flags(*(q[:290] for q in x))
    assert a.iloc[:290].equals(b)
