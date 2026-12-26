"""일회용: 저녁 스캔과 같은 코드로 12/24 ETF 파일을 probe/ 에 만들어 본다."""
import time
from pathlib import Path

from screener import heat

t = time.time()
heat.run(Path("probe"), Path("probe"), "2026-12-24", {}, {}, {}, "2026-12-24")
print("CHK| 초", round(time.time() - t), [(str(p), p.stat().st_size) for p in Path("probe").rglob("*.json")])
