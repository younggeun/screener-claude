"""시험 35 자료: 옛 공모가 (한투 pub-offer) 와 상장 첫날의 수정 안 한 종가. 순위·수익은 안 봄"""
import datetime as dt, json, pathlib, re, time
import kis
from kis import calsnap as cs
c, out, bad, a, t0 = kis.get_client(), {}, 0, dt.date(2015, 12, 1), time.time()
while a < dt.date(2026, 12, 31):
    b = min(a + dt.timedelta(days=45), dt.date(2026, 12, 31))
    try:
        for x in cs.split(lambda p, q: c.ksd("pub-offer", p, q), a, b, 40):
            out[x["sht_cd"]] = [x.get("isin_name"), x.get("fix_subscr_pri"), re.sub(r"\D", "", x.get("list_dt") or "")]
    except Exception as e:
        bad += 1; print(a, repr(e)[:200])
        if bad > 3: break
    a = b + dt.timedelta(days=1)
print("받음", len(out), "실패", bad, f"{time.time()-t0:.0f}초", list(out.items())[:2], list(out.items())[-2:])
miss = 0
for k, v in out.items():
    if time.time() - t0 > 420: print("시간 다 됨"); break
    if len(v[2]) != 8 or not v[1]: continue
    d = dt.date(int(v[2][:4]), int(v[2][4:6]), int(v[2][6:]))
    try:
        r = c.daily(k, 5, adjusted=False, start=d, end=d + dt.timedelta(days=6)); v += [str(r.index[0].date()), float(r["open"].iloc[0]), float(r["close"].iloc[0])]
    except Exception as e: miss += 1; miss < 4 and print(k, repr(e)[:150])
print("첫날 값", sum(len(v) > 3 for v in out.values()), "못 받음", miss)
pathlib.Path("test/out/ipo-price.json").write_text(json.dumps(out, ensure_ascii=False))
