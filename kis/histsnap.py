"""MCP 도구가 쓸 과거 일봉(지수·미국 지수·환율)을 미리 받아 사이트에 둔다.

  python -m kis.histsnap --out site      → site/data/hist.json
이 키는 초당 ~2건만 받아 줘서, 지수 300일치(7번)·미국 260일치(20번)를 도구가 처음 부를 때마다 받으면 느리다.
야간 스캔 때 한 번 받아 두면 도구는 최근 며칠분만 한 번씩 받아 이어 붙인다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd

from .client import KST, KisClient, KisError

INDEX = ("KOSPI", "KOSDAQ")
GLOBAL = ("SPX", "COMP", "NDX", ".DJI", "FX@KRW")
INDEX_BARS, GLOBAL_BARS = 300, 260
COLS = ("open", "high", "low", "close", "volume")


def pack(df: pd.DataFrame) -> dict:
    """{"date": [...], "open": [...], ...} — 숫자는 소수 넷째 자리까지."""
    d = {"date": [x.strftime("%Y-%m-%d") for x in df.index]}
    for c in COLS:
        if c in df:
            d[c] = [None if pd.isna(v) else round(float(v), 4) for v in df[c]]
    return d


def unpack(d: dict) -> pd.DataFrame:
    df = pd.DataFrame({c: d[c] for c in COLS if c in d}, index=pd.to_datetime(d["date"]), dtype=float)
    df.index.name = "date"
    return df


def build(c: KisClient) -> dict:
    out = {"made": dt.datetime.now(KST).isoformat(timespec="seconds"), "index": {}, "global": {}}
    for m in INDEX:
        out["index"][m] = pack(c.index_daily(m, INDEX_BARS))
    for s in GLOBAL:
        try:
            out["global"][s] = pack(c.global_daily(s, GLOBAL_BARS))
        except KisError as e:                  # 하나 실패해도 나머지는 저장 (도구는 없으면 직접 받음)
            print(f"{s} 실패: {e.msg_cd}", file=sys.stderr)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    a = ap.parse_args(argv)
    c = KisClient()
    d = build(c)
    p = Path(a.out) / "data" / "hist.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, separators=(",", ":")))
    print(f"hist.json {p.stat().st_size // 1024}KB · 지수 {len(d['index'])} · 해외 {len(d['global'])} · 한투 호출 {c.calls}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
