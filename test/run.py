"""신규상장 칸: 진짜 코드(claude/v2)를 저장된 일봉으로 돌려 파일을 만들어 봄. 한투 조회·게시 없음."""
import subprocess, sys
from collections import Counter
from pathlib import Path
subprocess.run("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/m")
import pandas as pd
from screener import data, scan, groups, ipo
D = "2026-12-29"; ses = pd.Timestamp(D); U = data.universe(); meta = {r.code: {"name": r.name, "market": r.market} for r in U.itertuples()}
gm = groups.load_map(Path("cache/group_map.json")); G = {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()}
P = {k: d for k, d in data.load_cache(Path("cache/ohlcv-krx.pkl.gz")).items() if k in meta}; live = {k: d for k, d in P.items() if len(d) >= 260 and d.index[-1] == ses}
rows, bars = ipo.build(live | scan.young(P, live, ses), meta, D, G, data.newly_listed(ses)); ipo.write(Path("test/out"), D, rows, bars)
print("##", len(rows), Counter(x["st"] for x in rows), [x["name"] for x in rows], [f.stat().st_size for f in (Path("test/out/ipo") / f"{D}.json", Path("test/out/snap/ipo.json"))])
