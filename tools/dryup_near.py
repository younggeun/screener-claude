"""'고점 3% 안에서 조용할 때 산 것'이 우연인지 두들겨 보기 (연구용, 결과를 본 뒤의 점검이라 통과 판정이 아님).

python -m tools.dryup_near --src site --bars-cache bars/bars5y.pkl.gz
"""
from __future__ import annotations

import argparse
import json
import os
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from screener import breakouts as B, config as C, data
from screener.exits import COST, Prep

from . import dryup_lab as D
from .trend_lab import EXITS, check, trade

NEAR = (2, 3, 4, 5, 7)


def walk(code: str) -> tuple[list[dict], list[tuple]]:
    df = D.G["prices"][code]
    P, v = Prep(df), df["volume"].to_numpy(float)
    tr = D.spans(P, [df.index.get_loc(ts) for ts in map(pd.Timestamp, D.G["bf"][code]) if ts in df.index])
    sig, ctrl = D.signals(P, v, tr)
    day = [d.strftime("%Y-%m-%d") for d in df.index]
    rows, cs = [], []
    for ex in EXITS:
        for lim in NEAR:                                 # 거르고 나서 거래 (들고 있는 동안 새 신호는 안 셈)
            busy = -1
            for g in sig:
                i = g["i"]
                if g["way"] != "다" or g["off"] > lim or i + 1 >= len(P.c) or i < busy:
                    continue
                e, stop = P.o[i + 1], g["low"] * .995
                if not e > stop or (e - stop) / e * 100 > C.MAX_STOP_PCT:
                    continue
                x = trade(P, i, stop, ex)
                if x is None:
                    continue
                rp, busy = (e - stop) / e * 100, i + x[1]
                rows.append({"lim": lim, "ex": ex, "code": code, "date": day[i], "risk": rp, "pnl": x[0] - COST, "R": (x[0] - COST) / rp,
                             "hold": x[1], "why": x[2], "age": g["age"]})
    j = 0
    for i in ctrl:                                       # 비교: 고점 3% 안이지만 마르지 않은 오른 날
        while tr[j][1] <= i:
            j += 1
        if i + 1 >= len(P.c) or (1 - P.c[i] / P.c[tr[j][0]:i + 1].max()) * 100 > 3:
            continue
        for ex in EXITS:
            for b in range(int(C.MAX_STOP_PCT)):
                x = trade(P, i, P.o[i + 1] * (1 - (b + .5) / 100), ex)
                if x is not None:
                    cs.append((ex, day[i][:7], b, day[i], (x[0] - COST) / (b + .5)))
    return rows, cs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="site")
    ap.add_argument("--bars-cache", default="")
    ap.add_argument("--end", default="2026-12-23")
    a = ap.parse_args()
    bf: dict[str, set] = {}
    days = []
    for f in sorted((Path(a.src) / "ledger" / "bf").glob("*.csv.gz")):
        if f.name[:10] <= a.end:
            days.append(f.name[:10])
            for r in B.read(f):
                if r["pivot"] and r["close"]:
                    bf.setdefault(r["code"], set()).add(r["date"])
    mid = days[len(days) // 2]
    prices = data.bars_bundle(Path(a.bars_cache) if a.bars_cache else None, list(bf), 1300)
    prices = {c: d[d.index <= pd.Timestamp(a.end)] for c, d in prices.items() if c in bf}
    D.G.update(prices={c: d for c, d in prices.items() if len(d) >= 60}, bf=bf)
    rows, cs = [], []
    with Pool(os.cpu_count()) as pool:
        for r, c in pool.imap_unordered(walk, list(D.G["prices"]), chunksize=16):
            rows += r
            cs += c
    t = pd.DataFrame(rows).sort_values(["lim", "ex", "date", "code"])
    ctrl = pd.DataFrame(cs, columns=["ex", "month", "bin", "date", "R"])
    for (lim, ex), g in t.groupby(["lim", "ex"]):
        r = check(g, ctrl[ctrl["ex"] == ex], mid)
        s = np.sort(g["R"].to_numpy())[::-1]
        r |= {"codes": g["code"].nunique(), "months": g["date"].str[:7].nunique(), "top5share": round(float(s[:5].sum() / s.sum()), 2),
              "no_top5": round(float(s[5:].mean()), 3), "year": {k: [len(x), round(x.mean(), 2)] for k, x in g.groupby(g["date"].str[:4])["R"]}}
        print(f"NEAR|{lim}-{ex} " + json.dumps(r, ensure_ascii=False))
    for r in t[(t["lim"] == 3) & (t["ex"] == "card")].nlargest(12, "R").round(2).to_csv(index=False).splitlines():
        print("TOP|" + r)
    print("BARS|" + json.dumps({"first": str(min(d.index[0] for d in prices.values()).date()), "n": len(prices)}))


if __name__ == "__main__":
    main()
