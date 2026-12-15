"""일회용 진단: 실적·수급 출처가 Actions에서 어떻게 보이는지 출력."""
import json, re
import requests
from screener.data import UA
from screener import fundamentals as F

code = "005930"
r = requests.get(F.MAIN, params={"code": code}, headers=UA, timeout=15)
t = r.text
print("MAIN title", re.search(r"<title>(.*?)</title>", t, re.S).group(1)[:120] if "<title>" in t else None,
      "has 매출액", "매출액" in t, "has 기업실적분석", "기업실적분석" in t, "tables", t.count("<table"))
for u in [f"https://m.stock.naver.com/api/stock/{code}/finance/quarter",
          f"https://m.stock.naver.com/api/stock/{code}/finance/annual",
          f"https://m.stock.naver.com/api/stock/{code}/trend?pageSize=20",
          f"https://m.stock.naver.com/api/stock/{code}/integration"]:
    try:
        x = requests.get(u, headers=UA, timeout=15)
        print("API", x.status_code, len(x.content), u.split(code)[1])
        j = x.json()
        s = json.dumps(j, ensure_ascii=False)
        print("  keys", list(j.keys())[:15] if isinstance(j, dict) else f"list[{len(j)}]")
        print("  head", s[:900])
    except Exception as e:
        print("  ERR", e)
