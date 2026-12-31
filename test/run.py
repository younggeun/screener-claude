"""미리보기(Re-birth 참고 칸·태그·버튼 둘, 위젯 시안 widget.html, 사이트 전체 색 규칙, 일정 달력의 매크로): 지금 사이트 자료 + 작업 중인 화면 + 가상 수급. 주소는 claude-test.screener-claude.pages.dev (실제 주소 아님)."""
import datetime as dt, glob, json, pathlib, re, shutil, subprocess, sys
sys.path.insert(0, "test")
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

from screener import data, groups, rebirth
f = next(p for p in pathlib.Path("cache").glob("*.gz") if "ohlcv" in p.name or "price" in p.name or "bars" in p.name)
px = data.load_cache(f); day = json.load(open(P / "dates.json")); day = sorted(day if isinstance(day, list) else day["dates"])[-1]
rp = P / f"reports/{day}.json"; rep = json.load(open(rp)); sn = json.load(open(P / f"snap/{day}.json"))["c"]
gm = groups.load_map(pathlib.Path("cache/group_map.json")) or {"groups": {}, "stocks": {}}
cap = {x["code"]: x for k in ("wide", "strong", "thin") for x in rep[k]}
mp = json.load(open(P / "snap/map.json"))["c"]
meta = {k: {"name": sn[k][0], "market": "", "mcap_eok": mp.get(k, [0, None])[1]} for k in sn}
live = {k: d for k, d in px.items() if k in meta}
rep["alive"], b = rebirth.build(live, meta, day, {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()})
w = json.load(open(P / "snap/wide.json")); w["b"] = b | w["b"]; json.dump(w, open(P / "snap/wide.json", "w"), separators=(",", ":")); json.dump(rep, open(rp, "w"), ensure_ascii=False)
bad = [(k, round(float(live[k]["close"].iloc[-1])), sn[k][1]) for k in live if str(live[k].index[-1])[:10] == day and abs(float(live[k]["close"].iloc[-1]) / sn[k][1] - 1) > .001]
print("## alive", f, day, len(live), "살아나는", len(rep["alive"]), "업종 3+", sum(x["mates"] >= 3 for x in rep["alive"]), "종가 다름", len(bad), bad[:5])
pathlib.Path("test/out/alive.json").write_text(json.dumps({"date": day, "alive": rep["alive"], "b": b}, ensure_ascii=False, separators=(",", ":")))
