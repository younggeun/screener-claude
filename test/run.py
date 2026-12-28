"""오후 일봉 새로 맞추기(regular --refresh)를 실제로, 메인 캐시에서. 저장은 이 실행 안에서만."""
import gzip, os, pickle, subprocess, time
from collections import Counter
subprocess.run("git fetch -q origin claude/regular-close && git worktree add -q /tmp/rc FETCH_HEAD", shell=True, check=True)
R = lambda: pickle.load(gzip.open("cache/ohlcv-krx.pkl.gz")); a = R(); t = time.time(); root = os.getcwd()
r = subprocess.run(f"cd /tmp/rc && python -u -m screener.regular --refresh {root}/cache/ohlcv-krx.pkl.gz", shell=True, env={**os.environ, "PYTHONPATH": "/tmp/rc"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print("## 끝", r.returncode, f"{time.time()-t:.0f}초", *["\n## " + l[:200] for l in r.stdout.splitlines()[-6:]])
b = R(); print("## 앞", len(a), Counter(str(d.index[-1].date()) for d in a.values()).most_common(3), "뒤", len(b), Counter(str(d.index[-1].date()) for d in b.values()).most_common(3))
k = [c for c in a if c in b and a[c].index[-1] == b[c].index[-1]]
print("## 마지막 날 종가가 고쳐진 종목", sum(a[c]["close"].iloc[-1] != b[c]["close"].iloc[-1] for c in k), "/", len(k), "거래량", sum(a[c]["volume"].iloc[-1] != b[c]["volume"].iloc[-1] for c in k))
r = subprocess.run("cd /tmp/rc && python -u -m screener.regular --out /tmp/x.json", shell=True, env={**os.environ, "PYTHONPATH": "/tmp/rc"}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print("## 밤에 저장하면", r.returncode, r.stdout.splitlines()[-1][:200], os.path.exists("/tmp/x.json"))
