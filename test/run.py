"""시험 내용은 여기에. 다음 시험은 이 파일을 바꿔 쓴다 (지난 것은 커밋 기록에 남는다)."""
import json
from pathlib import Path

from kis.client import KisClient

p = KisClient().price("005930").get("price")
print("## 삼성전자", p)
Path("test/out/check.json").write_text(json.dumps({"005930": p}))
