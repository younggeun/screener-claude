"""흐름에 있지만 저녁마다 수급을 안 받던 종목 (12/24) 의 투자자별 30일. 예시 화면용."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from kis.client import KisClient

c = KisClient()
t = time.time()


def one(k):
    try:
        d = c.investor_detail(k, date(2026, 12, 24))
        return k, {"d": str(d.index[-1])[:10], "close": d["close"].tolist(),
                   **{w: d[f].fillna(0).astype(int).tolist() for w, f in (("foreign", "foreign_amt"), ("pension", "pension_fund_amt"), ("invtrust", "invtrust_amt"))}}
    except Exception as e:  # noqa: BLE001
        return k, type(e).__name__


with ThreadPoolExecutor(4) as ex:
    r = dict(ex.map(one, json.loads(Path("test/miss.json").read_text())))
Path("test/out/mood/miss.json").write_text(json.dumps(r))
print("## 종목", len(r), "실패", sum(isinstance(v, str) for v in r.values()), "걸린 초", round(time.time() - t))
