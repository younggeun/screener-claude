"""미리보기(위젯 시안 widget.html, 누르는 곳마다 다르게): 지금 사이트 자료 + 작업 중인 화면 + 가상 수급. 주소는 claude-test.screener-claude.pages.dev (실제 주소 아님)."""
import glob, json, pathlib, shutil, subprocess
subprocess.run("git fetch -q --depth 1 origin gh-pages && mkdir -p site && git archive FETCH_HEAD | tar -x -C site", shell=True, check=True)
P = pathlib.Path("site"); (P / "live").mkdir(exist_ok=True)
shutil.copy("test/preview/index.html", P / "index.html"); shutil.copy("test/preview/flow.json", P / "live/flow.json")
shutil.copy("test/preview/widget.html", P / "widget.html")
print("## 준비", len(glob.glob("site/**", recursive=True)), json.load(open("site/live/flow.json"))["at"])
