import numpy as np

from tools.rebirth_lab import events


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
