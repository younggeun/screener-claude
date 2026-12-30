"""종목 목록 고친 것 확인 (claude/v2): 목록 수·시총, 그리고 신규상장·흐름 최종 자료. 한투 조회 없음."""
import json, subprocess, sys
from pathlib import Path
sh = lambda c: subprocess.run(c, shell=True, check=True)
sh("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD && git fetch -q --depth 1 origin gh-pages:gh-pages && git worktree add -q site gh-pages")
sys.path.insert(0, "/tmp/m")
import pandas as pd
from screener import data, wide, groups, scan
D = json.loads(Path("site/dates.json").read_text())[0]; ses = pd.Timestamp(D)
U = data.universe(); meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": scan._mcap(r.mcap_eok)} for r in U.itertuples()}
print("## 목록", len(U), "시총", sum(m["mcap_eok"] is not None for m in meta.values()), "뺀 것", len(data.LEFT_OUT))
C = data.load_cache(Path("cache/ohlcv-krx.pkl.gz")); print("## 어제 캐시에 있는데 목록에 없음", len(set(C) - set(meta)), sorted(set(C) - set(meta))[:10], "| 새로 생김", len(set(meta) - set(C)))
P = {k: d for k, d in C.items() if k in meta}
gm = groups.load_map(Path("cache/group_map.json")) or {"groups": {}, "stocks": {}}; G = {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()}
rep = json.loads(Path(f"site/reports/{D}.json").read_text()); ipo = data.newly_listed(ses)
full = {k: d for k, d in P.items() if d.index[-1] == ses}; live = {k: d for k, d in full.items() if len(d) >= 260}
b = wide.build(full, meta, D, G, [x["code"] for x in rep["near"]], ipo); y = scan.outside(live, P, meta, data.LEFT_OUT, ses, ipo)
old = {x["code"]: x for x in rep["wide"]}; now = {x["code"]: x for x in b[0]}
print("## 흐름", len(old), "→", len(now), "빠진 것", set(old) - set(now), "신규상장", sum(bool(x.get("ipo")) for x in b[0]), "검색", len(live) + len(y))
Path("test/out/y.json").write_text(json.dumps(y, ensure_ascii=False)); Path("test/out/wide.json").write_text(json.dumps({"wide": b[0], "strong": b[1], "thin": b[2], "bars": b[3]}, ensure_ascii=False, default=float, allow_nan=False))
