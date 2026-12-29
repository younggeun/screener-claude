"""장중 화면 미리보기만 (저장해 둔 test/out/now.json, 한투 조회 없음). 미리보기에서만 '오늘 자료' 조건을 풀어 자정 뒤에도 보임."""
import json, subprocess
from pathlib import Path
sh = lambda c: subprocess.run(c, shell=True, check=True)
sh("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD && mkdir -p cfonly/intraday && cp test/out/now.json cfonly/intraday/ && git fetch -q --depth 1 origin gh-pages:gh-pages && git worktree add -q site gh-pages && cp -r /tmp/m/docs/. site/")
t = json.loads(Path("test/out/now.json").read_text())["date"]; f = Path("site/dates.json"); f.write_text(json.dumps([x for x in json.loads(f.read_text()) if x < t]))
p = Path("site/index.html"); s = p.read_text(); a = "&&IN.date===new Date(Date.now()+324e5).toISOString().slice(0,10)"; assert s.count(a) == 1; p.write_text(s.replace(a, ""))
# 미리보기 다시 (좁은 폰 고침)
