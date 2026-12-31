"""미리보기(위젯 시안 widget.html, 사이트 전체 색 규칙, 일정 달력의 매크로): 지금 사이트 자료 + 작업 중인 화면 + 가상 수급. 주소는 claude-test.screener-claude.pages.dev (실제 주소 아님)."""
import datetime as dt, glob, json, pathlib, re, shutil, subprocess, sys
sys.path.insert(0, "test")
import requests
from macro import macro
subprocess.run("git fetch -q --depth 1 origin gh-pages && mkdir -p site && git archive FETCH_HEAD | tar -x -C site", shell=True, check=True)
P = pathlib.Path("site"); (P / "live").mkdir(exist_ok=True)
shutil.copy("test/preview/index.html", P / "index.html"); shutil.copy("test/preview/flow.json", P / "live/flow.json")
shutil.copy("test/preview/widget.html", P / "widget.html")
shutil.copy("test/preview/widget.js", P / "widget.js")
cal = json.load(open(P / "cal/latest.json"))          # 공모주 예시 한 줄
cal["ipo"] = [["2027-01-05", "2027-01-06", "가나다테크(예시)", "", 10000, 12000, 0, "예시증권", "2027-01-14", ""]]
cal["mac"] = macro(dt.date(2026, 6, 1), dt.date(2027, 4, 9), cal["hol"])
print("## mac", len(cal["mac"]), json.dumps([x for x in cal["mac"] if x[0] > "2026-12-20"], ensure_ascii=False))
json.dump(cal, open(P / "cal/latest.json", "w"), ensure_ascii=False)
print("## 준비", len(glob.glob("site/**", recursive=True)), json.load(open("site/live/flow.json"))["at"])
H = {"User-Agent": "Mozilla/5.0"}
for u in ("https://www.bok.or.kr/portal/singl/crncyPolicyDrcMtg/listYear.do?mtgSe=A&menuNo=200755&pYear=2027", "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"):
    try:
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", requests.get(u, headers=H, timeout=20).text))
        print("##", re.findall(r"\d+월 \d+일\(.\)", t)[:12] or re.findall(r"2027 FOMC Meetings.{0,420}", t))
    except Exception as e: print("##", type(e).__name__)
