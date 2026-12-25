import numpy as np

from tools.flow_lab import entry, first


def test_entry_and_cancel():
    c = np.array([99., 98, 97, 101, 102])
    h, m = c + 2, np.full(5, 90.)
    x = {"kind": "A", "i": 0, "top": 100., "sup": 95.}
    assert entry(c, h, c, m, x) == (3, 3)
    h2 = h.copy()
    h2[1] = 100.5                                          # 장중에 먼저 뚫고 밀림 → 그때 삼
    assert entry(c, h2, c, m, x) == (1, 3)
    c2 = c.copy()
    c2[2] = 92                                             # 지지를 2% 넘게 깸 → 취소
    assert entry(c2, h, c2, m, x) == (None, None)
    assert entry(c, h, c, np.full(5, 97.5), x | {"kind": "B"}) == (None, None)


def test_first():
    c, h, lo = np.array([100., 101, 112, 80]), np.array([130., 103, 113, 90]), np.array([80., 99, 100, 70])
    assert first(100., h, lo, c, 0) == 1 and first(100., h, lo, c, 0, True) == 0
    assert first(100., h, np.array([80., 89, 100, 70]), c, 0) == 0
    assert np.isnan(first(100., h[:2], lo[:2], c[:2], 0))
