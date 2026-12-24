"""스캔할 장 날짜(KST).

GitHub 예약 실행은 몇 시간씩 늦게 와서 자정을 넘기기도 한다. 그래서 '오늘 날짜'가 아니라 시각으로 정한다.
- 15:40 이후: 오늘 장 (종가 확정 뒤)
- 09:00 전: 직전 평일 장 (늦게 온 예약도 전날 장을 스캔)
- 그 사이(장중): 없음 → 스캔하지 않음 (오늘 봉이 아직 안 끝남)
`python -m screener.day` 는 스캔 날짜를, 장중이면 오늘 날짜를 찍는다 (워크플로 셸용).
`python -m screener.day wait` 는 '깨우기' 작업이 18:10까지 기다릴 초를 찍는다 (-1: 너무 일러 못 기다림, 0: 이미 지남).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

KST = timezone(timedelta(hours=9))
OPEN = time(9, 0)
CLOSED = time(15, 40)


def scan_day(now: datetime | None = None) -> date | None:
    now = (now or datetime.now(KST)).astimezone(KST)
    t = now.time()
    if t >= CLOSED:
        return now.date()
    if t < OPEN:
        d = now.date() - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return d
    return None


TRIGGER = time(18, 10)          # 깨우기 작업이 스캔을 부르는 시각 (시간외 거래가 18:00에 끝난 뒤)
MAX_WAIT = 5 * 3600 + 30 * 60   # GitHub 작업 한도 6시간 안에서 기다릴 수 있는 최대 (여유 30분)


def wait_seconds(now: datetime | None = None) -> int:
    """평일 18:10까지 남은 초. 18:10이 지났거나 주말이면 0, 5시간 30분보다 멀면 -1."""
    now = (now or datetime.now(KST)).astimezone(KST)
    if now.weekday() >= 5:
        return 0
    left = (datetime.combine(now.date(), TRIGGER, KST) - now).total_seconds()
    if left <= 0:
        return 0
    return -1 if left > MAX_WAIT else int(left)


def label(now: datetime | None = None) -> str:
    """스캔 날짜, 장중이면 오늘 날짜 (ISO)."""
    now = (now or datetime.now(KST)).astimezone(KST)
    return (scan_day(now) or now.date()).isoformat()


if __name__ == "__main__":
    import sys
    print(wait_seconds() if sys.argv[1:] == ["wait"] else label())
