"""시험: 미국 주요 종목 실적 발표일을 받을 곳. 조회만."""
import datetime as dt, requests
from concurrent.futures import ThreadPoolExecutor
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36", "Origin": "https://www.tradingview.com"}
T = "NASDAQ:NVDA NASDAQ:MU NYSE:TSM NASDAQ:AMD NASDAQ:AVGO NASDAQ:ASML NASDAQ:INTC NASDAQ:AAPL NASDAQ:MSFT NASDAQ:GOOGL NASDAQ:AMZN NASDAQ:META NASDAQ:TSLA NYSE:LLY NYSE:GEV NYSE:ORCL NASDAQ:PLTR NASDAQ:SNDK".split()
def ask(cols):
    r = requests.post("https://scanner.tradingview.com/america/scan", json={"symbols": {"tickers": T}, "columns": cols}, headers=H, timeout=20)
    return r.status_code, r.json()
C = ["earnings_release_next_date", "earnings_release_date", "earnings_release_next_time", "earnings_release_time", "earnings_release_next_calendar_date", "earnings_per_share_forecast_next_fq", "earnings_per_share_fq", "earnings_per_share_forecast_fq", "market_cap_basic"]
def one(c):
    s, j = ask([c]); return c, s, (j.get("error") or [x["d"][0] for x in j["data"]][:4])
def nas(t):
    r = requests.get(f"https://api.nasdaq.com/api/analyst/{t}/earnings-date", headers={**H, "Accept": "application/json"}, timeout=20)
    d = (r.json().get("data") or {}); return t, r.status_code, d.get("announcement"), (d.get("reportText") or "")[:230]
def safe(f):
    def g(x):
        try: return f(x)
        except Exception as e: return x, type(e).__name__
    return g
K = dt.timezone(dt.timedelta(hours=9))
with ThreadPoolExecutor(6) as p:
    A = list(p.map(safe(one), C))
    for a in A: print("##", a)
    ok = [a[0] for a in A if len(a) == 3 and isinstance(a[2], list)]
    for x in ask(ok)[1]["data"]:
        print("##", x["s"], [dt.datetime.fromtimestamp(v, K).strftime("%y-%m-%d %H:%M") if isinstance(v, (int, float)) and 1.7e9 < v < 2e9 else v for v in x["d"]])
    for a in p.map(safe(nas), ["NVDA", "TSLA", "MU", "TSM"]): print("##", a)
