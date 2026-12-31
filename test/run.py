"""시험: 트레이딩뷰 약관, 정식 API 를 주는 다른 곳. 열쇠 없이 볼 수 있는 것만 한 번씩."""
import re, requests
from concurrent.futures import ThreadPoolExecutor
H = {"User-Agent": "Mozilla/5.0"}
def text(u):
    r = requests.get(u, headers=H, timeout=20); return r, re.sub(r"\s+", " ", re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>", " ", r.text))
def find(u, pat, a=200, b=350, n=5):
    def f():
        r, t = text(u); return r.status_code, len(t), [t[max(0, m.start() - a):m.end() + b] for m in re.finditer(pat, t)][:n]
    return f
def av():
    r = requests.get("https://www.alphavantage.co/query", params={"function": "EARNINGS_CALENDAR", "horizon": "3month", "apikey": "demo"}, headers=H, timeout=25)
    L = r.text.splitlines(); W = {"NVDA","MU","TSM","AVGO","AMD","ASML","INTC","SNDK","AAPL","MSFT","GOOGL","AMZN","META","ORCL","PLTR","TSLA","LLY","GEV"}
    return r.status_code, len(L), L[:1], [x for x in L if x.split(",")[0] in W]
J = {"tv terms": find("https://www.tradingview.com/policies/", r"(?i)scrap|non-display|automated (?:data|means|system)|robots"),
     "av": av,
     "av terms": find("https://www.alphavantage.co/terms_of_service/", r"(?i)redistribut|commercial|personal|display"),
     "finnhub terms": find("https://finnhub.io/terms-of-service", r"(?i)redistribut|personal use|display"),
     "fred terms": find("https://fred.stlouisfed.org/docs/api/terms_of_use.html", r"(?i)redistribut|display|not endorsed", n=3),
     "bea": find("https://www.bea.gov/news/schedule", r"(?i)Personal Income and Outlays|GDP \(Advance", 80, 120, 4),
     "census": find("https://www.census.gov/economic-indicators/calendar-listview.html", r"(?i)Advance Monthly (?:Sales|Retail)", 60, 160, 4)}
def run(k):
    try: return k, J[k]()
    except Exception as e: return k, type(e).__name__
with ThreadPoolExecutor(7) as p:
    for k, v in p.map(run, J): print("##", k, str(v)[:3300])
