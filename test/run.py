"""한투 옛 날짜 수급이 시험에 쓸 만큼 온전한지 표본 확인 (저장은 안 함)."""
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pandas as pd

from kis.client import KisClient
from kis.invsnap import COLS

CODES = ["005930", "000150", "010120", "247540", "196170", "086520", "041460", "039980", "024950", "058650", "023410", "099440"]
DATES = [date(2016, 2, 26), date(2018, 6, 29), date(2020, 3, 31), date(2021, 6, 30), date(2022, 10, 31), date(2024, 6, 28), date(2026, 6, 30)]
PART = ["pension_fund_amt", "invtrust_amt", "securities_amt", "pe_fund_amt", "insurance_amt", "bank_amt"]
c, t0 = KisClient(), time.time()


def one(a):
    k, d = a
    try:
        return a, c.investor_detail(k, d)
    except Exception as e:  # noqa: BLE001
        return a, type(e).__name__ + str(e)[:80]


jobs = [(k, d) for d in DATES for k in CODES]
with ThreadPoolExecutor(4) as ex:
    got = list(ex.map(one, jobs))
sec = time.time() - t0
print("##", len(jobs), "번", f"{sec:.0f}초, 초당 {len(jobs) / sec:.2f}번, 한도 거절 {c.rate_hits}")
for d in DATES:
    x = [(k, v) for (k, dd), v in got if dd == d]
    err = [(k, v) for k, v in x if isinstance(v, str)]
    fr = [(k, v) for k, v in x if not isinstance(v, str) and len(v)]
    if not fr:
        print("##", d, "없음", err[:2]); continue
    a = pd.concat([v for _, v in fr])
    nz = a[(a.foreign_amt.fillna(0) != 0) | (a.inst_amt.fillna(0) != 0)]
    gap = (nz[[p for p in PART if p in nz]].sum(axis=1) - nz.inst_amt).abs()
    print("##", d, "종목", len(fr), "줄", len(a), "값 있는 줄", len(nz), "세부 빈칸", int(nz[list(COLS.values())].isna().sum().sum()),
          "연기금 0 아닌 줄", int((nz.pension_fund_amt != 0).sum()), "| 세부 합-기관 차 중앙", gap.median(), "최대", gap.max(),
          "| 첫날", str(a.index.min())[:10], "끝날", str(a.index.max())[:10], "| 없는 종목", [k for k, v in x if isinstance(v, str) or not len(v)], err[:1])
for d in (date(2015, 6, 30), date(2012, 6, 29), date(2008, 6, 30)):
    k, v = one(("005930", d))
    print("## 더 옛날", d, v if isinstance(v, str) else (len(v), v.tail(1)[list(COLS.values())].values.tolist()))
