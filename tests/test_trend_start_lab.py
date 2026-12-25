import numpy as np
import pandas as pd

from screener import breakouts as B
from tools import trend_start_lab as T


def _r(date, **k):
    return dict.fromkeys(B.F_COLS, "") | {"date": date, "code": "a", "setup": "플래그 돌파", "pivot": "101", "close": "105", "vol_x": "2"} | k


def test_one_trade_per_trend_and_exit_next_open():
    c = [100.0] * 60 + [105, 110, 130, 128, 120, 90, 95]
    d = pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1.0}, index=pd.bdate_range("2024-01-01", periods=len(c)))
    D = [x.strftime("%Y-%m-%d") for x in d.index]
    x, = T.trades([_r(D[60], why="52주 고점 대비 -40%"), _r(D[62])], d)
    assert x["why"] == "52주 고점" and x["end"] == D[65]
    assert round(x["top"], 2) == round((130 / 110 - 1) * 100, 2) and round(x["ret"], 2) == round((95 / 110 - 1) * 100 - T.COST, 2)


def test_rank_uses_only_past_to_learn():
    g = np.random.default_rng(1)
    n = 3000
    rs = g.uniform(1, 99, n)
    big = g.uniform(0, 1, n) < rs / 150
    t = pd.DataFrame({k: 0.0 for k in T.FEATS}, index=range(n))
    t["rs"], t["top"], t["ret"] = rs, np.where(big, 30, 5), np.where(big, 15.0, -6.0)
    t["date"] = pd.date_range("2023-01-02", periods=n, freq="10h").strftime("%Y-%m-%d")
    t["end"] = t["date"]
    r = T.rank_test(t)
    assert r["pass"] and r["fifths"][4]["big20"] > r["fifths"][0]["big20"]
    u = t.copy(); u.loc[u["date"] >= T.MID, "top"] = 0       # 뒤 2년 결과를 바꿔도 모델은 같다
    assert T.rank_test(u)["model"] == r["model"]
