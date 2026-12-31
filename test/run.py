"""시험: 매크로 일정의 종류. 조회만."""
import requests
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
H = {"User-Agent": "Mozilla/5.0", "Origin": "https://www.tradingview.com"}
def get(a):
    c, f, t = a
    r = requests.get("https://economic-calendar.tradingview.com/events", params={"from": f + "T00:00:00.000Z", "to": t + "T00:00:00.000Z", "countries": c}, headers=H, timeout=25)
    return a, r.status_code, r.json().get("result") or []
A = [("KR", "2026-06-30", "2026-10-01"), ("KR", "2026-10-01", "2026-12-31"), ("KR", "2026-12-31", "2027-04-15"), ("US", "2026-06-30", "2026-08-15"), ("US", "2026-10-01", "2026-11-15"), ("US", "2026-12-31", "2027-04-15"), ("US", "2026-06-30", "2027-04-15")]
with ThreadPoolExecutor(4) as p: X = list(p.map(get, A))
D = defaultdict(list)
for a, s, x in X:
    print("##", a, s, len(x), min((e["date"] for e in x), default=""), max((e["date"] for e in x), default=""))
    if a[2] != "2027-04-15" or a[1] != "2026-06-30":
        for e in x:
            if e["country"] == "KR" or e["importance"] == 1 or any(k in e["title"] for k in ("Rate", "Fed", "PCE", "Minutes", "Expiration", "Witching")): D[(e["country"], e["title"], e["importance"])].append(e["date"][2:16].replace("T", " "))
for k, v in sorted(D.items()): print("##", *k, len(v), v[-3:])
