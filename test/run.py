"""한투 접속 확인(kis/reach.py)을 진짜 컴퓨터에서: 되는 주소는 바로, 막힌 주소는 시간 안에 포기.
작업 다시 부르기 권한도 확인 (메인 scan.yml 을 auto 로: 오늘 결과가 있어 바로 끝남)."""
import subprocess, sys, time
for name, a in (("한투", []), ("막힌 주소", ["--url", "https://10.255.255.1", "--limit", "45"])):
    t = time.time(); r = subprocess.run([sys.executable, "-m", "kis.reach", *a], capture_output=True, text=True)
    print("##", name, r.returncode, f"{time.time()-t:.1f}s", r.stdout.replace("\n", " / "), r.stderr[-200:])
r = subprocess.run("gh workflow run scan.yml --repo younggeun/screener-claude --ref main -f auto=true", shell=True, capture_output=True, text=True)
print("## 다시 부르기", r.returncode, r.stdout, r.stderr[:200])
