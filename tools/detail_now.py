"""근거 숫자(snap/detail.json)와 종목별 차트 파일(cfonly/charts, Cloudflare 전용)만 지금 다시 만들기: 스캔이 남긴 일봉 캐시로, 한투·네이버 호출 없이.

  python -m tools.detail_now --out site --cache cache/ohlcv-krx.pkl.gz
마지막 스캔 날짜(dates.json 맨 앞)에 마지막 봉이 있는 종목만, RS는 스캔과 같은 방식(가중 수익률 백분위).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from screener import config as C, data, groups
from screener.indicators import weighted_return
from screener.scan import pct_rank


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--cache", default="cache/ohlcv-krx.pkl.gz")
    a = ap.parse_args()
    out = Path(a.out)
    date = json.loads((out / "dates.json").read_text())[0]
    ts = pd.Timestamp(date)
    prices = data.load_cache(Path(a.cache))
    live = {k: d.loc[:ts] for k, d in prices.items() if ts in d.index}
    live = {k: d for k, d in live.items() if len(d) >= C.MIN_CANDLES}
    rs = pct_rank(pd.Series({k: weighted_return(d["close"]) for k, d in live.items()}).dropna()).to_dict()
    groups.write_detail(out, live, rs, date)
    n = groups.write_charts(out.parent / "cfonly" / "charts", live)
    print(f"[detail_now] {date} · 캐시 {len(prices)}종목 → {len(live)}종목 저장 · 차트 파일 {n}개")
    if not live:
        raise SystemExit("캐시에 그날 봉이 없음")


if __name__ == "__main__":
    main()
