"""15:40 종가 저장이 왜 실패했나: 오늘 분봉이 어떻게 오는지. 조회 몇 번만."""
import subprocess, sys, datetime as dt
subprocess.run("git fetch -q origin main && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/m")
import kis
from screener import closecheck as K
c = kis.get_client(); d = dt.date(2026, 12, 29); print("## 지금", dt.datetime.now(kis.client.KST).strftime("%T"))
for k in K.CODES[:4]:
    for u in ("153000", "153900"):
        for day in (d, dt.date(2026, 12, 28)):
            try:
                m = c.minute_day(k, day, until=u, pages=1); print("##", k, day, u, len(m), str(m.index[0])[11:16] if len(m) else "", str(m.index[-1])[11:16] if len(m) else "", m["close"].iloc[-1] if len(m) else "")
            except Exception as e: print("##", k, day, u, repr(e)[:150])
q = c.multi_price(list(K.CODES[:4])); print("## 묶음", {k: v["close"] for k, v in q.items()})
