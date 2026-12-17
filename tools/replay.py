"""점검용: 저장된 일봉 캐시를 특정 날짜까지 잘라 스캔 셋업을 다시 돌린다. 한투 호출 없음.

python -m tools.replay --cache cache/ohlcv-krx.pkl.gz --hist site/data/hist.json --until 2026-12-16
"""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from pathlib import Path

import pandas as pd

from screener import data, scan


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", required=True)
    ap.add_argument("--hist", required=True)
    ap.add_argument("--until", required=True)
    a = ap.parse_args()
    cut = pd.Timestamp(a.until)
    prices = {k: d[d.index <= cut] for k, d in data.load_cache(Path(a.cache)).items()}
    hist = json.loads(Path(a.hist).read_text())["index"]
    index = {m: pd.DataFrame({c: hist[m][c] for c in ("open", "high", "low", "close", "volume")},
                             index=pd.to_datetime(hist[m]["date"]), dtype=float) for m in hist}
    index = {m: d[d.index <= cut][["open", "high", "low", "close", "volume"]] for m, d in index.items()}

    data.ohlcv = lambda s, n=300: index[s].iloc[-n:]
    data.load_all = lambda codes, cache, days=None: ({c: prices[c] for c in codes if c in prices},
                                                     [c for c in codes if c not in prices])
    data.save_cache = lambda *x, **k: None
    scan.sector_context = lambda *x, **k: None
    tmp = Path(tempfile.mkdtemp())
    out = tmp / "site"
    out.mkdir()
    cache = tmp / "cache" / "x.pkl.gz"
    cache.parent.mkdir()
    r = scan.run(out, cache, force=True)
    print(f"=== {a.until} 재현 ({scan.C.STRATEGY_VERSION}): 날짜 {r['date']} · 스캔 {r['scanned']} · 셋업 {r['counts']} · 픽 {len(r['picks'])} · 관심 {len(r['watch'])}")
    print("    픽:", [(s.get("name"), s.get("methods")) for s in r["picks"]])
    if r.get("below") is not None:
        print("BELOW_JSON", json.dumps(r["below"], ensure_ascii=False))
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
