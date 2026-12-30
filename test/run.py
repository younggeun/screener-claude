"""신규상장 칸 예시 화면용 자료 (12/29 저장된 일봉, 상장 60거래일 안 + 거래대금 충분). 한투 조회·게시 없음."""
import json, subprocess, sys
from pathlib import Path
subprocess.run("git fetch -q origin main && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/m")
import pandas as pd
from screener import data, scan, groups, config as C
D = "2026-12-29"; ses = pd.Timestamp(D)
U = data.universe(); meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": scan._mcap(r.mcap_eok)} for r in U.itertuples()}
gm = groups.load_map(Path("cache/group_map.json")) or {"groups": {}, "stocks": {}}; G = {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()}
P = data.load_cache(Path("cache/ohlcv-krx.pkl.gz")); R, B = [], {}
for k in data.newly_listed(ses) & set(P) & set(meta):
    d = P[k]; d = d[(d.volume > 0) & (d.index <= ses)]
    if not 1 <= len(d) <= 60 or d.index[-1] != ses: continue
    v = float((d.close * d.volume).iloc[-20:].mean())
    if v < (C.LIQ_KOSPI if meta[k]["market"] == "KOSPI" else C.LIQ_KOSDAQ): continue
    c, h1, c1, hi = float(d.close.iloc[-1]), float(d.high.iloc[0]), float(d.close.iloc[0]), float(d.high.max())
    st = "첫날 고가 돌파" if c > h1 else "최고가 근처" if c >= hi * .85 else "버티는 중" if c > c1 else "나머지"
    R.append({"code": k, "name": meta[k]["name"], "days": len(d), "h1": h1, "c1": c1, "hi": hi, "hid": str(d.high.idxmax())[:10], "first": str(d.index[0])[:10], "close": c,
              "change_pct": round((c / float(d.close.iloc[-2]) - 1) * 100, 1) if len(d) > 1 else None, "value_eok": round(v / 1e8), "mcap_eok": meta[k]["mcap_eok"], "group": G.get(k, ""), "st": st})
    B[k] = d[["open", "high", "low", "close"]].round().astype(int).to_numpy().tolist()
R.sort(key=lambda r: -r["value_eok"])
for s in ("첫날 고가 돌파", "최고가 근처", "버티는 중", "나머지"): print("##", s, [(r["name"], r["days"], r["close"], r["h1"], r["c1"], r["hi"]) for r in R if r["st"] == s])
Path("test/out/ipo.json").write_text(json.dumps({"date": D, "rows": R, "b": B}, ensure_ascii=False, allow_nan=False))
