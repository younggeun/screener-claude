"""돌파 장부의 모든 신호에 청산 규칙 비교 결과 붙이기.  python -m screener.exit_backfill --out site --bars 1400

ledger/bf 의 신호 중 청산 결과가 없는 신호를 계산해 ledger/bx/DATE.csv.gz 를 채운다.
일봉은 네이버 (한투 호출 없음). 60거래일이 아직 안 지난 신호는 야간 스캔(breakouts.live_run)이 나중에 채운다.
"""
from __future__ import annotations

import argparse
import time
from collections import defaultdict
from pathlib import Path

import pandas as pd

from . import data, exits as X


def run(out: Path, bars: int, bars_cache: Path | None = None) -> dict:
    t0 = time.time()
    base = out / "ledger"
    todo = defaultdict(list)                       # code → [(date, setup, stop)]
    existing = {}
    for d, saved, pending in X.pending_exits(base):
        existing[d] = saved
        for r in pending:
            todo[r["code"]].append((d, r["setup"], float(r["stop"])))

    rows = defaultdict(list)
    missing = set()
    got = data.bars_bundle(bars_cache, list(todo), bars) if todo else {}
    for code in todo:
        df = got.get(code)
        if df is None or df.empty:
            missing.update(d for d, _, _ in todo[code])
            continue
        P = X.Prep(df)
        for d, setup, stop in todo[code]:
            ts = pd.Timestamp(d)
            if ts not in df.index:
                missing.add(d)
                continue
            res = X.simulate(P, df.index.get_loc(ts), stop)
            if res is None:
                missing.add(d)
                continue
            rows[d].append(X.row(d, code, setup, res))
    written = []
    for d in sorted(existing.keys() - missing):
        X.write_exits(base, d, existing[d] + rows[d])
        written.append(d)
    info = {"dates": len(written), "rows": sum(len(rows[d]) for d in written), "pending_dates": len(missing),
            "range": [min(written, default=None), max(written, default=None)], "seconds": round(time.time() - t0)}
    print(f"[exit_backfill] {info}")
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--bars", type=int, default=1400)
    ap.add_argument("--bars-cache", default="")
    a = ap.parse_args()
    run(Path(a.out), a.bars, Path(a.bars_cache) if a.bars_cache else None)
