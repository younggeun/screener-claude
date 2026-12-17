"""Actions용: 스캔에 붙인 한투 기능을 실데이터로 한 번씩 돌려 본다 (요약만 출력)."""
import json
import sys
from pathlib import Path

from kis import sectors
from kis.client import KisClient
from screener import fundamentals as F
from screener.backtest import sector_edge

tmp = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
codes = [("083450", "KOSDAQ"), ("064400", "KOSPI"), ("004990", "KOSPI"), ("005930", "KOSPI"), ("247540", "KOSDAQ")]
ctx = sectors.scan_context([c for c, _ in codes], tmp / "sector_map.json")
for c, m in codes:
    print("[sector]", c, sectors.lookup(ctx, c, m))
for m, v in (ctx or {}).get("markets", {}).items():
    top = sorted(v.items(), key=lambda x: x[1]["rank"])
    print("[tiers]", m, [(n, x["tier"]) for n, x in top])

k = KisClient()
for c in ("005930", "083450"):
    print("[fund-kis]", c, "eps_a_yoy", F.kis_annual_eps(k.estimate(c)), F.kis_trend(k.investor(c)))
    print("[fund]", c, F.earnings(c), F.institutions(c))

tr = [{"who": "전체", "variant": v, "code": c, "date": d, "ret": r, "r": r / 5, "why": "손절", "hold": 5, "setup": "x"}
      for v in ("regime", "all")
      for c, d, r in (("005930", "2026-06-01", 3.0), ("083450", "2026-09-01", -2.0), ("064400", "2026-11-02", 5.0))]
print("[edge]", json.dumps(sector_edge(tr, 400), ensure_ascii=False))

# 멀티 시세(30종목 묶음) = 종목별 일봉 마지막 봉인지 확인
import time
mc = ["005930", "000660", "035420", "005380", "051910", "006400", "068270", "105560", "055550", "035720",
      "012330", "028260", "066570", "003550", "017670", "032830", "096770", "034730", "015760", "018260",
      "009150", "010950", "011200", "086790", "033780", "000270", "024110", "316140", "003670", "010130",
      "083450", "064400", "004990", "247540", "448900", "039610", "126340", "030520", "358570", "042370"]
t = time.time()
mp = k.multi_price(mc)
print(f"[multi] {len(mp)}/{len(mc)} 종목, {time.time() - t:.2f}s, 예시", mc[0], mp.get(mc[0]))
bad = []
for c in mc:
    d = k.daily(c, 3)
    last, prev = d.iloc[-1], d.iloc[-2]
    r = mp.get(c) or {}
    diff = {f: (r.get(f), float(last[f])) for f in ("open", "high", "low", "close", "volume") if r.get(f) != float(last[f])}
    if r.get("prev_close") != float(prev["close"]):
        diff["prev_close"] = (r.get("prev_close"), float(prev["close"]))
    if diff:
        bad.append((c, str(d.index[-1].date()), diff))
print(f"[multi] 일봉과 다른 종목 {len(bad)}/{len(mc)}", bad[:5])
