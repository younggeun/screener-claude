"""시험: 네이버 시간대별 투자자 매매가 어디로 옮겼나. 조회만."""
import re, requests
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.naver.com/sise/"}
t = requests.get("https://finance.naver.com/sise/investorDealTrendTime.naver", params={"bizdate": "20261230", "sosok": "01"}, headers=H, timeout=15).content.decode("euc-kr", "replace")
print("## 본문", re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", t, flags=re.S))[:600]); print("## 링크", re.findall(r'(?:href|src|location[^"\']*)=?["\']([^"\']+)', t)[:20])
for u in ("https://finance.naver.com/sise/sise_trans_style.naver", "https://finance.naver.com/sise/sise_index.naver?code=KOSPI", "https://m.stock.naver.com/api/index/KOSPI/trend", "https://m.stock.naver.com/api/index/KOSPI/integration",
          "https://m.stock.naver.com/api/index/KOSPI/investor/time?bizdate=20261230", "https://stock.naver.com/market/stock/kr/investor"):
    try:
        r = requests.get(u, headers=H, timeout=10); print("##", r.status_code, u, r.url if r.url != u else "", re.sub(r"\s+", " ", r.text)[:300] if "json" in r.headers.get("content-type", "") else re.findall(r"investorDeal[^\"'<> ]+|/api/[^\"'<> ]*(?:nvest|rend)[^\"'<> ]*", r.text)[:8])
    except Exception as e: print("##", type(e).__name__, u)
