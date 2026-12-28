"""정규장 봉 되살리기(screener/regular.py, claude/regular-close)를 실제 시세로 (조회 전용)."""
import subprocess, sys, time, datetime as dt, random
subprocess.run("git fetch -q --depth 1 origin claude/regular-close && git worktree add -q /tmp/rc FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/rc")
import pandas as pd, kis
from screener import regular as R, closecheck as K, data
assert R.__file__.startswith("/tmp/rc") and kis.__file__.startswith("/tmp/rc")
c = kis.get_client(); uni = data.universe(); random.seed(7)
codes = random.sample(sorted(uni["code"]), 40)
print("## 종목 목록", len(uni))
t = time.time(); n0 = c.calls; same = tot = 0; bad = []
D = dt.date(2026, 12, 24)
for code in codes:
    d = c.daily(code, 8); d = d[d.index.date == D]
    if d.empty: continue
    d = d.iloc[-1]; g = R.from_minutes(c, code, D, float("inf"), float("-inf")); tot += 1   # 일부러 끝까지 훑기
    ok = g == (d["high"], d["low"], d["close"]); same += ok
    if not ok: bad.append((code, g, d["high"], d["low"], d["close"], int(d["volume"])))
print("## 12/24 지난 날로 검산: 같음", same, "/", tot, "다름", bad, "호출", c.calls - n0, f"{time.time()-t:.0f}초", flush=True)
S = pd.Timestamp("2026-12-28"); p = {}
for code in [*K.CODES, *codes[:25]]:
    d = c.daily(code, 3)
    if len(d) and d.index[-1] == S: p[code] = d[["open", "high", "low", "close", "volume"]].astype(float)
raw = {k: v.iloc[-1].tolist() for k, v in p.items()}
t = time.time(); n0 = c.calls; got = R.fix(p, S, c, {})
print("## 12/28 고치기", len(raw), "종목", got, "호출", c.calls - n0, f"{time.time()-t:.0f}초", "초당 거절", c.rate_hits)
for k in list(raw)[:14]: print("##", k, raw[k], "→", p[k].iloc[-1].tolist() if k in p else None)
print("## 고친 뒤 비교", K.against(c, S.date(), {k: p[k]["close"].iloc[-1] for k in K.CODES}))
