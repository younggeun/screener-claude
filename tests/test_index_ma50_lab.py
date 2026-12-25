import numpy as np
import pandas as pd

from tools import index_ma50_lab as L


def test_above50_uses_only_past():
    d = pd.DataFrame({"close": [100.] * 50 + [101., 90.]}, index=pd.bdate_range("2020-01-01", periods=52))
    up = L.above50({"KOSPI": d})
    k = [i.strftime("%Y-%m-%d") for i in d.index]
    assert (k[48], "KOSPI") not in up
    assert [up[(x, "KOSPI")] for x in k[49:]] == [False, True, False]


def test_measure_and_drawdown():
    assert L.drawdown(np.array([1., -2., -1., 5.])) == -3
    date = np.array([f"20{y}-{m:02d}-01" for y in range(16, 22) for m in range(1, 13)])
    on = np.arange(len(date)) % 2 == 0
    R = np.where(on, .5, -.5)
    r = L.measure(R, on, np.ones(len(R)), date, "2019-06-05")
    assert r["on"]["all"] == .5 and r["off"]["all"] == -.5 and r["equal"]["all"] == 0
    assert r["ways"]["절반"]["all"] == .167 and r["ways"]["쉬기"]["all"] == .5 and r["ways"]["쉬기"]["ok"] == "OOOOO"
    assert L.measure(-R, on, np.ones(len(R)), date, "2019-06-05")["ways"]["쉬기"]["ok"] == "XXXXX"
