from tools.flow_fill2 import fill, same


def test_only_removed_tier_and_flow_change():
    v = lambda t, **k: {"name": "가", "tier": t, "rank": 1, "why": "x", "close": 100, "lines": []} | k
    old = {"version": 1, "date": "2026-12-24", "stocks": {"a": v("픽"), "b": v("이어지는 추세", trend={"base": 1}), "c": v("이어지는 추세"), "d": v("흐름", flow={"top": 1}), "e": v("다음 순위", flow={"top": 1})}}
    x = lambda c: {"code": c, "st": "지지 중", "top": 120, "sup": None, "why": "", "wall": 150, "new": False}
    new, inn, gone = fill(old, {"wide": [x("b"), x("f")], "strong": [x("e")]}, lambda n, y: v("흐름", rank=n))
    s = new["stocks"]
    assert inn == ["f"] and gone == ["c", "d"] and same(old, new)
    assert s["b"]["tier"] == "흐름" and s["b"]["trend"] == {"base": 1} and s["f"]["rank"] == 2 and "flow" not in s["a"]
    assert s["e"]["flow"] == {"state": "강한 종목", "top": 120, "new": False, "year": 150} and old["stocks"]["b"]["tier"] == "이어지는 추세"
    s["a"]["close"] = 101
    assert not same(old, new)
