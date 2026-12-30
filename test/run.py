"""배포 확인 + 장중 자료 확인: 사이트 index.html 이 메인과 같은가, flow.json·now.json 이 오늘 것인가. 조회만."""  # 108번 확인
import hashlib, json, subprocess, time, requests
B = "https://screener-claude.pages.dev/"
subprocess.run("git fetch -q origin main", shell=True, check=True)
m = hashlib.sha256(subprocess.check_output(["git", "show", "FETCH_HEAD:docs/index.html"])).hexdigest()
for i in range(12):
    r = requests.get(f"{B}?t={time.time()}", timeout=20); s = hashlib.sha256(r.content).hexdigest()
    if s == m: break
    time.sleep(8)
print("##", r.status_code, "같음" if s == m else "다름", "miniFill0" in r.text)
n = requests.get(f"{B}intraday/now.json?t={time.time()}", timeout=20).json(); f = requests.get(f"{B}intraday/flow.json?t={time.time()}", timeout=20)
print("## now", n["date"], n["at"], n["n"], n["up_n"], len(n["up"]), "flow", f.status_code)
if f.ok and f.headers["content-type"].startswith("application/json"):
    f = f.json(); print("##", f["date"], f["at"], len(f["wide"]), len(f["px"]), {c: f["px"].get(c, [])[:2] for c in ("036710", "028050", "236200", "003490", "437730")})
