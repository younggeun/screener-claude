"""백테스트 재료를 고정한다: 종목 목록과 지수 일봉을 lab/ 파일에서 읽게 바꿈. 같은 데이터로 다시 재면 같은 숫자가 나오게.

만들기: python -m tools.frozen lab   (네이버에서 한 번 받아 저장, .github/workflows/lab-data.yml)
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

from screener import data

INDEX = ("KOSPI", "KOSDAQ")
_live = data.ohlcv


def install(d: Path) -> None:
    u = pd.read_csv(d / "universe.csv", dtype={"code": str})
    ix = {k: pd.read_csv(d / f"{k}.csv.gz", index_col=0, parse_dates=True) for k in INDEX}
    data.universe = lambda: u.copy()
    data.ohlcv = lambda symbol, count=300: ix[symbol].iloc[-count:].copy() if symbol in ix else _live(symbol, count)
    print(f"[frozen] 고정 데이터: 종목 {len(u)} · 지수 마지막 날 {ix['KOSPI'].index[-1].date()}")


def save(d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    data.universe().to_csv(d / "universe.csv", index=False)
    for k in INDEX:
        data.ohlcv(k, 3000).to_csv(d / f"{k}.csv.gz")


if __name__ == "__main__":
    save(Path(sys.argv[1]))
