"""스캔 개선(claude/v2) 비교: 12/29 스캔을 지금 → 새것 → 지금 순으로. 같은 일봉·같은 정규장 봉·같은 업종 목록(한투가 부를 때마다 18/21개로 다르게 줘서 고정). 게시·텔레그램 없음."""
import gzip, json, os, pickle, shutil, subprocess, sys, time
from pathlib import Path
PUB = "9bd205fd"; V = {"지금1": "origin/main", "새것": "origin/claude/v2", "지금2": "origin/main"}
sh = lambda c, **k: subprocess.run(c, shell=True, **k)
sh("git fetch -q origin main:refs/remotes/origin/main claude/v2:refs/remotes/origin/claude/v2 gh-pages", check=True)
for t, r in V.items(): sh(f"git worktree add -q --detach /tmp/w{t} {r}", check=True)
for t in V:      # 세 벌에 똑같은 덧붙임: 업종 목록만 저장해 둔 것을 씀
    with open(f"/tmp/w{t}/kis/client.py", "a") as f: f.write('\n\nKisClient.sector_quotes = lambda self, market="KOSPI": [dict(x) for x in json.load(open("/tmp/pin.json"))[market.upper()]]\n')
sys.path.insert(0, "/tmp/w새것")
o = subprocess.run([sys.executable, "-c", "import kis, json; c = kis.get_client(); json.dump({m: c.sector_quotes(m) for m in ('KOSPI', 'KOSDAQ')}, open('/tmp/pin.json', 'w'))"], env={**os.environ, "PYTHONPATH": "."}); assert o.returncode == 0
import pandas as pd
from screener import data
px = pickle.load(gzip.open("cache/ohlcv-krx.pkl.gz")); day = max(d.index[-1] for d in px.values()); assert str(day.date()) == "2026-12-29", day
Path("/tmp/bars.json").write_text(json.dumps({"date": str(day.date()), "bars": {k: d.iloc[-1][["open", "high", "low", "close"]].tolist() for k, d in px.items() if d.index[-1] == day}}))
uni = list(data.universe()["code"]); miss = [c for c in uni if c not in px]; old = {k: d[d.index < day] for k, d in px.items()}; old = {k: d for k, d in old.items() if len(d)}
print("## 준비: 봉 없는 종목", len(miss), "저장 봉", sum(d.index[-1] == day for d in px.values()), flush=True)
W, LOG = {}, {}
def go(t):
    S, K = Path(f"/tmp/{t}/site"), Path(f"/tmp/{t}/cache"); S.mkdir(parents=True); sh(f"git archive {PUB}~1 | tar -x -C {S}", check=True); shutil.copytree("cache", K)
    with gzip.open(K / "ohlcv-krx.pkl.gz", "wb", compresslevel=1) as f: pickle.dump(old, f)
    if t == "새것": data.save_no_bars(K / "ohlcv-krx.pkl.gz", miss, day)          # 오후 저장 작업이 남기는 목록
    env = {**os.environ, "PYTHONPATH": f"/tmp/w{t}", "SCREENER_REGULAR": "/tmp/bars.json"}; at = time.strftime("%H:%M:%S", time.gmtime(time.time() + 9 * 3600)); T = time.time()
    def one(c, bg=False):
        p = subprocess.Popen(c, shell=True, cwd=f"/tmp/w{t}", env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        return p if bg else (p.communicate()[0], p.returncode)
    out, rc = one(f"python -u -m screener.scan --out {S} --cache {K}/ohlcv-krx.pkl.gz"); a = time.time() - T
    for l in out.splitlines():
        if any(x in l for x in ("[시간]", "[quick]", "[정규장 봉]", "Error", "[levels]")): print(f"## {t} {l[:190]}", flush=True)
    b = one(f"timeout 240 python -m kis.calsnap --out {S}", True) if t == "새것" else None
    for m in ("flowsnap", "sectorsnap", "histsnap") if b else ("flowsnap", "sectorsnap", "histsnap", "calsnap"):
        t0 = time.time(); o, r = one(f"python -m kis.{m} --out {S}"); print(f"## {t} {m} {time.time()-t0:.0f}초 rc={r}", flush=True)
    one(f"python -m tools.bo_stats --src {S} --json {S}/breakouts.json")
    if b: b.communicate(); print(f"## {t} calsnap rc={b.returncode}", flush=True)
    W[t] = {"시작": at, "rc": rc, "스캔": round(a), "전체": round(time.time() - T)}; print("##", t, W[t], flush=True)
for t in V: go(t)
def flat(x, p=""):
    if isinstance(x, dict):
        for k, v in x.items(): yield from flat(v, f"{p}/{k}")
    elif isinstance(x, list):
        yield f"{p}#", len(x)
        for i, v in enumerate(x): yield from flat(v, f"{p}[{i}]")
    else: yield p, x
def diff(a, b):
    A, B = Path(f"/tmp/{a}/site"), Path(f"/tmp/{b}/site"); r = {}
    fa, fb = ({str(f.relative_to(d)) for f in d.rglob("*") if f.is_file()} for d in (A, B))
    for f in sorted(fa ^ fb): r[f] = {"_": "한쪽에만 " + (a if f in fa else b)}
    for f in sorted(fa & fb):
        x, y = (A / f).read_bytes(), (B / f).read_bytes()
        if x == y: continue
        try: X, Y = dict(flat(json.loads(x))), dict(flat(json.loads(y)))
        except Exception: r[f] = {"_": "내용 다름"}; continue
        d = {k: [X.get(k), Y.get(k)] for k in X.keys() | Y.keys() if X.get(k) != Y.get(k)}
        if d: r[f] = d
    return r
import re
D, N, D2 = diff("지금1", "새것"), diff("지금1", "지금2"), diff("지금2", "새것"); kind = lambda k: re.sub(r"\[\d+\]", "[]", k)
R = lambda t: json.loads(Path(f"/tmp/{t}/site/reports/2026-12-29.json").read_text()); J = {t: R(t) for t in V}; J["올린것"] = json.loads(sh(f"git show {PUB}:reports/2026-12-29.json", stdout=subprocess.PIPE).stdout)
key = ("picks", "watch", "near", "below", "wide", "strong", "thin", "past", "going", "started"); lst = lambda j, k: [x["code"] for x in j.get(k) or []]
print("## 목록(순서까지) 지금1과 같은가"); [print("##   ", t, {k: (lst(J[t], k) == lst(J["지금1"], k), len(lst(J[t], k))) for k in key}, J[t].get("scanned"), J[t].get("leaders")) for t in J]
from collections import Counter
def show(n, d):
    print(f"## {n}: 다른 파일 {len(d)}")
    g = Counter(); ex = {}
    for f, v in d.items():
        for k, z in v.items(): q = (re.sub(r"\d{6}|\d{4}-\d\d-\d\d", "*", f), kind(k)); g[q] += 1; ex.setdefault(q, (f, k, z))
    for q, c in g.most_common(25): print("##   ", q, c, "예", str(ex[q])[:170])
show("지금1 vs 새것", D); show("지금1 vs 지금2 (저절로 바뀐 것)", N); show("지금2 vs 새것", D2)
only = {f: v for f in D if f not in N and f in D2 for v in [D[f]]}; show("새것만 다른 파일", only)
kn, kd = ({(f, kind(k)) for f, v in d.items() for k in v} for d in (N, D)); only = [(f, k) for f, k in kd - kn if f in D2 and any(kind(z) == k for z in D2[f])]; print("## 새것만 다른 칸", len(only)); [print("##   *", f, k, [(D[f][z], N.get(f, {}).get(z)) for z in D[f] if kind(z) == k][:2]) for f, k in sorted(only)]
nv = {(f, kind(k)) for d in (D, D2) for f, v in d.items() for k in v}; print("## 두 비교에서 한 번이라도 다른 칸 중 지금1-지금2 에는 없던 것", sorted(nv - kn))
Path("test/out").mkdir(exist_ok=True); cut = lambda d: {f: dict(list(v.items())[:40]) for f, v in list(d.items())[:300]}
Path("test/out/speed.json").write_text(json.dumps({"시간": W, "지금1-새것": cut(D), "지금1-지금2": cut(N), "지금2-새것": cut(D2)}, ensure_ascii=False, indent=0, default=str)); print("## 끝", W)
