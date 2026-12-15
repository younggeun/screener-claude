"""일회용 진단: 실적·수급 표와 GPT판 파일이 Actions에서 어떻게 보이는지 출력."""
import io, traceback
import pandas as pd, requests
from screener.data import UA
from screener import fundamentals as F

for url in ["https://raw.githubusercontent.com/younggeun/stock-scan-reports/main/dates.json",
            "https://raw.githubusercontent.com/younggeun/stock-scan-reports/main/reports/2026-12-15.summary.json",
            "https://raw.githubusercontent.com/younggeun/stock-scan-reports/main/reports/2026-12-14.summary.json"]:
    r = requests.get(url, timeout=30)
    print("GPT", r.status_code, len(r.content), url.rsplit("/", 1)[-1], r.text[:200].replace("\n", " ") if url.endswith("dates.json") else "")

for code in ["005930", "204620"]:
    for name, url, m in [("MAIN", F.MAIN, "매출액"), ("FRGN", F.FRGN, "기관")]:
        try:
            r = requests.get(url, params={"code": code}, headers=UA, timeout=15)
            print(name, code, r.status_code, len(r.content), r.headers.get("content-type"))
            r.encoding = "euc-kr"
            ts = pd.read_html(io.StringIO(r.text), match=m)
            print(" tables", len(ts))
            for t in ts[:4]:
                print("  shape", t.shape, "cols", [tuple(map(str, c)) if isinstance(c, tuple) else str(c) for c in t.columns][:12])
                print("  first col", t.iloc[:8, 0].astype(str).tolist())
        except Exception:
            traceback.print_exc()
    print("earnings", F.earnings(code))
    print("institutions", F.institutions(code))
