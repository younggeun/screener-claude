"""코스닥 글로벌 50종목(과 이름 때문에 빠지던 5종목)을 넣은 12/28 스캔 비교. 게시·텔레그램 없음."""
import json, os, pickle, gzip, shutil, subprocess, sys, time
from pathlib import Path
V = {"둘다": "1818d9eac4096c60192d84efb0cb752bbbd1459c", "글로벌": "8ff0e3ebe406b1010762b07198e2b3fd73971110", "그대로": "8ff0e3ebe406b1010762b07198e2b3fd73971110~1"}; PUB = "ab26dd0"
sh = lambda c, **k: subprocess.run(c, shell=True, **k)
sh("git fetch -q origin claude/kosdaq-global gh-pages cfdata", check=True)
for t, r in V.items(): sh(f"git worktree add -q --detach '/tmp/w{t}' {r}", check=True)
def scan(tag, cache, env):
    Path(f"/tmp/{tag}/site").mkdir(parents=True); sh(f"git archive {PUB}~1 | tar -x -C /tmp/{tag}/site", check=True); t = time.time()
    r = sh(f"cd /tmp/w{tag} && python -u -m screener.scan --out /tmp/{tag}/site --cache {cache}/ohlcv-krx.pkl.gz", env={**os.environ, "PYTHONPATH": f"/tmp/w{tag}", **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for l in r.stdout.splitlines():
        if any(x in l for x in ("종목 목록", "정규장 봉]", "[quick]", "셋업 분석", "Error", "[wide]", "[movers]", "[heat]")) and "분봉으로 " not in l: print(f"## {tag}", l[:200], flush=True)
    print(f"## {tag} 끝 {r.returncode} {time.time()-t:.0f}초", flush=True)
shutil.copytree("cache", "/tmp/c0")
scan("둘다", "/tmp/c0", {"SCREENER_FRESH": "1", "SCREENER_REGULAR": "/tmp/none"})
px = pickle.load(gzip.open("/tmp/c0/ohlcv-krx.pkl.gz")); day = max(d.index[-1] for d in px.values())
Path("/tmp/bars.json").write_text(json.dumps({"date": str(day.date()), "bars": {k: d.iloc[-1][["open", "high", "low", "close"]].tolist() for k, d in px.items() if d.index[-1] == day}}))
for t in ("글로벌", "그대로"):
    shutil.copytree("/tmp/c0", f"/tmp/c{t}"); pickle.dump({k: d[d.index < day] for k, d in px.items()}, gzip.open(f"/tmp/c{t}/ohlcv-krx.pkl.gz", "wb"))
    scan(t, f"/tmp/c{t}", {"SCREENER_REGULAR": "/tmp/bars.json"})
D = f"reports/{day.date()}.json"; J = {t: json.loads(Path(f"/tmp/{t}/site/{D}").read_text()) for t in V}
J["올린것"] = json.loads(sh(f"git show {PUB}:{D}", stdout=subprocess.PIPE).stdout)
sys.path.insert(0, "/tmp/w둘다")
import pandas as pd
from screener import config as C, data
from screener.indicators import adr_pct
u = data.universe().set_index("code"); nm = u["name"].to_dict()
def leaders(codes):
    live = {k: px[k] for k in codes if k in px and len(px[k]) >= C.MIN_CANDLES and px[k].index[-1] == day}
    r = pd.DataFrame({k: {n: d["close"].iloc[-1] / d["close"].iloc[-1 - n] - 1 for n in (21, 63, 126)} for k, d in live.items()}).T; top = set()
    for n in r.columns: top |= set(r[n][r[n] >= r[n].quantile(1 - C.LEADER_TOP_PCT / 100)].index)
    return {k for k in top if adr_pct(live[k], 20) >= C.LEADER_ADR_MIN}
import FinanceDataReader as fdr
f = fdr.StockListing("KRX"); glob = set(f[f["Market"] == "KOSDAQ GLOBAL"]["Code"]); five = {"138040", "369370", "063570", "199730", "206400"}
S = {"둘다": set(u.index), "글로벌": set(u.index) - five, "그대로": set(u.index) - five - glob}; LD = {t: leaders(s) for t, s in S.items()}
P = J["그대로"]; n = lambda cs: [f"{nm.get(c, c)}" for c in cs]
print("## 그대로 = 올린 것?", {k: [x["code"] for x in P.get(k) or []] == [x["code"] for x in J["올린것"].get(k) or []] for k in ("picks", "watch", "near", "below", "wide", "strong", "thin", "past", "going", "started")}, "주도주 수", J["올린것"]["leaders"], P["leaders"], len(LD["그대로"]))
for t in ("글로벌", "둘다"):
    j = J[t]; print(f"## == {t}: 본 종목 {P['scanned']}→{j['scanned']} · 주도주 {P['leaders']}→{j['leaders']}(검산 {len(LD[t])}) · 새로 {n(sorted(LD[t]-LD['그대로']))} · 빠짐 {n(sorted(LD['그대로']-LD[t]))}")
    print("##    국면", {m: (P["regime"][m].get("state") or P["regime"][m].get("label"), j["regime"][m].get("state") or j["regime"][m].get("label"), {k: (v, j["regime"][m].get(k)) for k, v in P["regime"][m].items() if j["regime"][m].get(k) != v}) for m in P["regime"]})
    for k in ("picks", "watch", "near", "below", "wide", "strong", "thin", "past", "going", "started"):
        a, b = [x["code"] for x in P.get(k) or []], [x["code"] for x in j.get(k) or []]
        info = {x["code"]: x for x in j.get(k) or []}
        print(f"##    {k} {len(a)}→{len(b)} 들어옴 {[(nm.get(c, c), info[c].get('state') or info[c].get('action') or info[c].get('why')) for c in b if c not in a]} 나감 {n([c for c in a if c not in b])} 남은 것 순서 {'같음' if [c for c in a if c in b] == [c for c in b if c in a] else '바뀜'}")
    sc = {x["code"]: (x.get("score") or {}).get("total") for x in P["picks"]}; print("##    픽 점수", sc, {x["code"]: (x.get("score") or {}).get("total") for x in j["picks"]}, flush=True)
