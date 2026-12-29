"""지수 일봉으로 채운 값 = 목록 값? (늘 오는 업종 + 세 업종이 목록에 올 때까지)"""
import subprocess, sys
subprocess.run("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True); sys.path.insert(0, "/tmp/m")
import kis
from kis import client as K, sectorsnap as S
c = kis.get_client(); seen = {}; W = dict(K.KOSDAQ_OFTEN_MISSING); K.KOSDAQ_OFTEN_MISSING.clear()   # 채우기 끔 = 목록 값만
for _ in range(25):
    for x in c.sector_quotes("KOSDAQ"):
        if S.is_industry(x["code"], x["name"], "KOSDAQ"): seen[x["code"]] = x
    if set(W) <= set(seen): break
bad = 0
for k, x in seen.items():
    d = c.index_daily(k, 2); y = (float(d["close"].iloc[-1]), round((d["close"].iloc[-1] / d["close"].iloc[0] - 1) * 100, 2), float(d["value"].iloc[-1])); ok = abs(y[0] - x["close"]) < .01 and abs(y[1] - x["change_pct"]) <= .011 and abs(y[2] / x["value_mil"] - 1) < .01; bad += not ok
    if not ok or k in W: print("##", ok, x["code"], x["name"].encode("unicode_escape").decode()[:20], "list", x["close"], x["change_pct"], x["value_mil"], "daily", y)
print("## compared", len(seen), "bad", bad)
print("## missing three seen in list:", sorted(set(W) & set(seen)))
K.KOSDAQ_OFTEN_MISSING.update(W); print("## with fill", [len([x for x in c.sector_quotes("KOSDAQ") if S.is_industry(x["code"], x["name"], "KOSDAQ")]) for _ in range(8)])
