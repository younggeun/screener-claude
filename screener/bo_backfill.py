"""돌파 장부 과거 채우기.  python -m screener.bo_backfill --out site --bars 600

매일 스캔과 같은 scan.analyse 를 과거 날짜마다 그날까지의 봉만 넣어 돌리고, 거르기 전 '돌파'를 모두 적는다
(재료 ledger/bf, 결과 ledger/bo, src=back). 이미 있는 날짜 파일(야간 스캔이 쓴 live)은 건드리지 않는다.

한계 (백테스트와 같음): 지금 상장된 종목만(생존 편향), 그때 실적·수급 없음 → status 는 셋업 거르기 통과(C) 여부만,
그룹은 지금 그룹 지도로 이름만 (등급 없음). 일봉은 네이버(시간외 섞인 종가, KRX와 평균 0.9% 차이) 기준.
"""
from __future__ import annotations

import argparse
import os
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from . import breakouts as B, config as C, costfix, data, scan
from .backtest import panels
from .regime import regime

WARMUP = 300
G: dict = {}


def walk(code: str) -> list[tuple[str, list, list]]:
    df = G["prices"][code]; meta = G["meta"][code]; P = G["panels"]
    c, v = df["close"], df["volume"]
    vol50 = v.rolling(50).mean().shift(1)
    vol20 = v.rolling(20).mean().shift(1)
    hi55 = df["high"].shift(1).rolling(C.TURTLE_DAYS).max()
    ep = (c.pct_change() * 100 >= C.EP_GAIN) & (v >= vol50 * C.EP_VOL)
    liq = P["liq_ok"][code].reindex(df.index).fillna(False).astype(bool)
    gate = liq & ((v >= vol50 * min(C.BREAKOUT_VOL, C.WS_VOL)) | (v >= vol20 * C.WS_VOL) | (c > hi55) | ep)
    leader = P["leader"][code].reindex(df.index).fillna(False).astype(bool)
    rs = P["rs"][code].reindex(df.index)
    out = []
    for i in np.flatnonzero(gate.to_numpy() & (df.index >= G["test0"]) & (df.index <= G["last"])):
        if i < WARMUP - 40 or (not G["pending"] and i + 1 + B.FWD > len(df)):
            continue
        d = df.index[i]
        ds = d.strftime("%Y-%m-%d")
        if ds in G["skip"]:
            continue
        sub = df.iloc[max(0, i - WARMUP + 1):i + 1]
        r = None if pd.isna(rs.iloc[i]) else int(rs.iloc[i])
        rg = G["reg"][meta["market"]].get(d) or {"size": 1.0}
        ctx = {"rs": {code: r}, "leaders": {code} if leader.iloc[i] else set(),
               "regimes": {meta["market"]: rg}, "index": G["index"]}
        try:
            s = scan.analyse(code, meta, sub, ctx)
        except Exception:  # noqa: BLE001
            continue
        bos = (ctx.get("bo") or {}).get(code)
        if not bos:
            continue
        f = B.feature_rows(ds, code, meta, sub, bos, rs=r, leader=bool(leader.iloc[i]), group=G["gname"].get(code, ""),
                           regime=rg.get("state", ""), size=rg.get("size"), status="C" if s else "",
                           why="" if s else (ctx.get("why") or {}).get(code, ""), src="back")
        if G["pending"]:                                # 결과는 20거래일 뒤 야간 스캔(outcomes_for)이 채움
            out.append((ds, f, []))
            continue
        after = df.iloc[i + 1:i + 1 + B.FWD]
        o = [B.outcome_row(ds, code, b["setup"], b["pivot"], b["stop"], after) for b in bos]
        out.append((ds, f, o))
    return out


def run(out: Path, bars: int, procs: int, cache_dir: Path, bars_cache: Path | None = None,
        pending: bool = False, until: str = "") -> dict:
    """until: 이 날까지의 돌파만 (연구용 옛날 기간)."""
    t0 = time.time()
    index = {m: data.ohlcv(m, bars) for m in ("KOSPI", "KOSDAQ")}
    uni = data.universe()
    meta = {r.code: {"name": r.name, "market": r.market} for r in uni.itertuples()}

    prices = {c: d for c, d in data.bars_bundle(bars_cache, list(meta), bars).items()
              if len(d) >= C.MIN_CANDLES + 60}
    t_fetch = time.time() - t0
    days = index["KOSPI"].index
    test0 = days[-1 - B.FWD - 5] if pending else days[min(WARMUP, len(days) - 1)]
    test_days = days[days >= test0]
    if until:
        test_days = test_days[test_days <= pd.Timestamp(until)]
    P = panels(prices, meta, index, test_days)
    # 국면 상태(공격·주의·방어)까지: panels 는 비중만 주므로 같은 방식으로 다시
    close = pd.DataFrame({k: d["close"] for k, d in prices.items()}).reindex(days)
    traded = close.notna() & (close.notna().cumsum() >= C.MIN_CANDLES)
    above = (close > close.rolling(50).mean()).where(traded)
    mk = pd.Series({k: meta[k]["market"] for k in close.columns})
    reg = {}
    for m in ("KOSPI", "KOSDAQ"):
        cols = mk[mk == m].index
        br = (above[cols].sum(axis=1) / traded[cols].sum(axis=1).clip(lower=1) * 100).round(1)
        reg[m] = {d: regime(index[m].loc[:d], None if pd.isna(br.get(d)) else float(br[d])) for d in test_days}
    base = out / "ledger"
    if not (base / "bf").exists():
        costfix.mark(out)                          # 새로 만드는 장부는 처음부터 지금 비용
    skip = {p.name[:10] for p in (base / "bf").glob("*.csv.gz")}
    gm = {}
    try:
        from . import groups as GR
        m = GR.load_map(cache_dir / "group_map.json") or {"groups": {}, "stocks": {}}
        gm = {k: m["groups"].get(no, "") for k, no in m["stocks"].items()}
    except Exception as e:  # noqa: BLE001
        print(f"[bo_backfill] 그룹 지도 없음: {e!r}")
    last = pd.Timestamp(max(skip)) if pending else days[-1 - B.FWD]
    if until:
        last = min(last, pd.Timestamp(until))
    G.update({"prices": prices, "meta": meta, "panels": P, "index": index, "test0": test0,
              "last": last, "pending": pending, "skip": skip, "reg": reg, "gname": gm})
    t1 = time.time()
    fs, os_ = defaultdict(list), defaultdict(list)
    with Pool(procs) as pool:
        for res in pool.imap_unordered(walk, list(prices), chunksize=8):
            for ds, f, o in res:
                fs[ds] += f
                os_[ds] += o
    for ds in sorted(fs):
        B.write(base / "bf" / f"{ds}.csv.gz", B.F_COLS, sorted(fs[ds], key=lambda r: (r[1], r[6])))
        if not pending:
            B.write(base / "bo" / f"{ds}.csv.gz", B.O_COLS, sorted(os_[ds], key=lambda r: (r[1], r[2])))
    n = sum(len(v) for v in fs.values())
    info = {"days": len(fs), "rows": n, "period": [min(fs, default=None), max(fs, default=None)],
            "stocks": len(prices), "seconds": {"fetch": round(t_fetch), "walk": round(time.time() - t1)}}
    print(f"[bo_backfill] {info}")
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--bars", type=int, default=600)
    ap.add_argument("--procs", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--cache-dir", default="cache")
    ap.add_argument("--bars-cache", default="", help="긴 일봉 묶음 파일 (있으면 읽고 없으면 받아서 저장)")
    ap.add_argument("--pending", action="store_true", help="아직 20거래일이 안 지난 최근 빈 날의 재료만 채움")
    ap.add_argument("--until", default="", help="이 날까지의 돌파만 (연구용)")
    a = ap.parse_args()
    run(Path(a.out), a.bars, a.procs, Path(a.cache_dir), Path(a.bars_cache) if a.bars_cache else None, a.pending, a.until)
