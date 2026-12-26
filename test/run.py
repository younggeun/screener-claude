"""2.0 예시 화면용 1년 흐름: VKOSPI(한투), VIX·환율·미국 10년·국고 3년(한투 또는 네이버). 날짜별 종가만."""
import json
from datetime import date, timedelta
from pathlib import Path

import requests

from kis.client import KisClient

c = KisClient()
out = {}
Q = "/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice"
END = date(2026, 12, 24)


def kis_index(code):
    r = {}
    e = END
    for _ in range(5):
        j, _ = c.get(Q, {"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": (e - timedelta(days=70)).strftime("%Y%m%d"),
                         "FID_INPUT_DATE_2": e.strftime("%Y%m%d"), "FID_PERIOD_DIV_CODE": "D"})
        L = [x for x in j.get("output2") or [] if x.get("stck_bsop_date")]
        r.update({x["stck_bsop_date"]: float(x["bstp_nmix_prpr"]) for x in L})
        e -= timedelta(days=71)
        if len(r) >= 250:
            break
    return r


def naver(path):
    r = {}
    for p in range(1, 7):
        L = requests.get(f"https://api.stock.naver.com/{path}?page={p}&pageSize=60", headers={"User-Agent": "Mozilla/5.0"}, timeout=15).json()
        for x in L:
            r[x["localTradedAt"][:10].replace("-", "")] = float(str(x["closePrice"]).replace(",", ""))
        if len(L) < 5:
            break
    return r


for k, f in {"vkospi": lambda: kis_index("0503"), "kospi": lambda: kis_index("0001"),
             "vix": lambda: naver("index/.VIX/price"), "usdkrw": lambda: naver("marketindex/exchange/FX_USDKRW/prices"),
             "us10y": lambda: naver("marketindex/bond/US10YT=RR/prices"), "kr3y": lambda: naver("marketindex/bond/KR3YT=RR/prices")}.items():
    try:
        r = f()
        out[k] = sorted(r.items())
        print("##", k, len(r), out[k][0], out[k][-1])
    except Exception as e:
        print("##", k, "실패", type(e).__name__)
Path("test/out/mood/year.json").write_text(json.dumps(out))
