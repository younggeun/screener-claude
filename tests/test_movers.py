import pandas as pd

from screener import movers as M

D = "2026-12-24"


def bars(last, n=300, vol=1e5, prev=10000.):
    """평평한 일봉 n개 + 마지막 날 (고, 저, 종, 거래량)."""
    h, lo, c, v = last
    i = pd.bdate_range(end=D, periods=n)
    d = pd.DataFrame({"open": prev, "high": prev * 1.02, "low": prev * .98, "close": prev, "volume": vol}, index=i)
    d.iloc[-1] = [prev, h, lo, c, v]
    return d


def build(**live):
    return M.build(live, {k: {"name": k, "mcap_eok": 500} for k in live}, D, {"A": "반도체"})


def codes(m, k):
    return [r[0] for r in m[k]]


def test_up_and_value_floor():
    m = build(A=bars((11100, 9900, 11000, 2e5)), B=bars((11000, 9900, 10990, 2e5)), C=bars((12100, 9900, 12000, 5e4)))
    assert codes(m, "up") == ["A"]                    # B 는 9.9%, C 는 거래대금 6억
    assert m["up"][0] == ["A", "A", "반도체", 11000, 10.0, 22.0, 2.2, 500]


def test_value_surge_rise_only_and_floor():
    m = build(A=bars((10100, 9900, 10050, 6e5)), B=bars((10100, 9000, 9500, 9e5)), C=bars((10100, 9900, 10050, 2.9e5)),
              E=bars((10100, 9900, 10050, 4e5)))
    assert codes(m, "val") == ["B", "A"] and m["n"]["val"] == 2 and m["n"]["rise"] == 1    # E 는 4배지만 50억 미만


def test_new_high_low_strict_and_one_year():
    m = build(A=bars((10201, 9900, 10000, 2e5)), B=bars((10200, 9900, 10000, 2e5)), C=bars((10100, 9799, 10000, 2e5)),
              E=bars((10201, 9799, 10000, 2e5), n=251))
    assert codes(m, "high") == ["A"] and codes(m, "low") == ["C"]


def test_new_low_keeps_quiet_stock():
    m = build(A=bars((10100, 9799, 10000, 2e4)), B=bars((10100, 9799, 10000, 9e3)))
    assert codes(m, "low") == ["A"]                    # 2억은 남고 0.9억은 빠짐
    assert m["n"]["low"] == 1 and m["n"]["low_all"] == 2 and m["n"]["high_all"] == 0


def test_prev_day_totals():
    a = bars((10100, 9799, 10000, 2e5))
    a.iloc[-2, 2] = 9790                              # 전날 신저가 → 오늘 9799 는 신저가가 아님
    m = build(A=a, B=bars((10201, 9900, 10000, 2e5)))
    assert {k: m["n"][k] for k in ("high_all", "high_prev", "low_all", "low_prev")} == {"high_all": 1, "high_prev": 0, "low_all": 0, "low_prev": 1}


def test_halt_zero_low_ignored_and_no_trade_today():
    a = bars((10100, 9799, 10000, 2e5))
    a.iloc[-50, 2] = 0
    old = bars((12100, 9900, 12000, 9e5))
    old.index = old.index - pd.Timedelta(days=1)
    m = build(A=a, B=bars((12100, 9900, 12000, 0)), C=old)
    assert codes(m, "low") == ["A"] and m["n"]["up"] == 0


def test_tops():
    live = {f"{i:03d}": bars((12000 + i, 9900, 12000 + i, 9e5 + i)) for i in range(30)}
    m = M.build(live, {k: {"name": k, "mcap_eok": int(k) if k != "007" else None} for k in live}, D, {})
    assert (len(m["up"]), len(m["val"]), len(m["high"]), m["n"]["high"]) == (20, 20, 10, 30)
    assert codes(m, "high")[:2] == ["029", "028"]                            # 시총 큰 순
    assert codes(m, "val")[0] == "029"


def test_up_by_change_then_mcap():
    live = {"A": bars((12000, 9900, 12000, 9e5)), "B": bars((12001, 9900, 12001, 9e5)), "C": bars((13000, 9900, 13000, 9e5)), "E": bars((12000, 9900, 12000, 9e5))}
    m = M.build(live, {k: {"name": k, "mcap_eok": v} for k, v in {"A": 900, "B": 100, "C": 10, "E": None}.items()}, D, {})
    assert codes(m, "up") == ["C", "A", "B", "E"]     # 화면에 같은 20.0% 면 시총 큰 순, 시총을 모르면 뒤
