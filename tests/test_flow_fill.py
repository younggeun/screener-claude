import json
from pathlib import Path

import pandas as pd

from tools.flow_fill import fill, same


def test_only_flow_added():
    old = json.loads(Path("research/chart/levels-sample.json").read_text())
    x = lambda c, **k: {"code": c, "name": c, "market": "KOSDAQ", "st": "지지 중", "top": 120, "sup": 95, "why": "매물대", "close": 100, "new": True} | k
    df = pd.DataFrame({k: [100.] * 60 for k in ("open", "high", "low", "close", "volume")}, index=pd.bdate_range(end="2026-12-24", periods=60))
    new = fill(old, [x("053800"), x("999999", sup=None)], {"999999": df})
    assert same(old, new) and new["stocks"]["053800"]["tier"] == old["stocks"]["053800"]["tier"]
    assert new["stocks"]["999999"]["tier"] == "흐름" and new["stocks"]["999999"]["flow"] == {"state": "지지 중", "top": 120, "new": True}
    new["stocks"]["053800"]["close"] += 1
    assert not same(old, new)
