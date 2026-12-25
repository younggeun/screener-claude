from tools.past_fill import bare, fill_levels


def test_fill():
    v = lambda t, **k: {"name": "가", "tier": t} | k
    doc = {"date": "d", "stocks": {"a": v("픽"), "b": v("이어지는 픽"), "c": v("이어지는 픽"), "e": v("이어지는 픽", flow={"top": 1})}}
    s = fill_levels(doc, {"a": {}, "b": {}, "z": {}}, lambda n, x: v("지난 픽", rank=n))["stocks"]
    assert {c: x["tier"] for c, x in s.items()} == {"a": "픽", "b": "지난 픽", "e": "흐름", "z": "지난 픽"} and doc["stocks"]["b"]["tier"] == "이어지는 픽"
    r = {"picks": [1], "wide": [{"code": "a"}], "strong": [], "thin": []}
    assert bare(r) == bare(r | {"past": [1], "wide": [{"code": "a", "mcap_eok": 5}]}) != bare(r | {"picks": [2]})
