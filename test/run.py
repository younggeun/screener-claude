"""kis.moodsnap 을 진짜 한투로 돌려 보고, 12/17~12/24 여섯 날을 채울 파일을 만든다."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from kis import moodsnap
from kis.client import KisClient
from kis.flowsnap import Once

names = json.loads(Path("test/names.json").read_text())
c = KisClient()
o = Once(c, "2026-12-24")
with ThreadPoolExecutor(4) as ex:
    list(ex.map(lambda k: o.investor(k), names))
print("## 종목", len(o.got), "세부 있음", o.hit, "없음", o.miss)
out = Path("test/out/v2")
for d in ("2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22", "2026-12-23", "2026-12-24"):
    print("##", moodsnap.save(out, c, o.got, names, d))
