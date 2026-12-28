"""배포된 사이트가 메인과 같은지."""
import hashlib, requests
b = requests.get("https://screener-claude.pages.dev/", timeout=30, headers={"Cache-Control": "no-cache"}).content
print("## 사이트", len(b), "같음", hashlib.sha256(b).hexdigest() == "c5fbc1ecb8fe57b9fe22b841e2fde96a0ff5c5bb6a651cde4eb9ca0be1f40eaa", "영문 코드", b"[0-9A-Z]{6}$/.test" in b)
