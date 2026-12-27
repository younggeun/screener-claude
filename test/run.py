"""calsnap 을 실제 한투·DART 로 (gh-pages 12/24 기준)."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import faulthandler

from kis import calsnap as S
from kis.client import KisClient

subprocess.run("git fetch -q --depth 1 origin gh-pages && git worktree add -q /tmp/site FETCH_HEAD", shell=True, check=True)
print("## 사이트 받음", flush=True)
faulthandler.dump_traceback_later(75, exit=True)
G = KisClient.get


def timed(self, path, params, tr_cont=""):
    t = time.time()
    try:
        r = G(self, path, params, tr_cont)
        n = len(r[0].get("output1") or [])
    except Exception as e:
        n = repr(e)[:120]
        raise
    finally:
        print("##", path.rsplit("/", 1)[1], params.get("F_DT"), params.get("T_DT"), n, f"{time.time() - t:.1f}s", flush=True)
    return r


KisClient.get = timed
L = S.Dart.get
S.Dart.get = lambda self, p, **k: (print("## dart", p, k.get("page_no"), flush=True), L(self, p, **k))[1]
site, O = Path("/tmp/site"), Path("test/out/cal2")
for i in range(2):
    t = time.time()
    print("##", S.run(site, "2026-12-24", KisClient(), S.Dart(os.environ["DART_API_KEY"].strip())), round(time.time() - t), "초")
shutil.rmtree(O, ignore_errors=True)
shutil.copytree(site / "cal", O)
print("##", {p.name: p.stat().st_size // 1024 for p in O.iterdir()}, "예고", json.loads((O / "state.json").read_text())["plan"])
