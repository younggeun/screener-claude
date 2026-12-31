"""지금까지의 시장 수급: 단위·순서, 쉬는 날 구분, 선물만 못 받았을 때."""
import pytest

from kis import marketnow


class C:
    def __init__(self, bad=(), day="2027-01-04"):
        self.bad, self.day, self.asked = bad, day, []

    def index_now(self, m):
        return {"day": self.day, "close": 5177.8, "prev_close": 5238.44}

    def market_investor_now(self, a, b):
        self.asked.append((a, b))
        if a in self.bad:
            raise RuntimeError("x")
        return {"frgn_ntby_tr_pbmn": "-243094", "orgn_ntby_tr_pbmn": "-928384", "prsn_ntby_tr_pbmn": "1148953"}


def test_snap_units_and_order():
    c = C()
    r = marketnow.snap(c)
    assert r["day"] == "2027-01-04"
    assert r["m"]["KOSPI"]["spot"] == [-2431, -9284, 11490]        # 외국인 · 기관 · 개인, 억원
    assert [n for n, _ in r["m"]["KOSPI"]["fut"]] == ["코스피200 선물", "주식선물 전체"]
    assert c.asked == [("K2I", "F001"), ("999", "S001"), ("KSP", "0001"), ("KQI", "F002"), ("KSQ", "1001")]


def test_missing_future_keeps_spot_but_missing_spot_fails():
    assert marketnow.snap(C(bad=("999",)))["m"]["KOSPI"]["fut"][1] == ["주식선물 전체", None]
    with pytest.raises(RuntimeError):
        marketnow.snap(C(bad=("KSQ",)))
