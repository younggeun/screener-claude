"""배포된 사이트가 저장소와 같은지."""
import hashlib
from pathlib import Path

import requests

O = Path("test/out/site")
O.mkdir(parents=True, exist_ok=True)
for p in ("", "cal/latest.json"):
    r = requests.get("https://screener-claude.pages.dev/" + p, timeout=20, headers={"Cache-Control": "no-cache"})
    (O / (Path(p).name or "index.html")).write_bytes(r.content)
    print("##", p or "/", r.status_code, len(r.content), hashlib.sha256(r.content).hexdigest()[:12], flush=True)
# 다시 확인 eb09641b342bc8c34f739ac789215a381ac3f4b5
