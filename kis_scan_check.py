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
