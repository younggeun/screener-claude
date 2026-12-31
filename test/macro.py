"""매크로 일정: 국장을 흔드는 미국·한국 발표와 선물·옵션 만기일. 보여 주기만 하고 종목을 뽑는 데는 쓰지 않는다.

트레이딩뷰 경제지표 달력(공개 주소, 열쇠 없음, 비공식)에서 받아 한국 날짜로 바꾼다. 한 달쯤 앞까지만 차 있어서
미리 정해진 금리 결정일은 FIXED 로 채우고, 만기일은 셈한다. 못 받으면 부르는 쪽이 지난번 것을 그대로 쓴다.
한 줄: [날짜, 시각(없으면 ''), 달력 칸에 쓸 짧은 이름(작은 것은 ''), 이름, 나온 값, 예상, 지난번]
"""
from __future__ import annotations

import datetime as dt

import requests

URL = "https://economic-calendar.tradingview.com/events"
KST = dt.timezone(dt.timedelta(hours=9))
PICK = {("US", "Interest Rate"): ("FOMC", "미국 금리 결정 (FOMC)"), ("US", "Inflation Rate YoY"): ("미 물가", "미국 소비자물가 CPI (전년 대비)"),
        ("US", "Non Farm Payrolls"): ("미 고용", "미국 새 일자리 (고용보고서)"), ("US", "Core PCE Price Index MoM"): ("미 PCE", "미국 근원 PCE 물가 (전월 대비)"),
        ("US", "PPI MoM"): ("", "미국 생산자물가 PPI (전월 대비)"), ("US", "Retail Sales MoM"): ("", "미국 소매판매 (전월 대비)"),
        ("US", "GDP Growth Rate QoQ Adv"): ("", "미국 GDP 속보 (전분기 대비 연율)"), ("US", "ISM Manufacturing PMI"): ("", "미국 ISM 제조업"),
        ("US", "ISM Services PMI"): ("", "미국 ISM 서비스업"), ("KR", "Interest Rate Decision"): ("금통위", "한국 금리 결정 (금통위)"),
        ("KR", "Inflation Rate YoY"): ("", "한국 소비자물가 (전년 대비)"), ("KR", "Exports YoY"): ("", "한국 수출 (전년 대비)"),
        ("KR", "GDP Growth Rate QoQ Adv"): ("", "한국 GDP 속보 (전분기 대비)")}
# 미리 발표된 금리 결정일 (한국 날짜. FOMC 는 회의 끝난 다음 날 새벽). 2027년 것은 연준·한국은행 누리집에서 확인. 해마다 새로 적는다
FIXED = {("US", "Interest Rate"): "2027-01-28 2027-03-18 2027-04-29 2027-06-10 2027-07-29 2027-09-16 2027-10-28 2027-11-18",
         ("KR", "Interest Rate Decision"): "2027-01-14 2027-02-25 2027-04-09 2027-05-27 2027-07-15 2027-08-26 2027-10-15 2027-11-25"}


def value(e: dict, k: str) -> str:
    v = e.get(k)
    if v is None:
        return ""
    if e.get("scale") == "K" and e.get(k + "Raw") is not None:      # 일자리 수
        return f"{e[k + 'Raw'] / 1e4:g}만 명"
    return f"{v:g}{e.get('unit') or ''}"


def expiry(a: dt.date, b: dt.date, hol: set) -> list[list]:
    """옵션 만기: 달마다 둘째 목요일 (쉬는 날이면 하루씩 앞으로). 3·6·9·12월은 선물도 같이."""
    out, y, m = [], a.year, a.month
    while (y, m) <= (b.year, b.month):
        f = dt.date(y, m, 1)
        d = f + dt.timedelta((3 - f.weekday()) % 7 + 7)
        while d.isoformat() in hol or d.weekday() > 4:
            d -= dt.timedelta(1)
        if a <= d <= b:
            q = m % 3 == 0
            out.append([d.isoformat(), "", "동시만기" if q else "만기", "선물·옵션 동시 만기" if q else "옵션 만기", "", "", ""])
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def fetch(a: dt.date, b: dt.date) -> list[dict]:
    out = []
    for c, imp in (("US", 1), ("KR", 0)):
        r = requests.get(URL, params={"from": f"{a}T00:00:00.000Z", "to": f"{b}T00:00:00.000Z", "countries": c, "minImportance": imp},
                         headers={"User-Agent": "Mozilla/5.0", "Origin": "https://www.tradingview.com"}, timeout=15)
        r.raise_for_status()
        x = r.json().get("result") or []
        if not x:
            raise RuntimeError("빈 응답")
        out += x
    return out


def macro(a: dt.date, b: dt.date, hol, ask=fetch) -> list[list]:
    got = {}
    for e in ask(a - dt.timedelta(1), b + dt.timedelta(1)):
        p = PICK.get((e.get("country"), e.get("title")))
        if not p:
            continue
        t = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00")).astimezone(KST)
        got[(t.date().isoformat(), p[1])] = [t.date().isoformat(), f"{t:%H:%M}", *p, value(e, "actual"), value(e, "forecast"), value(e, "previous")]
    for k, days in FIXED.items():
        have = {x[0][:7] for x in got.values() if x[2] == PICK[k][0]}
        for d in days.split():
            if d[:7] not in have:
                got[(d, k)] = [d, "", *PICK[k], "", "", ""]
    rows = [x for x in got.values() if a.isoformat() <= x[0] <= b.isoformat()] + expiry(a, b, set(hol))
    return sorted(rows, key=lambda x: (x[0], x[1], x[3]))
