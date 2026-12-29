"""코스닥 업종 18개(지금) vs 21개(IT 서비스·건설·통신 포함): 최근 픽 점수·순서와 업종 등급이 어떻게 달라지나. 한투 조회 30번 안쪽."""
import json, subprocess, sys
from collections import Counter
from pathlib import Path
subprocess.run("git fetch -q origin main:refs/remotes/origin/main gh-pages && git worktree add -q --detach /tmp/m origin/main && mkdir /tmp/s && git archive FETCH_HEAD reports 2>/dev/null | tar x -C /tmp/s || (git fetch -q origin gh-pages && git archive FETCH_HEAD reports | tar x -C /tmp/s)", shell=True, check=True); sys.path.insert(0, "/tmp/m")
import kis
from kis import sectorsnap as S
from kis.sectors import asof
from screener import config as C
c = kis.get_client(); M = {"IT 서비스", "건설", "통신"}; q = {}
for _ in range(12):
    for x in c.sector_quotes("KOSDAQ"):
        if S.is_industry(x["code"], x["name"], "KOSDAQ"): q[x["name"]] = x["code"]
    if M <= set(q): break
print("## 업종", len(q), {n: q.get(n) for n in M}); assert M <= set(q)
cl = {n: c.index_daily(k, 190)["close"] for n, k in q.items()}; print("## 봉 수", {n: (len(s), str(s.index[-1].date())) for n, s in cl.items() if n in M}, min(map(len, cl.values())))
cl = {n: s for n, s in cl.items() if len(s) >= 22}; old = {n: s for n, s in cl.items() if n not in M}; pt = lambda t: C.SECTOR_PTS if t == "주도" else -C.SECTOR_PTS if t == "약세" else 0.0
out = []
for f in sorted(Path("/tmp/s/reports").glob("2026-*.json")):
    if "charts" in f.name: continue
    j = json.loads(f.read_text()); P = [x for x in j.get("picks") or [] if x.get("sector")]
    if not P: continue
    a, b = asof(old, j["date"]), asof(cl, j["date"]); print("##", j["date"], "픽", len(j["picks"]), "등급 바뀌는 업종", {n: (f"{a[n]['rank']}/{a[n]['of']} {a[n]['tier']}", f"{b[n]['rank']}/{b[n]['of']} {b[n]['tier']}") for n in a if a[n]["tier"] != b[n]["tier"]}, "세 업종", {n: f"{b[n]['rank']}위 {b[n]['tier']}" for n in M})
    L = []
    for x in j["picks"]:
        s = x.get("sector") or {}; n = s.get("name"); sc = x["score"]["total"] if isinstance(x["score"], dict) else x["score"]; now = s.get("tier"); new = now
        if x["market"] == "KOSDAQ" and n in b: new = b[n]["tier"]
        L.append((x["name"], sc, round(min(100, max(0, sc - pt(now) + pt(new))), 1)))
        if x["market"] == "KOSDAQ": print("##    ", x["name"], n, "저장", s.get("rank"), s.get("of"), now, "· 다시 계산 18개", a.get(n, {}).get("rank"), a.get(n, {}).get("tier"), "· 21개", b.get(n, {}).get("rank"), b.get(n, {}).get("tier"), "점수", L[-1][1:])
    print("##    순서", [x[0] for x in L], "→", [x[0] for x in sorted(L, key=lambda x: -x[2])])
days = cl["제약"].index[-60:]; ch = Counter(); tot = 0; mt = Counter()
for d in days:
    a, b = asof(old, d), asof(cl, d)
    for n in a: tot += 1; ch[(a[n]["tier"], b[n]["tier"])] += a[n]["tier"] != b[n]["tier"]
    for n in M: mt[(n, b[n]["tier"])] += 1
print("## 최근 60일: 업종×날", tot, "등급 바뀜", {f"{k[0]}→{k[1]}": v for k, v in ch.items() if v}); print("## 세 업종 등급(60일)", {f"{k[0]} {k[1]}": v for k, v in sorted(mt.items())})
mp = json.loads(Path("cache/sector_map.json").read_text()) if Path("cache/sector_map.json").exists() else {}; print("## 종목→업종 저장분", len(mp), "세 업종", [k for k, v in mp.items() if v.get("market") == "KOSDAQ" and v.get("sector") in M])
