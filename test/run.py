"""신규상장 표시까지 붙인 최종 코드(claude/v2)를 저장된 일봉으로 돌려 봄. 한투 조회·게시 없음."""
import json, subprocess, sys
from collections import Counter
from pathlib import Path
sh = lambda c: subprocess.run(c, shell=True, check=True)
sh("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD && git fetch -q --depth 1 origin gh-pages:gh-pages && git worktree add -q site gh-pages")
sys.path.insert(0, "/tmp/m")
import pandas as pd
from screener import data, wide, groups, scan
D = json.loads(Path("site/dates.json").read_text())[0]; ses = pd.Timestamp(D)
U = data.universe(); meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": r.mcap_eok} for r in U.itertuples()}
P = {k: d for k, d in data.load_cache(Path("cache/ohlcv-krx.pkl.gz")).items() if k in meta}
gm = groups.load_map(Path("cache/group_map.json")) or {"groups": {}, "stocks": {}}; G = {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()}
rep = json.loads(Path(f"site/reports/{D}.json").read_text())
ipo = data.newly_listed(ses); full = {k: d for k, d in P.items() if d.index[-1] == ses}; live = {k: d for k, d in full.items() if len(d) >= 260}
assert full.keys() == (live | scan.young(P, live, ses)).keys()
b = wide.build(full, meta, D, G, [x["code"] for x in rep["near"]], ipo); y = scan.outside(live, P, meta, data.LEFT_OUT, ses, ipo)
print("## 흐름", [len(x) for x in b[:3]], "신규상장", [x["name"] for L in b[:3] for x in L if x.get("ipo")])
print("## 260봉 미만인데 표시 없음", [meta[k]["name"] for k, d in full.items() if len(d) < 260 and k not in ipo])
print("## 검색", len(live) + len(y), Counter(x[4] for x in y.values()))
Path("test/out").mkdir(exist_ok=True); Path("test/out/y.json").write_text(json.dumps(y, ensure_ascii=False))
Path("test/out/wide.json").write_text(json.dumps({"wide": b[0], "strong": b[1], "thin": b[2], "bars": b[3]}, ensure_ascii=False, default=float))
