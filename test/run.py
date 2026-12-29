"""검색에 종목이 전부 나오나: 어제 스캔이 남긴 일봉 캐시로 claude/v2 의 outside() 를 돌려 보고 미리보기에 얹음. 한투 조회·메인 게시 없음."""
import json, subprocess, sys
from collections import Counter
from pathlib import Path
sh = lambda c: subprocess.run(c, shell=True, check=True)
sh("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD && git fetch -q --depth 1 origin gh-pages:gh-pages && git worktree add -q site gh-pages && cp -r /tmp/m/docs/. site/")
sys.path.insert(0, "/tmp/m")
import pandas as pd
from screener import data, groups, scan
D = json.loads(Path("site/dates.json").read_text())[0]; ses = pd.Timestamp(D)
prices = data.load_cache(Path("cache/ohlcv-krx.pkl.gz")); uni = data.universe()
meta = {r.code: {"name": r.name} for r in uni.itertuples()}
p = Path(f"site/snap/{D}.json"); s = json.loads(p.read_text()); live = {k: prices[k] for k in s["c"] if k in prices}
y = scan.outside(dict.fromkeys(s["c"]), prices, meta, data.LEFT_OUT, ses); s["y"] = y
before = p.stat().st_size; p.write_text(json.dumps(s, ensure_ascii=False, separators=(",", ":")))
yg = {k: d for k, d in scan.young(prices, s["c"], ses).items() if k in meta}
hb = Path("site/snap/hist.json").stat().st_size; scan.write_hist(Path("site"), live | yg, D)
n = groups.write_charts(Path("cfonly/charts"), yg)
print("## 날짜", D, "캐시", len(prices), "목록", len(meta), "뺀 것", len(data.LEFT_OUT))
print("## 스캔", len(s["c"]), "밖", len(y), "합", len(s["c"]) + len(y), Counter(x[4] for x in y.values()))
print("## 빠진 종목", [k for k in meta if k not in s["c"] and k not in y][:5], "겹침", len(set(s["c"]) & set(y)), "차트", n)
print("## 용량 snap", before, p.stat().st_size, "hist", hb, Path("site/snap/hist.json").stat().st_size)
print("## 알지노믹스", y.get("476830"), len(prices.get("476830", [])))
print("## 받지 못함", [(k, x[0]) for k, x in y.items() if x[4] == "일봉을 못 받음"][:40])
Path("test/out").mkdir(exist_ok=True); Path("test/out/y.json").write_text(json.dumps(y, ensure_ascii=False))
Path("test/out/476830.json").write_text(Path("cfonly/charts/476830.json").read_text())
