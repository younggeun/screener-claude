"""DART 분기 손익(매출·영업이익·세전이익·순이익) 받기 (연구용). 저장은 research/data/dart.  python -m tools.dart_fetch 2020 → dart/2020.csv.gz"""
from __future__ import annotations

import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from screener import data

from .dart_depth import REP, corp_map, multi

COLS = ["stock_code", "fs_div", "sj_div", "account_nm", "thstrm_dt", "thstrm_amount", "thstrm_add_amount", "frmtrm_amount", "frmtrm_add_amount", "rcept_no"]


def main() -> None:
    year = int(sys.argv[1])
    cm = corp_map()
    codes = [c for c in data.universe()["code"] if c in cm]
    jobs = [(q, codes[i:i + 100]) for q in REP for i in range(0, len(codes), 100)]

    def one(j):
        for k in range(4):
            st, d = multi([cm[c] for c in j[1]], year, j[0])
            if st in ("000", "013"):
                return st, d
            time.sleep(5 * (k + 1))
        return st, None
    t = time.time()
    with ThreadPoolExecutor(5) as ex:
        res = list(ex.map(one, jobs))
    bad = [st for st, d in res if d is None]
    out = [d[d["sj_div"] == "IS"].reindex(columns=COLS).assign(year=year, q=q) for (q, _), (_, d) in zip(jobs, res) if d is not None and len(d)]
    x = pd.concat(out)
    print(f"DART|{year} 요청 {len(jobs)} {time.time() - t:.0f}초 실패 {bad} 줄 {len(x)} 회사", x.groupby("q")["stock_code"].nunique().to_dict())
    if bad:
        raise SystemExit("DART|못 받은 묶음이 있어 멈춤")
    Path("dart").mkdir(exist_ok=True)
    x.to_csv(f"dart/{year}.csv.gz", index=False, compression={"method": "gzip", "mtime": 1})
    print(f"DART|{year} 항목", x["account_nm"].value_counts().head(12).to_dict())


if __name__ == "__main__":
    main()
