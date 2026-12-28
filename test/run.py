"""장 마감 뒤 한투 '오늘 봉'이 언제·어떤 값인지 (조회 전용, 시세만)."""
import datetime as dt, json, time
from pathlib import Path
import kis
c = kis.get_client()
now = lambda: dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
CODES = ("005930", "000660", "373220", "005380", "035420", "042700", "247540", "196170", "086520", "028300")
print("## 시각", now().strftime("%m-%d %H:%M:%S"))
Q = "/uapi/domestic-stock/v1/quotations/"
j, _ = c.get(Q + "inquire-daily-itemchartprice", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "000660", "FID_PERIOD_DIV_CODE": "D",
     "FID_ORG_ADJ_PRC": "0", "FID_INPUT_DATE_1": "20261222", "FID_INPUT_DATE_2": "20261228"})
print("## 일봉 요약칸", json.dumps(j.get("output1"), ensure_ascii=False)); print("## 일봉 첫 줄", json.dumps(j["output2"][0], ensure_ascii=False))
j, _ = c.get(Q + "inquire-price", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "000660"}); print("## 현재가", json.dumps(j["output"], ensure_ascii=False))
j, _ = c.get(Q + "intstock-multprice", {"FID_COND_MRKT_DIV_CODE_1": "J", "FID_INPUT_ISCD_1": "000660"}); print("## 묶음", json.dumps(j["output"], ensure_ascii=False))
rows, hour = [], "200000"
for _ in range(3):
    j, _ = c.get(Q + "inquire-time-dailychartprice", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "000660", "FID_INPUT_HOUR_1": hour,
         "FID_INPUT_DATE_1": "20261228", "FID_PW_DATA_INCU_YN": "Y", "FID_FAKE_TICK_INCU_YN": ""})
    g = [b for b in j.get("output2", []) if b.get("stck_bsop_date") == "20261228"]
    if not g: break
    rows += g; f = min(b["stck_cntg_hour"] for b in g)
    if f <= "152000": break
    hour = (dt.datetime.strptime(f, "%H%M%S") - dt.timedelta(minutes=1)).strftime("%H%M%S")
late = sorted({(b["stck_cntg_hour"], b["stck_prpr"], b["cntg_vol"]) for b in rows if b["stck_cntg_hour"] >= "151900"})
print("## 15:19 뒤 분봉", len(late), late[:6], "...", late[-6:])
for day in (dt.date(2026, 12, 23), dt.date(2026, 12, 24), dt.date(2026, 12, 28)):
    print("## 날", day)
    for code in CODES:
        d = c.daily(code, 6); d = d[d.index.date == day].iloc[-1]
        m = c.minute_day(code, day)
        s = {"o": m["open"].iloc[0], "h": m["high"].max(), "l": m["low"].min(), "c": m["close"].iloc[-1], "v": m["volume"].sum()}
        print(code, "일봉", [int(d[k]) for k in ("open", "high", "low", "close", "volume")], "분봉", [int(s[k]) for k in "ohlcv"], m.index[-1].strftime("%H:%M"),
              "같음" if all(d[a] == s[b] for a, b in (("open", "o"), ("high", "h"), ("low", "l"), ("close", "c"))) else "다름", flush=True)
