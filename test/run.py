"""새로 상장한 종목을 흐름에 넣으면 무엇이 달라지나: 저장된 일봉으로 최근 20일을 예전 코드(main)와 새 코드(claude/v2)로 비교. 한투 조회·게시 없음."""
import json, subprocess, sys, importlib.util
from pathlib import Path
sh = lambda c: subprocess.run(c, shell=True, check=True)
sh("git fetch -q origin claude/v2 main && git worktree add -q --detach /tmp/m origin/claude/v2 && git show origin/main:screener/wide.py > /tmp/wide_old.py && git show origin/main:screener/movers.py > /tmp/movers_old.py && git fetch -q --depth 1 origin gh-pages:gh-pages && git worktree add -q site gh-pages")
sys.path.insert(0, "/tmp/m")
import pandas as pd
from screener import data, wide, movers, groups
def old(n):
    s = importlib.util.spec_from_file_location(f"screener.{n}_old", f"/tmp/{n}_old.py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
OW, OM = old("wide"), old("movers")
D = json.loads(Path("site/dates.json").read_text())[0]
P = data.load_cache(Path("cache/ohlcv-krx.pkl.gz")); U = data.universe()
meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": r.mcap_eok} for r in U.itertuples()}; P = {k: d for k, d in P.items() if k in meta}
Y = {k: d for k, d in P.items() if len(d) < 300}
gm = groups.load_map(Path("cache/group_map.json")) or {"groups": {}, "stocks": {}}; G = {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()}
rep = json.loads(Path(f"site/reports/{D}.json").read_text()); near = [x["code"] for x in rep["near"]]
ses = pd.Timestamp(D); full = {k: d for k, d in P.items() if d.index[-1] == ses}
a = OW.build({k: d for k, d in full.items() if len(d) >= 260}, meta, D, G, near); b = wide.build(full, meta, D, G, near)
strip = lambda L: [x for x in L if "days" not in x]
print("## 기존 종목 그대로:", [a[i] == strip(b[i]) for i in range(3)], "흐름", len(a[0]), "→", len(b[0]), "거래적은", len(a[2]), "→", len(b[2]))
mo, mn = OM.build({k: d for k, d in full.items() if len(d) >= 260}, meta, D, G), movers.build(full, meta, D, G)
print("## 급등주", mo["n"], "→", mn["n"], "| 늘어난 줄", [[r[1], r[4]] for k in ("up", "val", "high", "low") for r in mn[k] if r[0] not in {x[0] for x in mo[k]}])
new = [x for x in b[0] if "days" in x]
print("## 새로 들어온 흐름", [(x["name"], x["days"], x["st"], x["close"], x["change_pct"], x["value_eok"], str(P[x["code"]].index[0])[:10]) for x in new])
print("## 거래 적은", [(x["name"], x["days"]) for x in b[2] if "days" in x])
days = sorted(P["005930"].index)[-20:]
first = {}
for d in days:
    L = wide.build({k: q for k, z in Y.items() if len(q := z[z.index <= d]) and q.index[-1] == d}, meta, str(d)[:10], G)[0]
    L = [x for x in L if "days" in x]
    for x in L: first.setdefault(x["code"], (x["name"], str(d)[5:10], x["days"], x["close"], round(float(P[x["code"]]["close"].iloc[-1]))))
    print("##", str(d)[:10], len(L), "새로", sum(x["new"] for x in L))
print("## 처음 잡힌 날(이름,날,거래일수,그날 종가,마지막 종가)", list(first.values()))
print("## 짧은 종목의 첫 봉", [(meta[k]["name"], len(d), str(d.index[0])[:10], k) for k, d in full.items() if len(d) < 260 and k[:4].isdigit() and int(k[:3]) < 280])
Path("test/out").mkdir(exist_ok=True); Path("test/out/wide.json").write_text(json.dumps({"wide": b[0], "thin": b[2], "bars": {k: v for k, v in b[3].items()}, "movers": mn}, ensure_ascii=False, default=float))
