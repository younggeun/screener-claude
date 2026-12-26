"""일회용: 거래대금 10억 이상 ETF(커버드콜 제외)의 분석 자료와 일봉을 받아 probe/ 에 저장."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from screener import data, groups as G, heat

o = Path("probe"); o.mkdir(exist_ok=True)
E = [x for x in heat.etf(heat.fetch_etf(), "2026-12-24")["e"] if "커버드콜" not in x[1]]
t = time.time()


def one(x):
    try:
        a = G._get(f"https://m.stock.naver.com/api/stock/{x[0]}/etfAnalysis", {})
    except Exception as e:  # noqa: BLE001
        print("CHK| 실패", x[1], type(e).__name__); a = {}
    a.pop("etfSummary", None)
    d = data._ohlcv_naver(x[0], 300)
    return {"x": x, "a": a, "b": [[str(i)[:10], r.open, r.high, r.low, r.close, r.volume] for i, r in zip(d.index, d.itertuples())]}


with ThreadPoolExecutor(4) as ex:
    L = list(ex.map(one, E))
(o / "etf_full.json").write_text(json.dumps(L, ensure_ascii=False))
print("CHK|", len(L), "초", round(time.time() - t), "분석 있음", sum(bool(x["a"]) for x in L), sorted(L[0]["a"]))
