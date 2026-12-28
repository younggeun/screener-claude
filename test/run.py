"""한투 오늘 봉: 다른 조회에 정규장 값이 있나, 지난 저녁 스캔 종가는 확정 종가였나 (조회 전용)."""
import datetime as dt, json
import kis
c = kis.get_client(); K = dt.timezone(dt.timedelta(hours=9)); day = dt.date(2026, 12, 28); Q = "/uapi/domestic-stock/v1/quotations/"
print("## 시각", dt.datetime.now(K).strftime("%m-%d %H:%M:%S"))
for code in ("005930", "000660", "042700", "035420"):
    p = c.price(code); print("## 현재가", code, p["price"], p["low"])
    j, _ = c.get(Q + "inquire-investor", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code}); print("## 투자자", json.dumps(j["output"][0], ensure_ascii=False)[:260])
    j, _ = c.get(Q + "investor-trade-by-stock-daily", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": "20261228", "FID_ORG_ADJ_PRC": "", "FID_ETC_CLS_CODE": ""})
    print("## 투자자 상세", json.dumps(j.get("output1"), ensure_ascii=False)[:500]); print("##   ", json.dumps(j["output2"][0], ensure_ascii=False)[:420])
    try: print("## 프로그램", json.dumps(c.program_daily_raw(code)[0], ensure_ascii=False)[:300])
    except Exception as e: print("## 프로그램 실패", repr(e)[:150])
for d, src in ((dt.date(2026, 12, 18), {'000500': 236500.0, '001450': 44100.0, '002990': 10200.0, '003490': 29600.0, '004990': 24850.0, '006110': 57200.0, '006340': 11040.0, '007810': 75500.0, '008930': 62100.0, '009420': 61800.0, '010120': 155200.0, '010280': 7980.0}), (dt.date(2026, 12, 21), {'000500': 237500.0, '001450': 44950.0, '003160': 31750.0, '003490': 29650.0, '004020': 30100.0, '004990': 25100.0})):
    n = 0
    for code, x in src.items():
        f = c.daily(code, 12); y = float(f[f.index.date == d]["close"].iloc[0]); n += x == y
        print("## 지난", d, code, x, y, "같음" if x == y else "다름")
