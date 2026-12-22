import json

import numpy as np
import pandas as pd

from screener import groups


def _df(trend, n=300, seed=0):
    r = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + trend + r.normal(0, 0.01, n))
    idx = pd.bdate_range("2025-10-01", periods=n)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e8}, index=idx)


def test_build_ranks_strong_group_first(tmp_path):
    live = {f"U{i}": _df(0.003, seed=i) for i in range(5)} | {f"D{i}": _df(-0.002, seed=10 + i) for i in range(5)} | {"X": _df(0)}
    meta = {k: {"name": k, "market": "KOSPI", "mcap_eok": 100} for k in live}
    m = {"groups": {"1": "강한", "2": "약한", "3": "작은"}, "stocks": {**{f"U{i}": "1" for i in range(5)}, **{f"D{i}": "2" for i in range(5)}, "X": "3"}}
    rs = {k: (90 if k.startswith("U") else 20) for k in live}
    rep = groups.build(m, live, meta, rs, {"U0": "P"}, {"D0": "오늘 셋업 없음"}, None)
    g = rep["groups"]
    assert [x["name"] for x in g] == ["강한", "약한"]          # 3종목 미만 그룹은 빠짐
    assert g[0]["tier"] == "주도" and g[0]["counts"]["P"] == 1
    s = g[0]["stocks"][0]
    assert len(s["tt_items"]) == 8 and s["tt"] == sum(x[2] for x in s["tt_items"])
    assert g[1]["stocks"][0]["why"] == "" or g[1]["stocks"][0]["why"] == "오늘 셋업 없음"
    groups.write(tmp_path, "2026-12-21", rep)
    assert json.loads((tmp_path / "groups" / "dates.json").read_text()) == ["2026-12-21"]


def test_write_detail(tmp_path):
    import json
    import numpy as np
    import pandas as pd
    from screener import groups
    n = 300
    idx = pd.bdate_range("2025-01-01", periods=n)
    c = pd.Series(np.linspace(1000, 2000, n), index=idx)
    d = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e5}, index=idx)
    groups.write_detail(tmp_path, {"000001": d, "000002": d.iloc[:30]}, {"000001": 88}, "2026-01-01")
    j = json.loads((tmp_path / "snap" / "detail.json").read_text())
    row = dict(zip(j["k"], j["c"]["000001"]))
    assert row["close"] == 2000 and row["rs"] == 88 and row["ma200"] < row["ma50"] < row["close"]
    assert row["hi52"] == 2020 and row["stage"] in (1, 2, 3, 4)


def test_write_charts(tmp_path):
    import json
    import numpy as np
    import pandas as pd
    from screener import groups
    idx = pd.bdate_range("2025-01-01", periods=300)
    c = pd.Series(np.linspace(1000, 2000, 300), index=idx)
    d = pd.DataFrame({"open": c, "high": c + 5, "low": c - 5, "close": c, "volume": 1e5}, index=idx)
    assert groups.write_charts(tmp_path / "charts", {"000001": d}) == 1
    j = json.loads((tmp_path / "charts" / "000001.json").read_text())
    assert len(j["d"]) == 120 and j["d"][-1] == idx[-1].strftime("%Y-%m-%d") and j["c"][-1] == 2000 and j["ma50"][-1] is not None
