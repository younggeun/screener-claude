"""일회용: 저녁 스캔과 같은 코드로 12/24 ETF 파일을 새 형식으로 다시 만든다. python -m tools.etf_fill site"""
import json
import sys
import time
from pathlib import Path

from screener import heat

D = "2026-12-24"
p = Path(sys.argv[1]) / "etf" / f"{D}.json"
old = {x[0]: x[3] for x in json.loads(p.read_text())["e"]}
t = time.time()
items = heat.fetch_etf()   # 휴장이라 '지금' 값 = 12/24 종가
e = heat.etf(items, D, *heat.etf_detail([x["itemcode"] for x in heat.pick_etf(items)]))
R = [dict(zip(e["k"], x)) for x in e["e"]]
print("CHK| 초", round(time.time() - t), "ETF", len(R), "순유입 기준일", e["flow"], "추세", sum(x["ok"] == 1 for x in R), "대표", sum(x["rep"] == x["code"] for x in R),
      "일봉 없음", sum(not x["line"] for x in R), "순유입 없음", sum(x["in1m"] is None for x in R), "종가가 다른 것", sum(old.get(x["code"]) != x["close"] for x in R))
assert len(R) > 150 and all(old.get(x["code"]) == x["close"] for x in R) and sum(not x["line"] for x in R) < 5
p.write_text(json.dumps(e, ensure_ascii=False, separators=(",", ":")))
