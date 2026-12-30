import json

import pandas as pd

from screener import ipo

D = "2026-12-29"


def df(closes, vol=1e6, highs=None, end=D):
    c = pd.Series(closes, dtype=float)
    return pd.DataFrame({"open": c.values, "high": highs or (c * 1.05).tolist(), "low": (c * .95).values, "close": c.values, "volume": vol},
                        index=pd.bdate_range(end=end, periods=len(c)))


def test_groups_order_and_filters(tmp_path):
    live = {"A": df([10000, 9000, 12000]),                    # 첫날 고가 10,500 위
            "B": df([10000, 8000, 10400]), "C": df([10000, 8000, 9000]),
            "D": df([20000]),                                 # 상장 첫날
            "E": df([10000, 12000], vol=1e3),                 # 거래가 적음
            "F": df([10000] * 61), "G": df([10000, 12000], end="2026-12-28"), "H": df([10000, 12000])}
    meta = {k: {"name": k + "사", "market": "KOSDAQ"} for k in live}
    rows, bars = ipo.build(live, meta, D, {"A": "기계"}, set("ABCDEFG") | {"없음"})      # H 는 새로 상장한 종목이 아님
    assert [(x["code"], x["st"]) for x in rows] == [("A", "첫날 고가 돌파"), ("D", "버티는 중"), ("B", "버티는 중"), ("C", "나머지")]
    a, d = rows[0], rows[1]
    assert (a["days"], a["h1"], a["c1"], a["hi"], a["close"], a["change_pct"], a["group"]) == (3, 10500, 10000, 12600, 12000, 33.3, "기계")
    assert d["days"] == 1 and d["change_pct"] is None
    assert bars["A"][0] == [10000, 10500, 9500, 10000] and set(bars) == set("ABCD")
    ipo.write(tmp_path, D, rows, bars)
    assert json.loads((tmp_path / "ipo" / f"{D}.json").read_text())["rows"][0]["code"] == "A"
    assert json.loads((tmp_path / "snap" / "ipo.json").read_text())["date"] == D
