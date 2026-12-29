"""배포된 사이트가 메인과 같은지."""
import hashlib, requests
b = requests.get("https://screener-claude.pages.dev/", timeout=30, headers={"Cache-Control": "no-cache"}).content
print("## 사이트", len(b), "같음", hashlib.sha256(b).hexdigest() == "7bc7d1818a6355074bc3df4c9611b7cc7a0a851767f789e2c858037dec2fd524")
