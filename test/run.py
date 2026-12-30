"""12/30 10:30 장중 화면 첫 확인: 사이트에 올라간 now.json 을 받아 저장. 조회만."""
import json, time, requests
from pathlib import Path
r = requests.get(f"https://screener-claude.pages.dev/intraday/now.json?t={time.time()}", timeout=20); d = r.json()
Path("test/out").mkdir(exist_ok=True); Path("test/out/now-1230-1030.json").write_text(json.dumps(d, ensure_ascii=False))
print("##", r.status_code, {k: d[k] for k in ("date", "at", "n", "index", "updown", "up_n")})
