import numpy as np
import pandas as pd

from screener import patterns, wide
from screener.indicators import adr_pct, weighted_return
from tools.catch_lab import flows, next_rank, strength


def bars(seed, n=400, up=.002):
    g = np.random.default_rng(seed)
    c = 10000 * np.exp(np.cumsum(g.normal(up, .03, n)))
    return pd.DataFrame({"open": c, "high": c * 1.02, "low": c * .98, "close": c, "volume": g.uniform(1e5, 5e5, n)})


def test_strength_same_as_scan():
    for s in range(6):
        d = bars(s, up=(s - 2) * .001)
        r = strength(*(d[z].to_numpy() for z in ("high", "low", "close")))
        assert r["wr"].iloc[:259].isna().all() and r["wr"].iloc[259:].notna().all()
        for i in (280, 399):
            x = d.iloc[:i + 1].iloc[-300:]
            assert np.isclose(r["wr"][i], weighted_return(x["close"])) and np.isclose(r["adr"][i], adr_pct(x, 20))
            assert r["tt7"][i] + 1 == sum(patterns.trend_template(x, 90))


def test_flows_only_differ_by_volume():
    a, b = flows(*(bars(3, up=.006)[z].to_numpy() for z in ("high", "low", "close", "volume")))
    assert (b | ~a).all() and b.sum() > a.sum() and wide.RUN_VOL == 1.5


def test_next_rank_order_and_cap():
    n = 1000
    d = pd.DataFrame({"wr": np.arange(n) / n, "tt7": 7, "adr": 5., "r21": np.arange(n), "r63": np.arange(n), "r126": np.arange(n), "liq": True}, index=np.arange(n) + 7)
    d.loc[1006, "liq"] = False
    d.loc[1005, "tt7"] = 4
    k = next_rank(d)
    assert len(k) == 50 and 1006 not in k and 1005 not in k and 1004 in k
