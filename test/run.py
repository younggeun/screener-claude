"""20:00 뒤 한투 오늘 봉이 정규장 값으로 돌아오나 (조회 전용)."""
import datetime as dt
import kis
c = kis.get_client(); K = dt.timezone(dt.timedelta(hours=9)); day = dt.date(2026, 12, 28)
CODES = ("005930", "000660", "373220", "005380", "035420", "042700", "247540", "196170", "086520", "028300")
print("## 시각", dt.datetime.now(K).strftime("%m-%d %H:%M:%S"))
q = c.multi_price(list(CODES)); ok = 0
for code in CODES:
    d = c.daily(code, 2).iloc[-1]; m = c.minute_day(code, day)
    a = [int(d[k]) for k in ("open", "high", "low", "close")]; b = [int(q[code][k]) for k in ("open", "high", "low", "close")]
    s = [int(x) for x in (m["open"].iloc[0], m["high"].max(), m["low"].min(), m["close"].iloc[-1])]
    ok += a == s and b == s
    print("##", code, "일봉", a, "묶음", b, "분봉", s, m.index[-1].strftime("%H:%M"), "같음" if a == b == s else "다름", flush=True)
print("## 모두 같은 종목", ok, "/", len(CODES))
print("## 지수", {m: c.index_daily(m, 2)["close"].tolist() for m in ("KOSPI", "KOSDAQ")})
