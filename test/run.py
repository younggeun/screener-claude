"""장중 화면 (claude/v2 코드) 실제 값 + 미리보기 자료. 게시(메인)는 안 함. 저녁이면 --force 와 오늘 스캔을 뺀 날짜표로 '장중인 척'."""
import json, os, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
sh = lambda c, **k: subprocess.run(c, shell=True, check=True, **k)
sh("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD")
sh(f"cd /tmp/m && python -u -m screener.intraday --out {os.getcwd()}/cfonly --cache {os.getcwd()}/cache/ohlcv-krx.pkl.gz --force", env={**os.environ, "PYTHONPATH": "/tmp/m"})
sh("mkdir -p test/out && cp cfonly/intraday/now.json test/out/now.json && git fetch -q --depth 1 origin gh-pages:gh-pages && git worktree add -q site gh-pages && cp -r /tmp/m/docs/. site/")
t = f"{datetime.now(timezone(timedelta(hours=9))):%Y-%m-%d}"; f = Path("site/dates.json"); d = json.loads(f.read_text()); f.write_text(json.dumps([x for x in d if x != t])); print("## 날짜표", d[:2], "→", json.loads(f.read_text())[:2])
