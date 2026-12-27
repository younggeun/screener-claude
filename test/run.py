"""calsnap 을 실제 한투·DART 로 (gh-pages 12/24 기준)."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from kis import calsnap as S
from kis.client import KisClient

subprocess.run("git fetch -q --depth 1 origin gh-pages && git worktree add -q /tmp/site FETCH_HEAD", shell=True, check=True)
site, O = Path("/tmp/site"), Path("test/out/cal2")
for i in range(2):
    t = time.time()
    print("##", S.run(site, "2026-12-24", KisClient(), S.Dart(os.environ["DART_API_KEY"].strip())), round(time.time() - t), "초")
shutil.rmtree(O, ignore_errors=True)
shutil.copytree(site / "cal", O)
print("##", {p.name: p.stat().st_size // 1024 for p in O.iterdir()}, "예고", json.loads((O / "state.json").read_text())["plan"])
