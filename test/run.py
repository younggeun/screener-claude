"""시험: 매크로 일정을 받을 수 있는 곳. 조회만."""
import re, requests
from concurrent.futures import ThreadPoolExecutor
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36"}
def tv():
    r = requests.get("https://economic-calendar.tradingview.com/events", params={"from": "2026-12-31T00:00:00.000Z", "to": "2027-04-10T00:00:00.000Z", "countries": "US,KR", "minImportance": 0}, headers={**H, "Origin": "https://www.tradingview.com"}, timeout=20)
    x = r.json().get("result", []); return r.status_code, len(x), x[:1], x[-1:]
def raw(u, pat):
    def f():
        r = requests.get(u, headers=H, timeout=20); t = r.text
        return r.status_code, len(t), re.findall(pat, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)))[:8]
    return f
J = {"tv": tv,
 "fomc": raw("https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm", r"2027 FOMC Meetings.{0,300}"),
 "bls ics": raw("https://www.bls.gov/schedule/news_release/bls.ics", r"SUMMARY:Consumer Price Index.{0,120}"),
 "bls cpi": raw("https://www.bls.gov/schedule/news_release/cpi.htm", r"\w+ 2026 \w+\.? \d+, 2027 \d+:\d+ [AP]M"),
 "bls jobs": raw("https://www.bls.gov/schedule/news_release/empsit.htm", r"\w+ 2026 \w+\.? \d+, 2027 \d+:\d+ [AP]M"),
 "bea": raw("https://www.bea.gov/news/schedule", r"\w+ \d+ \d+:\d+ [AP]M .{0,70}"),
 "bok": raw("https://www.bok.or.kr/portal/singl/crncyPolicyDrcMtg/listYear.do?mtgSe=A&menuNo=200755", r"\d+월 \d+일\(.\).{0,40}"),
 "forexfactory": raw("https://nfs.faireconomy.media/ff_calendar_thisweek.json", r".{0,300}")}
def run(k):
    try: return k, J[k]()
    except Exception as e: return k, type(e).__name__
with ThreadPoolExecutor(8) as p:
    for k, v in p.map(run, J): print("##", k, str(v)[:900])
