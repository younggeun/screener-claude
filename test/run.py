"""12/30 18:10 스캔이 40분 넘게 안 끝남 → 같은 스캔을 사이트에 쓰지 않고 돌려 어디서 멈추는지 본다."""
import faulthandler, os, signal, subprocess, sys
subprocess.run("git fetch -q origin gh-pages:gh-pages && git worktree add -q /tmp/site gh-pages", shell=True, check=True)
code = """
import faulthandler, sys, time
faulthandler.dump_traceback_later(75, repeat=True, file=sys.stdout)
sys.argv = ["scan", "--out", "/tmp/site", "--cache", "cache/ohlcv-krx.pkl.gz"]
sys.path.insert(0, ".")
from pathlib import Path
from screener import scan
r = scan.run(Path("/tmp/site"), Path("cache/ohlcv-krx.pkl.gz"))
print("## 끝", str(r)[:300], flush=True)
"""
try:
    subprocess.run([sys.executable, "-u", "-c", code], timeout=420)
except subprocess.TimeoutExpired:
    print("## 7분 넘어 멈춤")
