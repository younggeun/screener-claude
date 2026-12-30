"""12/30 정규장 묶음 시세를 16시 전에 남기고, 15:30 봉이 조회 방법마다 어떻게 오는지 본다."""
import json, sys, datetime as dt
from pathlib import Path
sys.path.insert(0, ".")
import kis
from screener import data
c = kis.get_client(); now = lambda: dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
out = Path("test/out"); out.mkdir(exist_ok=True)
if now().time() < dt.time(15, 59):
    a = now(); q = c.multi_price(list(data.universe()["code"])); b = now()
    (out / "snap-1230.json").write_text(json.dumps({"from": str(a), "to": str(b), "bars": {k: [r["open"], r["high"], r["low"], r["close"], r["volume"]] for k, r in q.items()}}, separators=(",", ":")))
    print("##", a.time(), b.time(), len(q))
else:
    print("## 늦음", now().time())
d = now().date()
for code in ("005930", "000660", "373220", "247540", "042500"):
    for nm, f in (("day1530", lambda: c.minute_day(code, d, pages=1)), ("day1539", lambda: c.minute_day(code, d, until="153900", pages=1)),
                  ("today1530", lambda: c.minute_today(code, until="153000", pages=1)), ("today1539", lambda: c.minute_today(code, until="153900", pages=1))):
        try:
            m = f(); print("##", code, nm, len(m), [(str(i)[5:16], r["close"], r["volume"]) for i, r in m.tail(11).iterrows() if r["volume"] or i.strftime("%H:%M") >= "15:29"])
        except Exception as e:
            print("##", code, nm, type(e).__name__)
