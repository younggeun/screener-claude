"""12/30 저녁 스캔 앞부분(일봉 받기 → 정규장 봉 맞추기)을 고친 코드로 미리 돌려 본다 (2). 사이트에는 아무것도 안 쓴다."""
import json, sys, datetime as dt
from pathlib import Path
sys.path.insert(0, ".")
import kis
from screener import data, scan
c = kis.get_client(); d = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
snap = json.load(open("test/out/snap-1230.json"))["bars"]
uni = list(data.universe()["code"]); miss = [x for x in uni if x not in snap]
print("## 목록", len(uni), "저장분에 없음", len(miss), miss[:5])
q = c.multi_price(miss); print("## 묶음 조회로 다시", len(q))
has = 0
for x in [*miss[:8], "005930", "236200"]:
    m = c.minute_day(x, d, until="153900", pages=1); l = m.index[-1]; has += l.strftime("%H:%M") >= "15:30"
    print("##", x, l.strftime("%H:%M"), float(m["close"].iloc[-1]), int(m["volume"].iloc[-1]), "지금", (q.get(x) or {}).get("close"))
class Stop(Exception): pass
def stop(prices, cache):
    s = {k: v for k, v in prices.items() if v.index[-1].date() == d}
    diff = [(k, float(v["close"].iloc[-1]), snap[k][3]) for k, v in s.items() if k in snap and snap[k][4] and float(v["close"].iloc[-1]) != snap[k][3]]
    print("## 오늘 봉", len(s), "저장분과 다름", len(diff), diff[:5])
    rest = {k: [float(v.iloc[-1][f]) for f in ("open", "high", "low", "close")] for k, v in s.items() if k not in snap}
    print("## 저장분에 없던", len(rest), list(rest.items())[:6]); Path("test/out/rest-1230.json").write_text(json.dumps(rest)); raise Stop
data.save_cache = stop
try:
    scan.run(Path("/tmp/site"), Path("cache/ohlcv-krx.pkl.gz"))
except Stop:
    print("## 끝")
except Exception as e:
    print("## 멈춤", type(e).__name__, str(e)[:300])
