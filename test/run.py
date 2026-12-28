"""스캔 속도와 결과 비교: claude/regular-close 로 12/28 스캔을 두 번 (게시·텔레그램 없음).
가 = 저장분 없이 분봉으로 되살림, 나 = 저장분 있음(가의 봉으로 만든 것) + 어제까지 맞는 캐시."""
import json, os, pickle, gzip, shutil, subprocess, sys, time
from pathlib import Path
sh = lambda c, **k: subprocess.run(c, shell=True, **k)
sh("git fetch -q origin claude/regular-close gh-pages cfdata && git worktree add -q /tmp/rc origin/claude/regular-close", check=True)
PUB = "ab26dd0"
def site(d):
    Path(d).mkdir(parents=True); sh(f"git archive {PUB}~1 | tar -x -C {d}", check=True)
def scan(tag, cache, env):
    site(f"/tmp/{tag}/site"); t = time.time()
    r = sh(f"cd /tmp/rc && python -u -m screener.scan --out /tmp/{tag}/site --cache {cache}/ohlcv-krx.pkl.gz", env={**os.environ, "PYTHONPATH": "/tmp/rc", **env}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for l in r.stdout.splitlines():
        if l.startswith(("[시간]", "[정규장", "[quick]", "[종가", "[한투]")) or "Error" in l: print(f"## {tag}", l[:230], flush=True)
    print(f"## {tag} 끝 {r.returncode} 전체 {time.time()-t:.0f}초", flush=True)
shutil.copytree("cache", "/tmp/c1")
scan("가", "/tmp/c1", {"SCREENER_FRESH": "1", "SCREENER_REGULAR": "/tmp/none"})
px = pickle.load(gzip.open("/tmp/c1/ohlcv-krx.pkl.gz")); day = max(d.index[-1] for d in px.values())
bars = {k: d.iloc[-1][["open", "high", "low", "close"]].tolist() for k, d in px.items() if d.index[-1] == day}
Path("/tmp/bars.json").write_text(json.dumps({"date": str(day.date()), "bars": bars}))
shutil.copytree("/tmp/c1", "/tmp/c2")
pickle.dump({k: d[d.index < day] for k, d in px.items()}, gzip.open("/tmp/c2/ohlcv-krx.pkl.gz", "wb"))
scan("나", "/tmp/c2", {"SCREENER_REGULAR": "/tmp/bars.json"})
for m in ("kis.flowsnap", "kis.calsnap", "kis.sectorsnap", "kis.histsnap"):
    t = time.time(); r = sh(f"cd /tmp/rc && timeout 400 python -m {m} --out /tmp/나/site", env={**os.environ, "PYTHONPATH": "/tmp/rc"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(f"## 뒤 {m} {time.time()-t:.0f}초 끝 {r.returncode}", flush=True)
g = lambda p: json.loads(sh(f"git show {PUB}:{p}", stdout=subprocess.PIPE).stdout)
D = f"reports/{day.date()}.json"; P = g(D); LP = json.loads(sh("git show origin/cfdata:levels/latest.json", stdout=subprocess.PIPE).stdout)
def diff(a, b, path="", out=None):
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in a.keys() | b.keys(): diff(a.get(k), b.get(k), f"{path}/{k}", out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)): diff(x, y, f"{path}/{x.get('code', i) if isinstance(x, dict) else i}", out)
    elif a != b: out.append((path, str(a)[:60], str(b)[:60]))
    return out
codes = lambda j, k: [x["code"] for x in j.get(k) or []]
for tag in ("가", "나"):
    j = json.loads(Path(f"/tmp/{tag}/site/{D}").read_text())
    for k in ("picks", "watch", "near", "below", "wide", "strong", "thin", "past", "going", "started"):
        print(f"## {tag} {k}: 올린 것 {len(codes(P,k))} · 지금 {len(codes(j,k))} · 종목과 순서 {'같음' if codes(P,k)==codes(j,k) else '다름'}")
    d = [x for x in diff(P, j) if x[0].split("/")[1] not in ("generated_at", "seconds", "price_source", "close_check", "source")]
    print(f"## {tag} 값 다른 곳 {len(d)}", d[:12])
    L = json.loads(Path(f"/tmp/{tag}/cfonly/levels/latest.json").read_text()); e = diff(LP["stocks"], L["stocks"])
    print(f"## {tag} 가격 파일: 종목 {len(LP['stocks'])}/{len(L['stocks'])} · 다른 곳 {len(e)}", e[:8], flush=True)
import FinanceDataReader as fdr
df = fdr.StockListing("KRX"); print("## 시장 구분", df["Market"].value_counts().to_dict())
x = df[~df["Market"].isin(["KOSPI", "KOSDAQ", "KONEX"])]; print("## 빠진 것", len(x), x[["Code", "Name"]].head(60).values.tolist())
