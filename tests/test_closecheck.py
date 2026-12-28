import pandas as pd

from screener import closecheck as K

S = pd.Timestamp("2026-12-23")


class Fake:
    def __init__(self, daily=100.0, tail="15:30", last=S):
        self.d, self.tail, self.last = daily, tail, last

    def daily(self, code, count):
        return pd.DataFrame({"close": [90.0, self.d]}, index=[self.last - pd.Timedelta(days=1), self.last])

    def minute_day(self, code, day, pages=1):
        return pd.DataFrame({"close": [99.0, 100.0]}, index=pd.to_datetime([f"{day} 15:20", f"{day} {self.tail}"]))


def test_same_and_after_market_close():
    assert K.compare(Fake(), S) == (10, [])
    n, bad = K.compare(Fake(107.0), S)
    assert n == 10 and len(bad) == 10 and bad[0] == "005930 107 / 15:30 100"


def test_missing_data_is_not_counted():
    assert K.compare(Fake(107.0, "15:19"), S) == (0, [])                             # 15:30 분봉 없음
    assert K.compare(Fake(107.0, last=S - pd.Timedelta(days=1)), S) == (0, [])      # 오늘 일봉 없음


def test_against_only_checks_given_codes():
    assert K.against(Fake(), S.date(), {"005930": 100.0, "000660": 101.0, "999999": 1.0})[0] == 2
