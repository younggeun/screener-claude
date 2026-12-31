"""매크로 일정: 한국 날짜·시각으로 바꾸기, 날짜표가 맞게 적혔는지, 만기일 셈."""
import datetime as dt

from kis.macro import TABLE, YEAR, expiry, macro

D = dt.date.fromisoformat


def test_macro():
    m = macro(D("2027-01-08"), D("2027-01-28"), [])
    assert m == [["2027-01-08", "22:30", "미 고용", "미국 고용보고서"], ["2027-01-13", "22:30", "미 물가", "미국 소비자물가 (CPI)"],
                 ["2027-01-14", "", "만기", "옵션 만기"], ["2027-01-14", "", "금통위", "한국 금리 결정 (금통위)"], ["2027-01-14", "22:30", "", "미국 생산자물가 (PPI)"],
                 ["2027-01-15", "22:30", "", "미국 소매판매"], ["2027-01-21", "08:00", "", "한국 GDP 속보"],
                 ["2027-01-28", "04:00", "FOMC", "미국 금리 결정 (FOMC)"], ["2027-01-28", "22:30", "", "미국 GDP 속보"], ["2027-01-28", "22:30", "미 PCE", "미국 PCE 물가"]]
    s = {(r[0], r[1]) for r in macro(D("2027-03-15"), D("2027-04-30"), [])}                    # 미국 서머타임이면 한 시간 이르다
    assert {("2027-03-18", "03:00"), ("2027-04-13", "21:30"), ("2027-04-09", "")} <= s


def test_table_is_weekdays_in_order():
    for short, name, _, _, days in TABLE:
        L = [dt.date(YEAR, *map(int, x.split("/"))) for x in days.split()]
        assert L == sorted(set(L)) and all(d.weekday() < 5 for d in L), name
        if short in ("미 물가", "미 고용", "미 PCE"):
            assert [d.month for d in L] == list(range(1, 13)), name


def test_expiry_moves_before_holiday():
    assert [x[0] for x in expiry(D("2026-12-01"), D("2027-01-31"), {"2026-12-10", "2026-12-09"})] == ["2026-12-08", "2027-01-14"]
