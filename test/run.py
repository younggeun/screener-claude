"""미리보기(위젯 시안 widget.html, 사이트 전체 색 규칙, 일정 달력의 매크로, 열쇠 잠금 2): 지금 사이트 자료 + 작업 중인 화면 + 가상 수급. 주소는 claude-test.screener-claude.pages.dev (실제 주소 아님)."""
import datetime as dt, glob, json, pathlib, re, shutil, subprocess, sys
sys.path.insert(0, "test")
from macro import macro
subprocess.run("git fetch -q --depth 1 origin gh-pages && mkdir -p site && git archive FETCH_HEAD | tar -x -C site", shell=True, check=True)
P = pathlib.Path("site"); (P / "live").mkdir(exist_ok=True)
shutil.copy("test/preview/index.html", P / "index.html"); shutil.copy("test/preview/flow.json", P / "live/flow.json")
shutil.copy("test/preview/widget.html", P / "widget.html")
shutil.copy("test/preview/widget.js", P / "widget.js")
shutil.copy("test/preview/_worker.js", P / "_worker.js")          # 열쇠 잠금 (cloudflare/gate)
cal = json.load(open(P / "cal/latest.json"))          # 공모주 예시 한 줄
cal["ipo"] = [["2027-01-05", "2027-01-06", "가나다테크(예시)", "", 10000, 12000, 0, "예시증권", "2027-01-14", ""]]
cal["mac"] = macro(dt.date(2026, 6, 1), dt.date(2027, 4, 9), cal["hol"])
print("## mac", len(cal["mac"]), json.dumps([x for x in cal["mac"] if x[0] > "2026-12-20"], ensure_ascii=False))
json.dump(cal, open(P / "cal/latest.json", "w"), ensure_ascii=False)
print("## 준비", len(glob.glob("site/**", recursive=True)), json.load(open("site/live/flow.json"))["at"])
import urllib.request, urllib.error                    # 앞서 올린 것이 잠겼는지 (이번 것은 이 뒤에 올라감)
def code(u, h={}):
    try: r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", **h}), timeout=20); return r.status, len(r.read())
    except urllib.error.HTTPError as e: return e.code, e.read()[:60].decode("utf-8", "ignore")
    except Exception as e: return type(e).__name__
T = "https://claude-test-0ysy.screener-claude.pages.dev"
for p in ("/", "/dates.json", "/reports/2026-12-30.json", "/widget.js", "/levels/latest.json", "/icons/icon-180.png"): print("## 시험", p, code(T + p, {"Accept": "text/html"} if p == "/" else {}))
print("## 가짜 열쇠", code(T + "/dates.json", {"Cookie": "gate=" + "0" * 12 + "." + "0" * 64}))
print("## 실제 사이트", code("https://screener-claude.pages.dev/dates.json"))
