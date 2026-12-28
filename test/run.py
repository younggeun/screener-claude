"""배포된 사이트가 메인과 같은지."""
import hashlib, requests
b = requests.get("https://screener-claude.pages.dev/", timeout=30, headers={"Cache-Control": "no-cache"}).content
print("## 사이트", len(b), "같음", hashlib.sha256(b).hexdigest() == "9ea9ffdda6cff125934a77b40e7df2f41ed9bf3f98dd08ff760ce3248184cd9c")
