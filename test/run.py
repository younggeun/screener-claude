"""한투 앱키가 지금 초당 몇 번까지 받아 주나 (조회 전용, 시세만)."""
import subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
subprocess.run("git fetch -q --depth 1 origin claude/regular-close && git worktree add -q /tmp/rc FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/rc")
import kis
from kis import client as M
from screener import closecheck as K
print("## 기본 간격", kis.get_client()._base_interval)
for rate in (2, 4, 8, 15, 18):
    c = M.KisClient(rate=rate); c.token(); n = 20 * min(rate, 10); t = time.time()
    with ThreadPoolExecutor(16) as ex:
        r = list(ex.map(lambda i: len(c.daily(K.CODES[i % 10], 3)), range(n)))
    s = time.time() - t
    print(f"## 요청 {rate}/초: {n}번 {s:.1f}초 = 실제 {n/s:.1f}/초 · 거절 {c.rate_hits} · 끝 간격 {c._interval:.3f} · 빈 답 {sum(x == 0 for x in r)}", flush=True)
    if c.rate_hits > 15: break
    time.sleep(3)
