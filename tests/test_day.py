from datetime import date, datetime

from screener.day import KST, label, scan_day, wait_seconds


def at(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=KST)


def test_after_close_is_today():
    assert scan_day(at(2026, 12, 18, 16, 45)) == date(2026, 12, 18)
    assert scan_day(at(2026, 12, 18, 23, 59)) == date(2026, 12, 18)


def test_late_run_after_midnight_is_previous_weekday():
    assert scan_day(at(2026, 12, 18, 0, 49)) == date(2026, 12, 17)   # 목요일 장
    assert scan_day(at(2026, 12, 19, 2, 18)) == date(2026, 12, 18)   # 토요일 새벽 → 금요일 장
    assert scan_day(at(2026, 12, 20, 1, 0)) == date(2026, 12, 18)    # 일요일 새벽 → 금요일 장
    assert scan_day(at(2026, 12, 21, 8, 59)) == date(2026, 12, 18)   # 월요일 개장 전 → 금요일 장


def test_market_hours_have_no_scan_day():
    assert scan_day(at(2026, 12, 18, 9, 0)) is None
    assert scan_day(at(2026, 12, 18, 15, 39)) is None
    assert label(at(2026, 12, 18, 12, 0)) == "2026-12-18"


def test_wait_until_trigger():
    assert wait_seconds(at(2026, 12, 18, 17, 41)) == 29 * 60          # 17:41에 온 예약 → 18:10까지 대기
    assert wait_seconds(at(2026, 12, 18, 12, 40)) == 5 * 3600 + 30 * 60
    assert wait_seconds(at(2026, 12, 18, 12, 39)) == -1                # 6시간 한도에 안 들어감
    assert wait_seconds(at(2026, 12, 18, 18, 10)) == 0                 # 이미 지남 → 바로 부름
    assert wait_seconds(at(2026, 12, 18, 22, 0)) == 0
    assert wait_seconds(at(2026, 12, 19, 14, 0)) == 0                  # 토요일
