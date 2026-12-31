import numpy as np

from tools.ipo_high_lab import first, signal

A = lambda *x: np.array(x, float)  # noqa: E731


def test_signal_needs_a_ten_percent_dip_then_a_cross():
    h, c, v = A(100, 95, 92, 101, 120), A(90, 91, 88, 99, 110), A(9, 9, 9, 9, 9)
    assert signal(c, h, c, v, 100, 5, True) == 3                       # 90 = 10% 밑 → 넷째 날 고가가 넘음
    assert signal(c, h, c, v, 100, 5, False) is None
    assert signal(c, h, c, v, 100, 10, True) is None                   # 거래 부족
    assert signal(c, A(100, 101, 1, 1, 1), A(95, 96, 1, 1, 1), v, 100, 5, False) == 1
    assert signal(c, A(100, 101, 96, 88, 102), A(95, 96, 95, 85, 99), v, 100, 5, True) == 4   # 빠지기 전에 넘은 것은 세지 않고 빠진 뒤 것을 셈


def test_first_touch_on_and_after_the_buy_day():
    assert first(A(95), A(111), A(80), A(105), 0, 100) == 1            # 장중에 산 날의 저가는 사기 전일 수 있음
    assert first(A(95), A(111), A(80), A(89), 0, 100) == 0
    assert first(A(100), A(111), A(89), A(105), 0, 100) == 0           # 시가에 샀으면 저가도 봄
    assert first(A(95, 100), A(105, 111), A(94, 89), A(100, 100), 0, 100) == 0
    assert np.isnan(first(A(95), A(105), A(94), A(100), 0, 100))
