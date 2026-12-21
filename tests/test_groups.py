import json

import numpy as np
import pandas as pd

from screener import groups


def _df(trend, n=300, seed=0):
    r = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + trend + r.normal(0, 0.01, n))
    idx = pd.bdate_range("2025-10-01", periods=n)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)


def test_build_ranks_strong_group_first(tmp_path):
    live = {f"U{i}": _df(0.003, seed=i) for i in range(4)} | {f"D{i}": _df(-0.002, seed=10 + i) for i in range(4)} | {"X": _df(0)}
    meta = {k: {"name": k, "market": "KOSPI", "mcap_eok": 100} for k in live}
    m = {"groups": {"1": "강한", "2": "약한", "3": "작은"}, "stocks": {**{f"U{i}": "1" for i in range(4)}, **{f"D{i}": "2" for i in range(4)}, "X": "3"}}
    rs = {k: (90 if k.startswith("U") else 20) for k in live}
    rep = groups.build(m, live, meta, set(live), rs, {"U0": "P"}, {"D0": "오늘 셋업 없음"}, None)
    g = rep["groups"]
    assert [x["name"] for x in g] == ["강한", "약한"]          # 3종목 미만 그룹은 빠짐
    assert g[0]["tier"] == "주도" and g[0]["counts"]["P"] == 1
    s = g[0]["stocks"][0]
    assert len(s["tt_items"]) == 8 and s["tt"] == sum(x[2] for x in s["tt_items"])
    assert g[1]["stocks"][0]["why"] == "" or g[1]["stocks"][0]["why"] == "오늘 셋업 없음"
    groups.write(tmp_path, "2026-12-21", rep)
    assert json.loads((tmp_path / "groups" / "dates.json").read_text()) == ["2026-12-21"]
