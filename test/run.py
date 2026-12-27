"""지난 석 달 일정 한 번 받기 (6/1~12/23). 보호예수는 전에 받아 둔 것을 쓴다."""
import json
import subprocess
from datetime import date
from pathlib import Path

from kis import calsnap as S
from kis.client import KisClient

subprocess.run("git fetch -q --depth 1 origin gh-pages && git worktree add -q /tmp/site FETCH_HEAD && git show FETCH_HEAD:snap/2026-12-24.json > /tmp/snap.json && git show FETCH_HEAD:reports/2026-12-24.json > /tmp/rep.json", shell=True, check=True)
names = {k: v[0] for k, v in json.load(open("/tmp/snap.json"))["c"].items()}
c, a, b = KisClient(), date(2026, 6, 1), date(2026, 12, 23)
ev = S.kis_events(c.ksd, a, names, S.ours(json.load(open("/tmp/rep.json"))), end=b)
hol, d = set(), a
for _ in range(12):
    r = c.holidays(d)
    hol |= {x["date"] for x in r if not x["open"] and S.D(x["date"]).weekday() < 5}
    d = max(S.D(x["date"]) for x in r) + S.dt.timedelta(1)
    if d > b:
        break
Path("test/out/past.json").write_text(json.dumps({"ev": ev, "hol": sorted(hol)}, ensure_ascii=False))
print("##", len(ev), S.Counter(e[2] for e in ev), S.Counter(e[0][:7] for e in ev), sorted(hol), "조회", c.calls)

import os  # noqa: E402
import shutil  # noqa: E402
print("##", S.run(Path("/tmp/site"), "2026-12-24", c, S.Dart(os.environ["DART_API_KEY"].strip())))
shutil.rmtree("test/out/cal2")
shutil.copytree("/tmp/site/cal", "test/out/cal2")
