"""네이버 일봉이 과거 어디까지 오는지 확인 (연구용, 저장 안 함).  python -m tools.bars_depth"""
from __future__ import annotations

import gzip
import pickle
import random
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from screener import data

KNOWN = ["005930", "000660", "005380", "257720", "006800", "064260", "064400"]


def one(code: str, count: int = 10000):
    t = time.time()
    try:
        d = data._ohlcv_naver(code, count)
        return code, d, time.time() - t
    except Exception as e:  # noqa: BLE001
        return code, repr(e)[:80], time.time() - t


def main() -> None:
    have = pickle.load(gzip.open(Path(sys.argv[1]), "rb"))
    for c in KNOWN:
        _, d, s = one(c)
        if isinstance(d, str) or d.empty:
            print("DEP|", c, "실패", d if isinstance(d, str) else "빈 값")
            continue
        o = have.get(c)
        same = "-"
        if o is not None:                                 # 이미 받은 묶음과 겹치는 날의 종가가 같은가 (수정주가 기준)
            j = d.index.intersection(o.index)
            same = f"{(abs(d.loc[j, 'close'] / o.loc[j, 'close'] - 1) < .001).mean():.3f}/{len(j)}"
        jump = d["close"].pct_change().abs()
        print("DEP|", c, d.index[0].date(), len(d), "봉", f"{s:.1f}초", "종가 일치", same, "하루 31% 넘는 변화", int((jump > .31).sum()),
              "시고저 0", int((d[["open", "high", "low"]] <= 0).any(axis=1).sum()))
    codes = random.Random(1).sample(sorted(have), 200)
    t = time.time()
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, codes))
    ok = [d for _, d, _ in res if not isinstance(d, str) and not d.empty]
    size = len(gzip.compress(pickle.dumps(ok), 6))        # 지금 묶음과 같은 저장 방식의 크기
    rows = sum(map(len, ok))
    print("DEP| 용량: 표본", rows, "봉", round(size / 1e6, 1), "MB → 전체", len(have), "종목", round(size / len(ok) * len(have) / 1e6), "MB,",
          "지금 묶음", round(Path(sys.argv[1]).stat().st_size / 1e6), "MB")
    y = Counter(d.index[0].year for d in ok)
    print("DEP| 표본", len(ok), "/ 200", f"{time.time() - t:.0f}초", "시작 연도", dict(sorted(y.items())))
    for yr in range(2000, 2023, 2):
        print("DEP|", yr, "년 초에 이미 일봉이 있던 비율", round(sum(d.index[0].year < yr for d in ok) / len(ok), 2),
              "31% 넘는 변화 있는 종목", sum(bool((d.loc[str(yr):str(yr + 1), "close"].pct_change().abs() > .31).any()) for d in ok))


if __name__ == "__main__":
    main()
