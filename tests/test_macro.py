"""매크로 일정: 한국 날짜로 바꾸기, 정해진 금리 결정일 채우기, 만기일 셈."""
import datetime as dt

from kis.macro import expiry, macro

D = dt.date.fromisoformat


def ev(c, title, date, **x):
    return {"country": c, "title": title, "date": date, "unit": "%", **x}


def test_macro():
    asked = []

    def ask(a, b):
        asked.append((a, b))
        return [ev("US", "Interest Rate", "2027-01-27T19:00:00.000Z", previous=3.5),
                ev("US", "Non Farm Payrolls", "2027-01-08T13:30:00.000Z", unit=None, scale="K", previous=-6, previousRaw=-6000, forecast=67, forecastRaw=67000),
                ev("US", "Inflation Rate YoY", "2027-01-13T13:30:00.000Z", actual=0, forecast=3.6), ev("US", "MBA 30-Year Mortgage Rate", "2027-01-06T12:00:00.000Z"),
                ev("KR", "Inflation Rate YoY", "2026-12-30T23:00:00.000Z", actual=2.9), ev("KR", "Exports YoY", "2027-05-01T00:00:00.000Z")]
    m = macro(D("2026-12-31"), D("2027-03-31"), [], ask)
    assert asked == [(D("2026-12-30"), D("2027-04-01"))]
    assert m == [["2026-12-31", "08:00", "", "한국 소비자물가 (전년 대비)", "2.9%", "", ""],
                 ["2027-01-08", "22:30", "미 고용", "미국 새 일자리 (고용보고서)", "", "6.7만 명", "-0.6만 명"],
                 ["2027-01-13", "22:30", "미 물가", "미국 소비자물가 CPI (전년 대비)", "0%", "3.6%", ""],
                 ["2027-01-14", "", "만기", "옵션 만기", "", "", ""], ["2027-01-14", "", "금통위", "한국 금리 결정 (금통위)", "", "", ""],
                 ["2027-01-28", "04:00", "FOMC", "미국 금리 결정 (FOMC)", "", "", "3.5%"],            # 미국 새벽 → 한국 다음 날, 정해진 날과 겹치지 않음
                 ["2027-02-11", "", "만기", "옵션 만기", "", "", ""], ["2027-02-25", "", "금통위", "한국 금리 결정 (금통위)", "", "", ""],
                 ["2027-03-11", "", "동시만기", "선물·옵션 동시 만기", "", "", ""], ["2027-03-18", "", "FOMC", "미국 금리 결정 (FOMC)", "", "", ""]]


def test_expiry_moves_before_holiday():
    assert [x[0] for x in expiry(D("2026-12-01"), D("2027-01-31"), {"2026-12-10", "2026-12-09"})] == ["2026-12-08", "2027-01-14"]
