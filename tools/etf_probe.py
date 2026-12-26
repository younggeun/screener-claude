"""일회용: ETF 담긴 종목·일봉·규모 변화를 네이버에서 받을 수 있는지 확인 (읽기만)."""
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from screener import data, heat

H = {"User-Agent": "Mozilla/5.0"}


def show(u, n=1800):
    try:
        r = requests.get(u, headers=H, timeout=12)
        t = r.text
        print("CHK|", r.status_code, len(t), u.split("//")[1], re.sub(r"\s+", " ", t)[:n])
    except Exception as e:  # noqa: BLE001
        print("CHK| 실패", u.split("//")[1], type(e).__name__)


b = "https://m.stock.naver.com/api/stock/"
for c in ("396500", "360750"):
    for p in ("integration", "etfAnalysis", "etfComponent", "etfHoldings"):
        show(f"{b}{c}/{p}", 2600 if p != "integration" else 1500)
r = requests.get("https://navercomp.wisereport.co.kr/v2/ETF/index.aspx?cmp_cd=396500", headers=H, timeout=12)
print("CHK| wise", r.status_code, len(r.text), re.findall(r"var (\w+)\s*=\s*(.{0,500})", r.text)[:14])
E = [x for x in heat.etf(heat.fetch_etf(), "2026-12-24")["e"] if "커버드콜" not in x[1]]
t = time.time()


def bars(x):
    try:
        d = data._ohlcv_naver(x[0], 300)
        return x[0], len(d), str(d.index[-1])[:10], float(d.close.iloc[-1]), int(d.volume.iloc[-1])
    except Exception as e:  # noqa: BLE001
        return x[0], 0, type(e).__name__, 0, 0


with ThreadPoolExecutor(4) as ex:
    B = list(ex.map(bars, E))
print("CHK| 일봉", len(E), "실패", [x for x in B if not x[1]][:5], "초", round(time.time() - t), "252봉 이상", sum(x[1] >= 252 for x in B), "60봉 미만", sum(x[1] < 60 for x in B), B[:3])
raw = heat.fetch_etf()
print("CHK| 목록 칸", raw[0])
