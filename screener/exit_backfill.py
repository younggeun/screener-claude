"""돌파 장부의 모든 신호에 청산 규칙 비교 결과 붙이기.  python -m screener.exit_backfill --out site --bars 1400

ledger/bf 의 신호마다 screener.exits.simulate 를 돌려 ledger/bx/DATE.csv.gz 를 쓴다 (이미 있는 날짜는 건너뜀).
일봉은 네이버 (한투 호출 없음). 60거래일이 아직 안 지난 신호는 야간 스캔(breakouts.live_run)이 나중에 채운다.
"""
from __future__ import annotations

import argparse
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from . import config as C, data, exits as X
from .breakouts import read, write


def run(out: Path, bars: int) -> dict:
    t0 = time.time()
    base = out / "ledger"
    todo = defaultdict(list)                       # code → [(date, setup, stop)]
    for fp in sorted((base / "bf").glob("*.csv.gz")):
        if (base / "bx" / fp.name).exists():
            continue
        for r in read(fp):
            if r["stop"]:
                todo[r["code"]].append((fp.name[:10], r["setup"], float(r["stop"])))
    dates = {d for v in todo.values() for d, _, _ in v}

    def job(code):
        try:
            return code, data.ohlcv(code, bars)
        except Exception:  # noqa: BLE001
            return code, None
    rows = defaultdict(list)
    missing = defaultdict(int)
    with ThreadPoolExecutor(C.WORKERS) as ex:
        for code, df in ex.map(job, list(todo)):
            if df is None or df.empty:
                continue
            P = X.Prep(df)
            for d, setup, stop in todo[code]:
                ts = pd.Timestamp(d)
                if ts not in df.index:
                    missing[d] += 1
                    continue
                res = X.simulate(P, df.index.get_loc(ts), stop)
                if res is None:
                    missing[d] += 1                # 아직 60거래일 안 지남
                    continue
                rows[d].append(X.row(d, code, setup, res))
    written = []
    for d in sorted(dates):
        if missing.get(d):
            continue                               # 그날 신호 중 하나라도 결과가 안 났으면 나중에 한꺼번에
        if rows.get(d):
            write(base / "bx" / f"{d}.csv.gz", X.COLS, sorted(rows[d], key=lambda r: (r[1], r[2])))
            written.append(d)
    info = {"dates": len(written), "rows": sum(len(rows[d]) for d in written), "pending_dates": len(missing),
            "range": [min(written, default=None), max(written, default=None)], "seconds": round(time.time() - t0)}
    print(f"[exit_backfill] {info}")
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--bars", type=int, default=1400)
    a = ap.parse_args()
    run(Path(a.out), a.bars)
