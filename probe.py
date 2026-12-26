import re, requests
from concurrent.futures import ThreadPoolExecutor
U = {
 "VIX 네이버": "https://api.stock.naver.com/index/.VIX/price?page=1&pageSize=3",
 "VIX 네이버 기본": "https://api.stock.naver.com/index/.VIX/basic",
 "VIX CBOE": "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv",
 "VKOSPI 네이버": "https://m.stock.naver.com/api/index/VKOSPI/basic",
 "VKOSPI 네이버2": "https://m.stock.naver.com/api/index/VKOSPI/price?page=1&pageSize=3",
 "코스피 투자자": "https://m.stock.naver.com/api/index/KOSPI/trend",
 "코스피 통합": "https://m.stock.naver.com/api/index/KOSPI/integration",
 "투자자 일별": "https://finance.naver.com/sise/investorDealTrendDay.naver?bizdate=20261224&sosok=01",
 "프로그램 일별": "https://finance.naver.com/sise/programDealTrendDay.naver?bizdate=20261224&sosok=",
 "예탁금 신용": "https://finance.naver.com/sise/sise_deposit.naver",
 "미 10년물": "https://api.stock.naver.com/marketindex/bond/US10YT=RR/prices?page=1&pageSize=3",
 "WTI": "https://api.stock.naver.com/marketindex/energy/CLcv1/prices?page=1&pageSize=3",
 "달러인덱스": "https://api.stock.naver.com/marketindex/exchange/.DXY/prices?page=1&pageSize=3",
 "공포탐욕 CNN": "https://production.dataviz.cnn.io/index/fearandgreed/graphdata",
}
def g(kv):
    k, u = kv
    try:
        r = requests.get(u, headers={"User-Agent": "Mozilla/5.0"}, timeout=12)
        t = r.content.decode("euc-kr", "replace") if "finance.naver.com" in u else r.text
        if "finance.naver.com" in u: t = " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(script|style).*?</\1>", "", t)).split()); i = max(0, t.find("26.12.")-300); t = t[i:]
        if "csv" in u.lower(): t = t[:60] + " ... " + t[-120:]
        return f"## {k} | {r.status_code} | {len(r.content)} | {t[:700]!r}"
    except Exception as e: return f"## {k} | {type(e).__name__}"
with ThreadPoolExecutor(6) as ex: print("\n".join(ex.map(g, U.items())))
