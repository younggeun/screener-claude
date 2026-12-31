"""시험: 어닝스위스퍼가 자동 조회를 허락하는지, 날짜를 볼 수 있는지. 몇 쪽만 한 번씩."""
import re, requests
from concurrent.futures import ThreadPoolExecutor
def get(u):
    try:
        r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        t = r.text if u.endswith("robots.txt") else re.sub(r"\s+", " ", re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>", " ", r.text))
        return u, r.status_code, len(r.text), t
    except Exception as e: return u, type(e).__name__, 0, ""
B = "https://www.earningswhispers.com/"
with ThreadPoolExecutor(3) as p:
    for u, s, n, t in p.map(get, [B + "robots.txt", B + "terms", B + "termsofuse", B + "stocks/nvda", B + "calendar"]):
        print("##", u, s, n)
        if u.endswith("robots.txt"): print("##", t[:900].replace("\n", " | "))
        elif "terms" in u: print("##", [t[max(0, m.start() - 150):m.end() + 250] for m in re.finditer(r"(?i)scrap|automated|robot|redistribut|reproduc", t)][:5])
        else: print("##", t[:500])
