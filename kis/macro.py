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


# 우리 장의 업종을 흔드는 미국 상장 종목: 이름과 닿는 곳
US = {"NASDAQ:NVDA": ("엔비디아", "반도체"), "NASDAQ:MU": ("마이크론", "반도체"), "NYSE:TSM": ("TSMC", "반도체"), "NASDAQ:AVGO": ("브로드컴", "반도체"),
      "NASDAQ:AMD": ("AMD", "반도체"), "NASDAQ:ASML": ("ASML", "반도체 장비"), "NASDAQ:INTC": ("인텔", "반도체"), "NASDAQ:SNDK": ("샌디스크", "반도체"),
      "NASDAQ:AAPL": ("애플", "스마트폰 부품"), "NASDAQ:MSFT": ("마이크로소프트", "AI 투자"), "NASDAQ:GOOGL": ("구글", "AI 투자"), "NASDAQ:AMZN": ("아마존", "AI 투자"),
      "NASDAQ:META": ("메타", "AI 투자"), "NYSE:ORCL": ("오라클", "AI 투자"), "NASDAQ:PLTR": ("팔란티어", "AI 소프트웨어"), "NASDAQ:TSLA": ("테슬라", "2차전지·로봇"),
      "NYSE:LLY": ("일라이릴리", "바이오"), "NYSE:GEV": ("GE버노바", "전력기기")}
COLS = ["earnings_release_next_date", "earnings_release_next_time", "earnings_release_date", "earnings_per_share_fq", "earnings_per_share_forecast_fq", "earnings_per_share_forecast_next_fq"]


def fetch_us() -> list[dict]:
    r = requests.post("https://scanner.tradingview.com/america/scan", json={"symbols": {"tickers": list(US)}, "columns": COLS},
                      headers={"User-Agent": "Mozilla/5.0", "Origin": "https://www.tradingview.com"}, timeout=15)
    r.raise_for_status()
    x = r.json().get("data") or []
    if not x:
        raise RuntimeError("빈 응답")
    return x


def us_earn(a: dt.date, b: dt.date, old=(), ask=fetch_us) -> list[list]:
    """미국 주요 종목 실적. [한국 날짜, 때, 이름, 닿는 곳, 상태(0 날짜가 아직 예상 · 1 시각까지 나옴 · 2 발표함), 나온 EPS, 예상 EPS, 티커]
    어닝스위스퍼는 약관이 자동으로 긁기·다시 싣기를 막아서 화면에 링크만 건다.
    시각이 안 나온 것은 미국 날짜만 온다 → 지난번에 발표한 때로 본다 (장 마감 뒤에 내는 곳은 한국에서 다음 날 새벽)."""
    part = lambda t: "새벽" if t.hour < 12 else "낮" if t.hour < 18 else "밤"  # noqa: E731
    eps = lambda v: "" if v is None else f"{v:.2f}"  # noqa: E731
    out = {}
    for x in ask():
        if x["s"] not in US:
            continue
        nx, known, last, e, f, fn = x["d"]
        last = last and dt.datetime.fromtimestamp(last, KST)
        if last:
            out[(x["s"], last.date())] = [last.date().isoformat(), part(last), *US[x["s"]], 2, eps(e), eps(f), x["s"].split(":")[1]]
        if nx:
            t = dt.datetime.fromtimestamp(nx, KST)
            d, p = t.date(), part(t)
            if not known:
                d, p = dt.datetime.fromtimestamp(nx, dt.timezone.utc).date(), part(last) if last else ""
                d += dt.timedelta(p == "새벽")
            if not last or d > last.date():
                out[(x["s"], d)] = [d.isoformat(), p, *US[x["s"]], 1 if known else 0, "", eps(fn), x["s"].split(":")[1]]
    new = [r for r in out.values() if a.isoformat() <= r[0] <= b.isoformat()]
    have = {(r[0], r[2]) for r in new}
    return sorted(new + [r for r in old if r[4] == 2 and r[0] >= a.isoformat() and (r[0], r[2]) not in have],   # 지난 분기 것은 남겨 둠
                  key=lambda r: (r[0], ["새벽", "낮", "밤", ""].index(r[1]), r[2]))
