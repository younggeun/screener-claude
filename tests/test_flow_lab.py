import numpy as np

from tools import flow_lab as F


def rows(n=20, first="20200102"):
    return [{"bizdate": first if i == 0 else "20191201", "foreignerPureBuyQuant": "+1,000" if i < 5 else "-100", "organPureBuyQuant": "-500",
             "accumulatedTradingVolume": "10,000"} for i in range(n)]


def test_parse():
    r = F.parse(rows(), "2020-01-02")
    assert r == {"f20": 3500.0, "o20": -10000.0, "share5": .05}
    assert F.parse(rows(19), "2020-01-02") is None
    assert F.parse(rows(first="20200103"), "2020-01-02") is None      # 신호일 다음 날 값이 섞이면 쓰지 않음


def test_compare_and_judge():
    date = np.array([f"20{y}-{m:02d}-{d:02d}" for y in range(16, 22) for m in range(1, 13) for d in range(1, 9)])
    on = np.arange(len(date)) % 2 == 0
    R = np.where(on, .5, -.3)
    c = F.compare(R, np.full(len(R), 5.), date, on, "2019-06-05")
    assert c["gap"] == .8 and c["p_gap"] == 1
    assert F.judge(c, c) == {"ok": "OOOOOOOO", "pass": True, "score_useful": True}
    d = F.compare(R - .6, np.full(len(R), 5.), date, on, "2019-06-05")       # 둘 다 손실이지만 붙은 쪽이 덜 잃음
    assert F.judge(d, d) == {"ok": "OXXXXXOX", "pass": False, "score_useful": True}
