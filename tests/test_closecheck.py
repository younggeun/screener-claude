import pandas as pd
import pytest

from screener import closecheck as K

S = pd.Timestamp("2026-12-23")


class Fake:
    def __init__(self, after, tail="15:30"):
        self.after, self.t, self.tail = after, 0, tail     # after: 몇 번째 확인부터 확정 종가인지

    def daily(self, code, count):
        if code == K.CODES[0]:
            self.t += 1
        return pd.DataFrame({"close": [90.0, 100.0 if self.t > self.after else 107.0]}, index=[S - pd.Timedelta(days=1), S])

    def minute_day(self, code, day, pages=1):
        return pd.DataFrame({"close": [99.0, 100.0]}, index=pd.to_datetime([f"{day} 15:20", f"{day} {self.tail}"]))


def test_waits_until_daily_close_equals_1530():
    naps = []
    assert K.wait_final(Fake(0), S, naps.append) == {"ok": True, "n": 10, "waited_min": 0} and naps == []
    assert K.wait_final(Fake(2), S, naps.append)["waited_min"] == 10 and naps == [300, 300]


def test_gives_up_so_backup_run_can_retry():
    with pytest.raises(K.NotFinal):
        K.wait_final(Fake(99), S, lambda s: None)


def test_missing_data_is_marked_unverified_not_blocked():
    assert K.wait_final(Fake(0, "15:19"), S, lambda s: None) == {"ok": False, "n": 0, "waited_min": 0}
