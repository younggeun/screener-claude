"""일회용: 저녁 스캔과 같은 heat.run 으로 12/24 업종 탭 파일을 만든다. python -m tools.heat_fill site cache"""
import json
import sys
import time
from pathlib import Path

from screener import data, groups as G, heat

site, cache = Path(sys.argv[1]), Path(sys.argv[2])
D = "2026-12-24"
c = json.loads((site / "snap" / f"{D}.json").read_text())["c"]
meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": r.mcap_eok} for r in data.universe().itertuples()}
gm = G.load_map(cache / "group_map.json")
t = time.time()
heat.run(site, cache, D, c, meta, {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()}, D)   # 토요일이라 '지금' 값 = 12/24 종가
m, th, e = (json.loads((site / p).read_text()) for p in ("snap/map.json", "snap/themes.json", f"etf/{D}.json"))
v = m["c"].values()
print("CHK| 걸린 초", round(time.time() - t), "종목", len(m["c"]), "업종", len(m["g"]), "업종 없음", sum(x[0] < 0 for x in v), "시총 없음", sum(x[1] is None for x in v), "코스닥", sum(x[2] for x in v))
print("CHK| 테마", len(th["t"]), "한투 것", [n for n, _ in th["t"] if n in heat.KIS_THEMES], "가장 작은", min(len(x[1]) for x in th["t"]))
print("CHK| ETF", len(e["e"]), {k: sum(x[2] == k for x in e["e"]) for k in ("kr", "us", "idx")}, e["e"][0])
print("CHK| 크기", [(p, (site / p).stat().st_size) for p in ("snap/map.json", "snap/themes.json", f"etf/{D}.json")])
assert len(m["c"]) > 2000 and len(m["g"]) > 60 and len(th["t"]) > 150 and len(e["e"]) > 100
