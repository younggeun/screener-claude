"""배포 확인: 실제 사이트가 메인 화면과 같은가, 워커 예약 배포와 intraday 를 부를 수 있나(목록에 있는지만)."""
import hashlib, subprocess, time, urllib.request, json, os
subprocess.run("git fetch -q origin main", shell=True, check=True); w = hashlib.sha256(subprocess.check_output("git show FETCH_HEAD:docs/index.html", shell=True)).hexdigest()
get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"user-agent": "Mozilla/5.0", "cache-control": "no-cache"}), timeout=15).read()
for i in range(10):
    g = hashlib.sha256(get(f"https://screener-claude.pages.dev/?{time.time()}")).hexdigest()
    if g == w: break
    time.sleep(10)
print("## site same as main:", g == w, w[:8]); print("## dates", json.loads(get("https://screener-claude.pages.dev/dates.json"))[:2], "levels", json.loads(get("https://screener-claude.pages.dev/levels/latest.json"))["date"])
# 작은 차트 배포 확인
# 알림 서버: 연동 안 된 요청은 /v1/look 도 거절하나
import urllib.error
for m in ("GET", "POST"):
    try: print("## look", m, urllib.request.urlopen(urllib.request.Request("https://screener-alert.screener-83c803.workers.dev/v1/look", method=m, headers={"origin": "https://screener-claude.pages.dev", "user-agent": "Mozilla/5.0"}), timeout=15).status)
    except urllib.error.HTTPError as e: print("## look", m, e.code)
