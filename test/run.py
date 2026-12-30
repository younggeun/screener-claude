"""신규상장 종목이 몇 개인지 세기 (12/29 저장된 일봉). 한투 조회·게시 없음. 수익 시험 아님."""
import json, subprocess, sys
from collections import Counter
from pathlib import Path
subprocess.run("git fetch -q origin main && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/m")
import pandas as pd
from screener import data, wide, scan, config as C
U = data.universe(); meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": scan._mcap(r.mcap_eok)} for r in U.itertuples()}
P = {k: d[d.volume > 0] for k, d in data.load_cache(Path("cache/ohlcv-krx.pkl.gz")).items() if k in meta}
ses = pd.Timestamp("2026-12-29"); ipo = data.newly_listed(ses); R = []
P = {k: d[d.index <= ses] for k, d in P.items()}
fl = {x["code"]: x["st"] for x in wide.build({k: d for k, d in P.items() if k in ipo and len(d)}, meta, "2026-12-29", {}, (), ipo)[0]}
for k in ipo & set(P):
    d = P[k]
    if not len(d) or len(d) >= 260 or d.index[-1] != ses: continue
    c = d.close; R.append(dict(n=meta[k]["name"], days=len(d), val=round(float((c * d.volume).iloc[-20:].mean() / 1e8)), cap=meta[k]["mcap_eok"],
        ok=bool((c * d.volume).iloc[-20:].mean() >= (C.LIQ_KOSPI if meta[k]["market"] == "KOSPI" else C.LIQ_KOSDAQ)),
        hi=round((c.iloc[-1] / d.high.max() - 1) * 100), d1=round((c.iloc[-1] / c.iloc[0] - 1) * 100), d1h=round((c.iloc[-1] / d.high.iloc[0] - 1) * 100), first=str(d.index[0])[:7], st=fl.get(k, "")))
f = pd.DataFrame(R).sort_values("days"); f["b"] = pd.cut(f.days, [0, 20, 60, 120, 260], labels=["~20일", "21~60", "61~120", "121~"])
print("## 전체", len(f), "거래대금 기준 넘음", int(f.ok.sum()), "기준", C.LIQ_KOSPI / 1e8, C.LIQ_KOSDAQ / 1e8, "흐름", int((f.st != "").sum()))
print("## 구간", f.groupby("b", observed=True).agg(n=("n", "size"), ok=("ok", "sum"), up=("d1", lambda s: int((s > 0).sum())), near=("hi", lambda s: int((s >= -15).sum()))).to_dict("index"))
print("## 첫날 종가보다 위", int((f.d1 > 0).sum()), "첫날 고가보다 위", int((f.d1h > 0).sum()), "최고가 15% 안", int((f.hi >= -15).sum()), "중앙값(첫날 종가 대비)", f.d1.median(), "(최고가 대비)", f.hi.median())
print("## 달별", dict(Counter(f["first"])))
g = f[(f.days <= 60)]
print("## 60일 안", [(r.n, r.days, r.val, r.d1, r.hi, r.st) for r in g.itertuples()])
