"""추세 안에서 거래량이 말랐다가 다시 붙는 자리 (연구용).  python -m tools.dryup_lab --src site --bars-cache bars/bars5y.pkl.gz

정의·통과 기준은 research/trend-dryup-2026-12/README.md 에 측정 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from screener import breakouts as B, config as C, data, going
from screener.exits import COST, Prep

from .trend_lab import EXITS, check, trade

BACK, DRY, SURGE, AHEAD, P_MIN = 10, 0.5, 1.5, 20, .995
WAYS = {"가": "거래량 확인", "나": "거래량+가격 확인", "다": "조용할 때 먼저"}
G: dict = {}


def spans(P: Prep, starts: list[int]) -> list[tuple[int, int]]:
    """추세마다 (시작, 끝난 날). 안 끝났으면 끝 = 마지막 다음."""
    out, until = [], -1
    for i in sorted(set(starts)):
        if i < until:
            continue
        end = going._run(P, i)[1]
        until = len(P.c) if end is None else end
        out.append((i, until))
    return out


def volumes(v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(마른 날, 50일 평균(전날까지))."""
    s = pd.Series(v)
    avg = s.rolling(50).mean().shift(1).to_numpy(float)
    with np.errstate(invalid="ignore"):
        dry = (s.rolling(5).mean().to_numpy(float) <= avg * DRY) & (s.rolling(5).min().to_numpy(float) > 0)
    return dry, avg


def signals(P: Prep, v: np.ndarray, tr: list[tuple[int, int]]) -> tuple[list[dict], list[int]]:
    dry0, avg = volumes(v)
    sig, ctrl = [], []
    for s, end in tr:
        dry = dry0.copy()
        dry[:s + 1] = False                              # 추세 시작 다음 날부터만
        last = dict.fromkeys(WAYS, -1)
        for t in range(s + 1, end):
            up = P.c[t] > P.c[t - 1]
            w = np.flatnonzero(dry[t - BACK:t]) + t - BACK if t >= BACK else np.array([], int)
            if up and not len(w) and not dry[t] and avg[t] > 0:
                ctrl.append(t)
            hit = []
            if len(w) and up and v[t] >= avg[t] * SURGE:
                hit.append("가")
                if P.c[t] > P.h[w[0]:t].max():
                    hit.append("나")
            if dry[t] and P.c[t] > P.h[t - 1]:
                hit.append("다")
            first = int(w[0]) if len(w) else t
            for k in hit:
                if not dry[last[k] + 1:t + 1].any():     # 지난 신호 뒤 새 마른 날이 없음
                    continue
                last[k] = t
                sig.append({"way": k, "i": t, "low": float(P.l[first:t + 1].min()), "s": s, "end": end,
                            "age": t - s, "off": (1 - P.c[t] / P.c[s:t + 1].max()) * 100})
    return sig, ctrl


def new_high(P: Prep, s: int, t: int, end: int) -> float:
    """t 뒤 20거래일 안(추세가 끝나기 전)에 추세 최고 종가를 새로 넘었나. 아직 모르면 nan."""
    top, stop = P.c[s:t + 1].max(), min(end, t + AHEAD + 1)
    if (P.c[t + 1:stop] > top).any():
        return 1.0
    return np.nan if end >= len(P.c) and t + AHEAD >= len(P.c) else 0.0


def walk(code: str) -> tuple[list[dict], list[tuple], list[tuple]]:
    df = G["prices"][code]
    P, v = Prep(df), df["volume"].to_numpy(float)
    at = [df.index.get_loc(ts) for ts in map(pd.Timestamp, G["bf"][code]) if ts in df.index]
    tr = spans(P, at)
    sig, ctrl = signals(P, v, tr)
    day = [d.strftime("%Y-%m-%d") for d in df.index]
    rows, cs, nh = [], [], []
    for ex in EXITS:
        busy: dict[str, int] = {}
        for g in sig:
            i = g["i"]
            if i + 1 >= len(P.c) or i < busy.get(g["way"], -1):
                continue
            e, stop = P.o[i + 1], g["low"] * 0.995
            if not e > stop or (e - stop) / e * 100 > C.MAX_STOP_PCT:
                continue
            x = trade(P, i, stop, ex)
            if x is None:
                continue
            rp = (e - stop) / e * 100
            busy[g["way"]] = i + x[1]
            rows.append({"way": g["way"], "ex": ex, "code": code, "date": day[i], "entry": e, "stop": stop, "risk": rp, "pnl": x[0] - COST,
                         "R": (x[0] - COST) / rp, "hold": x[1], "why": x[2], "age": g["age"], "off": g["off"]})
    for g in sig:
        nh.append((g["way"], new_high(P, g["s"], g["i"], g["end"])))
    j = 0
    for i in ctrl:
        while tr[j][1] <= i:
            j += 1
        nh.append(("비교", new_high(P, tr[j][0], i, tr[j][1])))
        if i + 1 >= len(P.c):
            continue
        e = P.o[i + 1]
        for ex in EXITS:
            for b in range(int(C.MAX_STOP_PCT)):
                x = trade(P, i, e * (1 - (b + .5) / 100), ex)
                if x is not None:
                    cs.append((ex, day[i][:7], b, day[i], (x[0] - COST) / (b + .5)))
    return rows, cs, nh


def groups(g: pd.DataFrame, mid: str) -> dict:
    out = {}
    for col, cuts in (("age", [0, 20, 60, 9999]), ("off", [-1, 3, 10, 99])):
        out[col] = {str(k): {"n": len(x), "avg": round(x["R"].mean(), 3), "early": round(x.loc[x["date"] < mid, "R"].mean(), 3),
                             "late": round(x.loc[x["date"] >= mid, "R"].mean(), 3)} for k, x in g.groupby(pd.cut(g[col], cuts), observed=True)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="site")
    ap.add_argument("--bars-cache", default="")
    ap.add_argument("--end", default="2026-12-23")
    a = ap.parse_args()
    bf: dict[str, set] = {}
    days = []
    for f in sorted((Path(a.src) / "ledger" / "bf").glob("*.csv.gz")):
        if f.name[:10] > a.end:
            continue
        days.append(f.name[:10])
        for r in B.read(f):
            if r["pivot"] and r["close"]:
                bf.setdefault(r["code"], set()).add(r["date"])
    mid = days[len(days) // 2]
    prices = data.bars_bundle(Path(a.bars_cache) if a.bars_cache else None, list(bf), 1300)
    prices = {c: d[d.index <= pd.Timestamp(a.end)] for c, d in prices.items() if c in bf}
    G.update(prices={c: d for c, d in prices.items() if len(d) >= 60}, bf=bf)
    rows, cs, nh = [], [], []
    with Pool(os.cpu_count()) as pool:
        for r, c, n in pool.imap_unordered(walk, list(G["prices"]), chunksize=16):
            rows += r; cs += c; nh += n  # noqa: E702
    t = pd.DataFrame(rows).sort_values(["way", "ex", "date", "code"])
    ctrl = pd.DataFrame(cs, columns=["ex", "month", "bin", "date", "R"])
    for w in WAYS:
        for ex in EXITS:
            g = t[(t["way"] == w) & (t["ex"] == ex)]
            r = check(g, ctrl[ctrl["ex"] == ex], mid)
            ok = r["ok"][:5] + ("O" if r["p"] >= P_MIN else "X") + r["ok"][6:]
            y = g.groupby(g["date"].str[:4])["R"].mean().round(2).to_dict()
            print(f"RES|{w}-{ex} " + json.dumps(r | {"ok": ok, "pass": "X" not in ok, "year": y}, ensure_ascii=False))
            print(f"REF|{w}-{ex} " + json.dumps(groups(g, mid), ensure_ascii=False))
    h = pd.DataFrame(nh, columns=["way", "hit"]).dropna().groupby("way")["hit"].agg(["size", "mean"]).round(3)
    print("NH|" + h.to_json(orient="index", force_ascii=False))
    print("INFO|" + json.dumps({"period": [days[0], a.end], "mid": mid, "stocks": len(G["prices"]), "ctrl_days": len(ctrl) // 16}))
    for r in t[t["date"] >= "2026-10-20"].round(3).to_csv(index=False).splitlines():     # 다른 출처로 다시 계산하는 대조용
        print("TR|" + r)


if __name__ == "__main__":
    main()
