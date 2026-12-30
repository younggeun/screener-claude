"""배포 확인: 사이트 index.html 이 메인과 같은가. 조회만."""
import hashlib, subprocess, time, requests
subprocess.run("git fetch -q origin main", shell=True, check=True)
m = hashlib.sha256(subprocess.check_output(["git", "show", "FETCH_HEAD:docs/index.html"])).hexdigest()
for i in range(12):
    r = requests.get(f"https://screener-claude.pages.dev/?t={time.time()}", timeout=20); s = hashlib.sha256(r.content).hexdigest()
    if s == m: break
    time.sleep(8)
print("##", r.status_code, "같음" if s == m else "다름", m[:12], s[:12], "data-nowpx" in r.text)
