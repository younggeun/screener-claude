"""고친 뒤: 코스닥 업종이 늘 21개인가, 채운 값이 목록 값과 같은가."""
import os, subprocess, sys, json
subprocess.run("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True); sys.path.insert(0, "/tmp/m")
import kis
from kis import client as K, sectorsnap as S, sectors
c = kis.get_client(); n = []; real = {}; fill = {}
for _ in range(10):
    q = c.sector_quotes("KOSDAQ"); k = [x for x in q if S.is_industry(x["code"], x["name"], "KOSDAQ")]; n.append((len(k), len({x["code"] for x in k})))
    for x in k:
        if x["code"] in K.KOSDAQ_OFTEN_MISSING: (fill if x["value_share_pct"] is None else real)[x["code"]] = x
print("## 업종 수(중복 없이)", n); print("## 목록에서 온 것", real); print("## 일봉으로 채운 것", fill)
r = S.sector_rows(c, "KOSDAQ")["sectors"]; print("## 표", len(r), [(x["name"], x["rank"], x["of"], x["tier"], x["change_pct"], x["r1d"]) for x in r if x["code"] in K.KOSDAQ_OFTEN_MISSING]); json.dumps(r)
print("## 코스피", len(S.sector_rows(c, "KOSPI")["sectors"]))
x = sectors.scan_context(["036010"], None, c); print("## 스캔용", {m: len(v) for m, v in x["markets"].items()}, x["map"])
