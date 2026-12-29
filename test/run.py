"""장중 스캔 맛보기 (새 일봉으로 다시): 지금 값으로 분위기만. 게시 없음, 픽·흐름·기록은 안 건드림. 결과는 test/out/intraday.json"""
import json, subprocess, sys, time
from datetime import datetime
from pathlib import Path
T0 = T = time.time()
subprocess.run("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True); sys.path.insert(0, "/tmp/m")
import pandas as pd
from screener import config as C, data, movers, wide
from screener.day import KST
import kis
lap = {}
def step(n):
    global T
    lap[n] = round(time.time() - T, 1); T = time.time(); print("##", n, lap[n], flush=True)
c = kis.get_client(); ix = {}
for m in ("KOSPI", "KOSDAQ"):
    d = c.index_daily(m, 3)["close"]; ix[m] = [round(float(d.iloc[-1]), 2), round((d.iloc[-1] / d.iloc[-2] - 1) * 100, 2)]; day = d.index[-1]; prev = d.index[-2]
step("지수")
old = data.load_cache(Path("cache/ohlcv-krx.pkl.gz")); last = max(d.index[-1] for d in old.values()); u = data.universe(); meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": r.mcap_eok} for r in u.itertuples()}
step("일봉·종목 목록"); now = datetime.now(KST); q = c.multi_price([k for k in meta if k in old]); step("현재가")
live = {}
for k, r in q.items():
    o = old.get(k)
    if o is None or not r.get("volume") or None in (r["open"], r["high"], r["low"], r["close"], r["prev_close"]): continue
    b = o[o.index < day]
    if len(b) < C.MIN_CANDLES - 1 or (last == prev and (b.index[-1] != prev or abs(b["close"].iloc[-1] / r["prev_close"] - 1) >= .001)): continue
    live[k] = pd.concat([b, pd.DataFrame([{z: float(r[z]) for z in ("open", "high", "low", "close", "volume")}], index=[day])])
chg = {k: (q[k]["close"] / q[k]["prev_close"] - 1) * 100 for k in live}
gm = json.loads(Path("cache/group_map.json").read_text()); gn = {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()}
ds = f"{day:%Y-%m-%d}"; w, _, _, _ = wide.build(live, meta, ds, gn); mv = movers.build(live, meta, ds, gn)
ud = {m: [sum(chg[k] > 0 for k in live if meta[k]["market"] == m), sum(chg[k] == 0 for k in live if meta[k]["market"] == m), sum(chg[k] < 0 for k in live if meta[k]["market"] == m)] for m in ix}
by = {}
for k in live:
    if gn.get(k): by.setdefault(gn[k], []).append(k)
sec = sorted(([g, len(ks), round(float(pd.Series([chg[k] for k in ks]).median()), 2), sum(chg[k] > 0 for k in ks)] for g, ks in by.items() if len(ks) >= 5), key=lambda x: -x[2])
top = sorted(((k, float(q[k].get("value") or 0) or live[k]["close"].iloc[-1] * live[k]["volume"].iloc[-1]) for k in live), key=lambda x: -x[1])[:20]
step("계산")
brk = [[x["code"], x["name"], x["group"], x["close"], round(chg[x["code"]], 2), x["top"], x["new"]] for x in w if x["st"] == "오늘 돌파"]
Path("test/out").mkdir(exist_ok=True)
Path("test/out/intraday.json").write_text(json.dumps({"date": ds, "at": f"{now:%H:%M}", "cache_last": f"{last:%Y-%m-%d}", "prev": f"{prev:%Y-%m-%d}", "n": len(live), "index": ix, "updown": ud, "sectors": sec, "breaks": sorted(brk, key=lambda x: -x[4]), "near": sum(x["st"] == "뚫기 직전" for x in w), "slip": sum(x["st"] == "뚫었다 밀림" for x in w),
    "movers": mv, "value": [[k, meta[k]["name"], round(live[k]["close"].iloc[-1]), round(chg[k], 2), round(v / 1e8)] for k, v in top], "secs": lap | {"합계": round(time.time() - T0, 1)}, "calls": c.calls}, ensure_ascii=False, indent=0, default=float))
print("## 끝", round(time.time() - T0, 1), "초 · 종목", len(live), "· 캐시", last.date(), "전일", prev.date(), "· 상승/보합/하락", ud, "· 돌파", len(brk), "· 한투", c.calls, "거절", c.rate_hits)
