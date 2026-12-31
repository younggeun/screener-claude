"""미리보기(위젯 시안 widget.html, 사이트 전체 색 규칙 2): 지금 사이트 자료 + 작업 중인 화면 + 가상 수급. 주소는 claude-test.screener-claude.pages.dev (실제 주소 아님)."""
import glob, json, pathlib, shutil, subprocess
subprocess.run("git fetch -q --depth 1 origin gh-pages && mkdir -p site && git archive FETCH_HEAD | tar -x -C site", shell=True, check=True)
P = pathlib.Path("site"); (P / "live").mkdir(exist_ok=True)
shutil.copy("test/preview/index.html", P / "index.html"); shutil.copy("test/preview/flow.json", P / "live/flow.json")
shutil.copy("test/preview/widget.html", P / "widget.html")
shutil.copy("test/preview/widget.js", P / "widget.js")
cal = json.load(open(P / "cal/latest.json"))          # 공모주 예시 한 줄
cal["ipo"] = [["2027-01-05", "2027-01-06", "가나다테크(예시)", "", 10000, 12000, 0, "예시증권", "2027-01-14", ""]]
json.dump(cal, open(P / "cal/latest.json", "w"), ensure_ascii=False)
print("## 준비", len(glob.glob("site/**", recursive=True)), json.load(open("site/live/flow.json"))["at"])
