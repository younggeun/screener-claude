"""현재가로 보기: claude/v2 의 장중 갱신을 진짜 시세로 한 번. 한투 87번쯤, 오늘 토큰 이어 씀. 사이트에는 안 올림."""
import subprocess, sys, time
from pathlib import Path
subprocess.run("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/m")
import kis
from screener import intraday
t = time.time(); r = intraday.run(Path("test/out"), Path("cache/ohlcv-krx.pkl.gz"), kis.get_client())
print("##", r and (r["date"], r["at"], r["n"], r["up_n"], len(r["up"])), {p.name: p.stat().st_size for p in Path("test/out/intraday").iterdir()}, round(time.time() - t))
