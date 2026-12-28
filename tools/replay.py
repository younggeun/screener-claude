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
    ap.add_argument("--codes", default="", help="쉼표로: 이 종목들이 어디(픽·관심·다음 순위·기준 미달)에 있는지 한 줄씩")
    a = ap.parse_args()
    full = data.load_cache(Path(a.cache))
    hist = json.loads(Path(a.hist).read_text())["index"]
    idx_full = {m: pd.DataFrame({c: hist[m][c] for c in ("open", "high", "low", "close", "volume")},
                                index=pd.to_datetime(hist[m]["date"]), dtype=float) for m in hist}
    data.save_cache = lambda *x, **k: None
    scan.sector_context = lambda *x, **k: None
    tmp = Path(tempfile.mkdtemp())
    out = tmp / "site"
    out.mkdir()
    cache = tmp / "cache" / "x.pkl.gz"
    cache.parent.mkdir()
    for until in a.until.split(","):      # 쉼표로 여러 날: 같은 폴더에 차례로 (직전 스캔 → 눌림 대기 이어 보기)
        run_one(until, full, idx_full, out, cache, a)
    shutil.rmtree(tmp, ignore_errors=True)


def run_one(until: str, full: dict, idx_full: dict, out: Path, cache: Path, a) -> None:
    cut = pd.Timestamp(until)
    prices = {k: d[d.index <= cut] for k, d in full.items()}
    index = {m: d[d.index <= cut][["open", "high", "low", "close", "volume"]] for m, d in idx_full.items()}
    data.ohlcv = lambda s, n=300: index[s].iloc[-n:]
    data.load_all = lambda codes, cache, days=None, **k: ({c: prices[c] for c in codes if c in prices},
                                                     [c for c in codes if c not in prices])
    r = scan.run(out, cache, force=True)
    print(f"=== {until} 재현 ({scan.C.STRATEGY_VERSION}): 날짜 {r['date']} · 스캔 {r['scanned']} · 셋업 {r['counts']} · 픽 {len(r['picks'])} · 관심 {len(r['watch'])}")
    print("    픽:", [(s.get("name"), s.get("methods"), s["risk"]["stop"], s["risk"]["stop_pct"], s["risk"].get("stop_basis")) for s in r["picks"]])
    print("    관심 눌림 대기:", [(s["name"], s["pullback"]["low"], s["pullback"]["high"], s["pullback"]["stop_pct_now"])
                              for s in r["watch"] if s.get("pullback")])
    for code in [c for c in a.codes.split(",") if c]:
        where = [(t, i + 1, x.get("kinds"), x.get("pullback"), x.get("why"), x.get("reasons"), x.get("close"), x.get("risk"))
                 for t in ("picks", "watch", "near", "below") for i, x in enumerate(r.get(t) or []) if x["code"] == code]
        print(f"    {code}:", json.dumps(where, ensure_ascii=False, default=str))
    if r.get("below") is not None:
        print("BELOW_JSON", json.dumps(r["below"], ensure_ascii=False))


if __name__ == "__main__":
    main()
