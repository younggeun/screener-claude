"""전고점 아래 작은 고점을 피벗으로 한 단기 돌파 (연구용).  python -m tools.low_pivot_lab --bars-cache bars11/bars11y.pkl.gz

정의·통과 기준은 research/low-pivot-2026-12/README.md 에 측정 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from screener import config as C, data
from screener.exits import COST, MAX_HOLD, Prep, _sim

from .trend_lab import check

SW, LOOK, TOP, UNDER, SURGE, WARM, STEP = 3, 20, 120, .95, 1.5, 260, 10
WAYS, EXITS = {"가": "거래량 상관없이", "나": "거래량 1.5배"}, {"short": "짧게", "card": "지금처럼"}
SPANS = {"옛날": ("2015-12-21", "2022-10-31", "2019-06-05"), "최근": ("2022-11-01", "9999", "2024-12-03")}
FLAT = ("2016", "2018", "2019")
G: dict = {}


def signals(df: pd.DataFrame, floor: float) -> tuple[list[dict], list[tuple[int, float]]]:
    """(신호들, 비교용 (날, 전고점))."""
    h, l, c, v = (df[k].to_numpy(float) for k in ("high", "low", "close", "volume"))
    s = df["close"]
    ma20 = s.rolling(20).mean()
    top = df["high"].rolling(TOP).max().to_numpy(float)
    liq = (s * df["volume"]).rolling(20).mean().to_numpy(float)
    v50 = df["volume"].rolling(50).mean().shift(1).to_numpy(float)
    ok = (liq >= floor) & (c <= top * UNDER) & (s > ma20).to_numpy() & (ma20 > ma20.shift(5)).to_numpy()
    n, last = len(c), -1
    sig, ctrl = [], []
    for t in range(1, n):
        j = t - 1 - SW                                   # 전날에 막 확정되는 후보
        if j >= SW and h[j] > h[j - SW:j].max() and h[j] >= h[j + 1:j + SW + 1].max():
            last = j
        if t < WARM - 1 or not ok[t]:
            continue
        if last >= 0 and t - last <= LOOK and c[t] > h[last] and c[last + 1:t].max() <= h[last]:
            sig.append({"i": t, "low": float(l[last + 1:t + 1].min()), "top": float(top[t]), "vol": bool(v[t] >= v50[t] * SURGE)})
        elif t % STEP == 0:
            ctrl.append((t, float(top[t])))
    return sig, ctrl


def short(P: Prep, ma5: np.ndarray, i: int, stop: float, top: float) -> tuple[float, int, str] | None:
    e, n = P.o[i + 1], len(P.c)
    for k in range(i + 1, min(i + MAX_HOLD, n - 1) + 1):
        if P.l[k] <= stop:
            return ((min(stop, P.o[k]) if k > i + 1 else stop) / e - 1) * 100, k - i, "손절"
        if P.h[k] >= top:
            return (max(top, P.o[k]) / e - 1) * 100, k - i, "전고점"
        if k == i + MAX_HOLD:
            return (P.c[k] / e - 1) * 100, k - i, "기간"
        if P.c[k] < ma5[k]:
            return None if k + 1 >= n else ((P.o[k + 1] / e - 1) * 100, k + 1 - i, "5일선 이탈") if P.o[k + 1] > 0 else None
    return None


def walk(code: str):
    df, floor = G["prices"][code], G["floor"][code]
    P = Prep(df)
    ma5 = df["close"].rolling(5).mean().to_numpy(float)
    sig, ctrl = signals(df, floor)
    day = [d.strftime("%Y-%m-%d") for d in df.index]
    sell = lambda i, stop, top, ex: _sim(P, i, stop, "card") if ex == "card" else short(P, ma5, i, stop, top)  # noqa: E731
    rows, cs = [], []
    for ex in EXITS:
        for w in WAYS:
            busy = -1
            for g in sig:
                i = g["i"]
                if (w == "나" and not g["vol"]) or i < busy or i + 1 >= len(P.c) or day[i] < SPANS["옛날"][0]:
                    continue
                e, stop = P.o[i + 1], g["low"] * .995
                if not e > stop or (e - stop) / e * 100 > C.MAX_STOP_PCT or (ex == "short" and e >= g["top"]):
                    continue
                x = sell(i, stop, g["top"], ex)
                if x is None:
                    continue
                rp, busy = (e - stop) / e * 100, i + x[1]
                rows.append({"way": w, "ex": ex, "code": code, "date": day[i], "entry": e, "risk": rp, "pnl": x[0] - COST,
                             "R": (x[0] - COST) / rp, "hold": x[1], "why": x[2]})
        for i, top in ctrl:
            if i + 1 >= len(P.c) or day[i] < SPANS["옛날"][0] or (ex == "short" and P.o[i + 1] >= top):
                continue
            for b in range(int(C.MAX_STOP_PCT)):
                x = sell(i, P.o[i + 1] * (1 - (b + .5) / 100), top, ex)
                if x is not None:
                    cs.append((ex, day[i][:7], b, day[i], (x[0] - COST) / (b + .5)))
    return rows, cs


def judge(r: dict) -> dict:
    ok = [r["n"] >= 200, r["early"] > 0 and r["late"] > 0, r["trim1"] > 0, r["cost"] > 0, r["p"] >= .9875, r["avg"] >= .10,
          r["early"] > r["base_early"] and r["late"] > r["base_late"]]
    return r | {"ok": "".join("O" if o else "X" for o in ok), "pass": all(ok)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars-cache", default="bars11/bars11y.pkl.gz")
    a = ap.parse_args()
    mk = {r.code: r.market for r in data.universe().itertuples()}
    prices = data.bars_bundle(Path(a.bars_cache), list(mk), 3000)
    G.update(prices={c: d for c, d in prices.items() if c in mk and len(d) >= WARM + 5},
             floor={c: C.LIQ_KOSPI if m == "KOSPI" else C.LIQ_KOSDAQ for c, m in mk.items()})
    rows, cs = [], []
    with Pool(os.cpu_count()) as pool:
        for r, c in pool.imap_unordered(walk, list(G["prices"]), chunksize=8):
            rows += r
            cs += c
    t, ctrl = pd.DataFrame(rows), pd.DataFrame(cs, columns=["ex", "month", "bin", "date", "R"])
    for tag, (lo, hi, mid) in SPANS.items():
        for w in WAYS:
            for ex in EXITS:
                g = t[(t["way"] == w) & (t["ex"] == ex) & t["date"].between(lo, hi)]
                k = ctrl[(ctrl["ex"] == ex) & ctrl["date"].between(lo, hi)]
                y = g.groupby(g["date"].str[:4])[["R", "pnl"]].agg(["size", "mean"])
                f = g[g["date"].str[:4].isin(FLAT)]
                x = {"year": {q: [int(v[("R", "size")]), round(float(v[("R", "mean")]), 2), round(float(v[("pnl", "mean")]), 2)] for q, v in y.iterrows()},
                     "flat": [len(f), round(float(f["R"].mean()), 3), round(float(f["pnl"].mean()), 2)] if len(f) else None,
                     "why": g["why"].value_counts(normalize=True).round(2).to_dict(), "codes": int(g["code"].nunique())}
                print(f"RES|{tag} {w}-{ex} " + json.dumps(judge(check(g, k, mid)) | x, ensure_ascii=False))
    print("INFO|" + json.dumps({"stocks": len(G["prices"]), "period": [t["date"].min(), t["date"].max()], "ctrl": len(ctrl) // 16}))
    for q in t.sample(6, random_state=3).round(3).to_dict("records") + t[t["date"] <= SPANS["옛날"][1]].nlargest(4, "pnl").round(3).to_dict("records"):
        print("TR|" + json.dumps(q, ensure_ascii=False))


if __name__ == "__main__":
    main()
