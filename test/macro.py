"""매크로 일정: 각 기관이 미리 발표한 날짜표와 선물·옵션 만기일. 보여 주기만 하고 종목을 뽑는 데는 쓰지 않는다.

인터넷에서 받지 않는다 (트레이딩뷰는 약관이 공개 사이트에 쓰는 것을 막음). 날짜만 있고 예상·나온 값은 없다.
해가 바뀌기 전에 다음 해 것을 새로 적고, 기관이 날짜를 바꾸면 고친다. 확인 못 한 날짜는 적지 않는다.
한 줄: [한국 날짜, 시각(없으면 ''), 달력 칸에 쓸 짧은 이름(작은 것은 ''), 이름]
"""
from __future__ import annotations

import datetime as dt
from zoneinfo import ZoneInfo

NY, KST = ZoneInfo("America/New_York"), ZoneInfo("Asia/Seoul")
YEAR = 2027
# (짧은 이름, 이름, 현지 시각, 시간대, 현지 날짜). 2026-12-31 확인
TABLE = [
    # 연준 fomccalendars (회의 둘째 날). 한국은 다음 날 새벽
    ("FOMC", "미국 금리 결정 (FOMC)", "14:00", NY, "1/27 3/17 4/28 6/9 7/28 9/15 10/27 11/17"),
    # 노동통계국 연간 일정
    ("미 물가", "미국 소비자물가 (CPI)", "08:30", NY, "1/13 2/11 3/10 4/13 5/12 6/10 7/14 8/11 9/14 10/14 11/10 12/10"),
    ("미 고용", "미국 고용보고서", "08:30", NY, "1/8 2/5 3/5 4/2 5/7 6/4 7/2 8/6 9/3 10/8 11/5 12/3"),
    ("", "미국 생산자물가 (PPI)", "08:30", NY, "1/14 2/12 3/12"),                       # 4월부터는 날짜가 엇갈려 비워 둠
    # 경제분석국 연간 일정
    ("미 PCE", "미국 PCE 물가", "08:30", NY, "1/28 2/25 3/31 4/29 5/27 6/25 7/29 8/25 9/30 10/28 11/24 12/22"),
    ("", "미국 GDP 속보", "08:30", NY, "1/28 4/29 7/29 10/28"),
    # 통계국(Census) 연간 일정
    ("", "미국 소매판매", "08:30", NY, "1/15 2/17 3/16 4/16 6/16 7/16 8/16 9/16 10/15 11/16 12/15"),   # 5월 것은 확인 못 함
    # 한국은행: 금통위 정기회의(통화정책방향), 통계 공표일정
    ("금통위", "한국 금리 결정 (금통위)", "", KST, "1/14 2/25 4/9 5/27 7/15 8/26 10/15 11/25"),
    ("", "한국 GDP 속보", "08:00", KST, "1/21 4/22 7/22 10/26"),
]


def expiry(a: dt.date, b: dt.date, hol: set) -> list[list]:
    """옵션 만기: 달마다 둘째 목요일 (쉬는 날이면 하루씩 앞으로). 3·6·9·12월은 선물도 같이."""
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        f = dt.date(y, m, 1)
        d = f + dt.timedelta((3 - f.weekday()) % 7 + 7)
        while d.isoformat() in hol or d.weekday() > 4:
            d -= dt.timedelta(1)
        if a <= d <= b:
            out.append([d.isoformat(), "", *(("동시만기", "선물·옵션 동시 만기") if m % 3 == 0 else ("만기", "옵션 만기"))])
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def macro(a: dt.date, b: dt.date, hol) -> list[list]:
    rows = expiry(a, b, set(hol))
    for short, name, at, tz, days in TABLE:
        for x in days.split():
            m, d = map(int, x.split("/"))
            t = dt.datetime.combine(dt.date(YEAR, m, d), dt.time.fromisoformat(at or "09:00"), tz).astimezone(KST)
            rows.append([t.date().isoformat(), f"{t:%H:%M}" if at else "", short, name])
    return sorted((r for r in rows if a.isoformat() <= r[0] <= b.isoformat()), key=lambda r: (r[0], r[1], r[3]))
