"""12/29 장에서 가격 파일(12/28)의 자리마다 처음 닿은 시각 (조회 전용, 폰 기록과 맞춰 보려고)."""
import datetime as dt, json, subprocess
from concurrent.futures import ThreadPoolExecutor
subprocess.run("git fetch -q origin main && git worktree add -q /tmp/rc FETCH_HEAD", shell=True, check=True)
import sys; sys.path.insert(0, "/tmp/rc")
import kis
D = json.loads(subprocess.run("git fetch -q --unshallow origin cfdata 2>/dev/null; git fetch -q origin gh-pages; cat test/lv/levels.json", shell=True, capture_output=True, text=True).stdout)
c = kis.get_client(); day = dt.date(2026, 12, 29)
def rows(s):
    out = [("픽", s["alert"]["price"], s["alert"]["dir"], s["alert"]["label"])] if s["tier"] == "픽" and s.get("alert") else []
    f = s.get("flow")
    if f and f["state"] == "오늘 돌파": return out + [("자리", f["top"], "down", "돌파 자리")]
    if f: return out + [("자리", f["top"], "up", "뚫을 자리")] + ([("자리", f["sup"], "down", "지지")] if f.get("sup") else [])
    g = lambda k: next((x["price"] for x in s.get("lines") or [] if x["tf"] == "D" and x["kind"] == k), None)
    return out + [("자리", p, d, w) for p, d, w in ((g("resistance"), "up", "저항"), (g("support"), "down", "지지")) if p]
def one(kv):
    code, s = kv
    try: m = c.minute_day(code, day, pages=4)
    except Exception as e: return code, s["name"], None, [repr(e)[:60]]
    res = []
    for src, p, d, w in rows(s):
        if d == "up": t = m[m["high"] > p] if s["close"] <= p else m.iloc[:0]
        else: t = m[m["low"] <= p] if s["close"] > p else m.iloc[:0]
        res.append([src, w, p, d, t.index[0].strftime("%H:%M") if len(t) else None])
    return code, s["name"], (s.get("flow") or {}).get("state"), res
with ThreadPoolExecutor(6) as ex: R = list(ex.map(one, D["stocks"].items()))
import pathlib; pathlib.Path("test/out").mkdir(exist_ok=True)
pathlib.Path("test/out/touch-2026-12-29.json").write_text(json.dumps(R, ensure_ascii=False))
hit = [(n, st, x) for _, n, st, r in R for x in r if isinstance(x, list) and x[4]]
print("## 종목", len(R), "실패", sum(isinstance(r[3][0], str) for r in R if r[3]), "자리", sum(len(r[3]) for r in R), "닿음", len(hit))
for x in hit: print("##", x)
print("## 대한항공", [r for r in R if r[0] == "003490"])
