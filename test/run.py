"""invsnap 을 진짜 자료 40종목으로 + 한투가 오래된 날짜 수급도 주는지."""
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from kis import flowsnap as F
from kis import invsnap as I
from kis.client import KisClient

subprocess.run("git fetch -q --depth 1 origin gh-pages && git worktree add -q /tmp/site FETCH_HEAD", shell=True, check=True)
c, t0, out = KisClient(), time.time(), Path("/tmp/inv")
rep = json.load(open("/tmp/site/reports/2026-12-24.json"))
once = F.Once(c, "2026-12-24")
codes = [x["code"] for x in rep["wide"][:40]]
with ThreadPoolExecutor(4) as ex:
    list(ex.map(once.investor, codes))
print("##", I.save(out, once.got, "2026-12-24"), f"{time.time() - t0:.0f}초")
fs = sorted((out / "investor").glob("*.json"))
print("##", len(fs), fs[0].name, fs[-1].name, [len(json.loads(f.read_text())["c"]) for f in fs], fs[-1].stat().st_size, "바이트")
fl = {r["code"]: r for L in json.load(open("/tmp/site/flows/2026-12-24.json"))["lists"].values() for r in L}
x = json.loads(fs[-1].read_text())["c"]
same = [(k, v[1:4], [fl[k].get(z) for z in ("foreign_amt", "inst_amt", "pension_fund_amt")]) for k, v in x.items() if k in fl and not fl[k].get("est")]
print("## 사이트 순위와 대조", len(same), "다른 것", [s for s in same if [float(z) for z in s[1]] != s[2]][:5])
for d in (date(2026, 6, 30), date(2025, 12, 30), date(2024, 12, 30), date(2022, 12, 29)):
    try:
        y = c.investor_detail("005930", d)
        print("## 옛 날짜", d, len(y), str(y.index[0])[:10], str(y.index[-1])[:10], y.iloc[-1][["foreign_amt", "inst_amt", "pension_fund_amt"]].tolist())
    except Exception as e:
        print("## 옛 날짜", d, repr(e)[:150])
