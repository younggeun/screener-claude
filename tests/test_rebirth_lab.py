import numpy as np
import pandas as pd

from screener.rebirth import build, events


def make(tail, vol):
    down, flat = np.linspace(20000, 8000, 100), np.full(100, 8000.)
    c = np.r_[np.full(210, 20000.), down, flat, tail]
    v = np.r_[np.full(410, 1e5), vol]
    return c * 1.01, c * .99, c, v


def run(tail, vol):
    h, lo, c, v = make(np.array(tail, float), np.array(vol, float))
    return [(i - 410, g, round(f, 2), round(r, 2)) for i, g, f, r, _ in events(h, lo, c, v, np.zeros(len(c), bool))]


def test_burst_then_hold_then_new_high():
    tail = [10000] + [9950] * 11 + [10100, 10200]
    assert run(tail, [1e6] + [1e5] * 13) == [(0, "터짐", .61, .26), (10, "버팀", .61, .26), (12, "다시 감", .61, .28)]


def test_broken_burst_ends_and_needs_a_new_burst():
    tail = [10000, 9800] + [9700] * 9 + [10200]
    assert [g for _, g, *_ in run(tail, [1e6] + [1e5] * 11)] == ["터짐"]


def test_no_burst_without_volume_or_after_a_small_fall():
    assert run([10000] * 12, [1e5] * 12) == []


def test_list_shows_only_unbroken_ones_and_counts_the_same_sector():
    day = pd.bdate_range(end="2026-12-30", periods=424)
    def bars(tail):
        h, lo, c, v = make(np.array(tail, float), np.array([1e6] + [1e5] * 13))
        return pd.DataFrame({"open": c, "high": h, "low": lo, "close": c, "volume": v}, day)
    up, broke = [10000] + [9950] * 11 + [10100, 10200], [10000] + [9950] * 11 + [10100, 9000]
    live = {"A": bars(up), "B": bars(broke)}
    meta = {k: {"name": k, "market": "KOSDAQ"} for k in live}
    rows, b = build(live, meta, "2026-12-30", {"A": "창업투자", "B": "창업투자"})
    assert [(x["code"], x["cut"], x["new"], x["mates"]) for x in rows] == [("A", 9900, False, 0)] and list(b) == ["A"]
    x = rows[0]
    assert (x["burst"], x["again"], x["low"]) == (f"{day[-14]:%Y-%m-%d}", f"{day[-2]:%Y-%m-%d}", 7920)
    live["B"] = bars(up).tail(300)                           # 스캔의 일봉은 300개
    assert [x["code"] for x in build(live, meta, "2026-12-30", {})[0]] == ["A", "B"]
