"""실제 사이트가 main 과 같은지, 장중 자료 시각. 조회만."""
import hashlib, subprocess, time, requests
subprocess.run("git fetch -q origin main", shell=True, check=True)
want = hashlib.sha256(subprocess.run("git show origin/main:docs/index.html", shell=True, check=True, capture_output=True).stdout).hexdigest()
U = "https://screener-claude.pages.dev"
for i in range(6):
    b = requests.get(f"{U}/?t={time.time()}", timeout=20).content; same = hashlib.sha256(b).hexdigest() == want
    print("## 사이트", len(b), "main 과 같음", same, "신규상장", "신규상장".encode() in b)
    if same: break
    time.sleep(8)
r = requests.get(f"{U}/intraday/now.json?t={time.time()}", timeout=20)
print("## 장중", r.status_code, {k: r.json().get(k) for k in ("date", "at", "n")} if r.ok and "json" in r.headers.get("content-type", "") else r.headers.get("content-type"))
