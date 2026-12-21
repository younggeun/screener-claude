"""주도 그룹 시험 실행: 저장된 일봉 캐시 + 최신 스캔 결과로 groups 파일을 만든다 (스캔 없이)."""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from screener import config as C, data, groups  # noqa: E402
from screener.indicators import weighted_return  # noqa: E402
from screener.scan import pct_rank  # noqa: E402

site, out = Path(sys.argv[1]), Path(sys.argv[2])
prices = data.load_cache(Path("cache/ohlcv-krx.pkl.gz"))
date = json.loads((site / "dates.json").read_text())[0]
rep = json.loads((site / "reports" / f"{date}.json").read_text())
session = pd.Timestamp(date)
live = {k: d for k, d in prices.items() if len(d) >= C.MIN_CANDLES and d.index[-1] == session}
print("live", len(live), "of", len(prices))
uni = data.universe()
meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": r.mcap_eok} for r in uni.itertuples()}
live = {k: d for k, d in live.items() if k in meta}
rs = pct_rank(pd.Series({k: weighted_return(d["close"]) for k, d in live.items()}).dropna()).to_dict()
liquid = {k for k, d in live.items() if float((d["close"] * d["volume"]).iloc[-20:].mean()) >= (C.LIQ_KOSPI if meta[k]["market"] == "KOSPI" else C.LIQ_KOSDAQ)}
st = {}
for k, key in (("N", "near"), ("B", "below"), ("W", "watch"), ("P", "picks")):
    for s in rep.get(key) or []:
        st[s["code"]] = k
m = groups.load_map(Path("cache/group_map.json"))
print("map", len(m["groups"]), "groups", len(m["stocks"]), "stocks")
r = groups.build(m, live, meta, liquid, rs, st, {}, None)
groups.write(out, date, r)
for g in r["groups"][:12]:
    print(g["rank"], g["name"], g["n"], g["tier"], g["near_high"], g["above50"], g["rs_med"], g["r1m"], g["counts"], [s["name"] for s in g["stocks"][:4]])
print("size KB", (out / "groups" / f"{date}.json").stat().st_size // 1024)
