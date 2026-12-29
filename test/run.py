"""당일 분봉 조회가 15:30 종가를 주는지."""
import subprocess, sys
subprocess.run("git fetch -q origin main && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True); sys.path.insert(0, "/tmp/m")
import kis
from screener import closecheck as K
c = kis.get_client()
for k in K.CODES[:5]:
    m = c.minute_today(k, until="153000", pages=1); print("##", k, len(m), m.index[-1] if len(m) else "", m["close"].iloc[-1] if len(m) else "")
