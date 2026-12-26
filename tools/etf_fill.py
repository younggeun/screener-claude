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
tm = heat.pick_time(items)
info, bars = heat.etf_detail(list(dict.fromkeys([x["itemcode"] for x in heat.pick_etf(items) + tm] + [heat.bench(x) for x in tm])))
e = heat.etf(items, D, info, bars)
e["t"] = heat.timefolio(items, D, info, bars, None)
T = e["t"]["e"]
print("CHK| 타임폴리오", len(T), e["t"]["day"], "담긴 종목 없음", [x["name"] for x in T if not x["hold"]], "수익률 없음", [x["name"] for x in T if not x["ret"] or not x["bret"]])
assert len(T) >= 15 and sum(not x["hold"] for x in T) < 3
R = [dict(zip(e["k"], x)) for x in e["e"]]
print("CHK| 초", round(time.time() - t), "ETF", len(R), "순유입 기준일", e["flow"], "추세", sum(x["ok"] == 1 for x in R), "대표", sum(x["rep"] == x["code"] for x in R),
      "일봉 없음", sum(not x["line"] for x in R), "순유입 없음", sum(x["in1m"] is None for x in R), "종가가 다른 것", sum(old.get(x["code"]) != x["close"] for x in R))
assert len(R) > 150 and all(old.get(x["code"]) == x["close"] for x in R) and sum(not x["line"] for x in R) < 5
p.write_text(json.dumps(e, ensure_ascii=False, separators=(",", ":")))
