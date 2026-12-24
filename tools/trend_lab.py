"""추세 안 짧은 눌림 측정 (연구용).  python -m tools.trend_lab --src site --bars-cache bars/bars5y.pkl.gz

정의·통과 기준은 research/trend-pullback-2026-12/README.md 에 측정 전에 고정해 둠. 여기서 바꾸지 않는다.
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
from screener.exits import COST, Prep, _sim

WINDOW, NEAR, CONFIRM, RECLAIM, SHORT = 20, 1.02, 5, 10, 5
WAYS = {"A": "눌림에서 바로", "B": "오르는 것 확인", "C": "다시 사기"}
EXITS = {"card": "추세용", "short": "단타용"}
EXTRA = 0.5
G: dict = {}


def low_since_peak(P: Prep, d: int, t: int) -> tuple[int, float]:
    """돌파(d) 뒤 t 까지 가장 높은 고가의 날과, 그 다음 날부터 t 까지의 최저가 (t 가 고점이면 t 의 저가)."""
    pk = d + 1 + int(np.argmax(P.h[d + 1:t + 1]))
    return pk, float(P.l[min(pk + 1, t):t + 1].min())


def signals(P: Prep, bos: list[tuple[int, float]]) -> tuple[list[dict], list[int]]:
    """bos: (돌파 위치, 돌파선) 날짜순. 반환: 신호들과 비교용(눌림 아닌 지속) 날."""
    n = len(P.c)
    act = np.full(n, -1)                                 # 그날 지속 중인 가장 이른 돌파
    for j in range(len(bos) - 1, -1, -1):
        d, pv = bos[j]
        for t in range(d + 1, min(d + WINDOW, n - 1) + 1):
            if P.c[t] < pv:
                break
            act[t] = j
    up = P.c >= P.ma10
    sig, ctrl = [], []
    for t in np.flatnonzero(act >= 0):
        d, pv = bos[act[t]]
        if up[t] and t - d >= 2:
            if P.l[t] <= P.ma10[t] * NEAR:
                pk, lo = low_since_peak(P, d, t)
                sig.append({"way": "A", "i": int(t), "low": lo, "pk": pk, "pv": pv, "d": d})
                for u in range(t + 1, min(t + CONFIRM, n - 1) + 1):
                    if P.c[u] < pv:
                        break
                    if P.c[u] > P.h[u - 1] and up[u]:
                        sig.append({"way": "B", "i": u, "low": float(P.l[min(pk + 1, t):u + 1].min()), "pk": pk, "pv": pv, "d": d})
                        break
            else:
                ctrl.append(int(t))
        if not up[t] and up[t - 1]:                      # 지속 중 종가가 10일선 아래로
            for u in range(t + 1, min(t + RECLAIM, n - 1) + 1):
                if P.c[u] < pv:
                    break
                if up[u]:
                    sig.append({"way": "C", "i": u, "low": float(P.l[t:u + 1].min()), "pk": low_since_peak(P, d, t)[0], "pv": pv, "d": d})
                    break
    seen, out = set(), []
    for s in sorted(sig, key=lambda s: (s["way"], s["i"], -s["low"])):
        if (s["way"], s["i"]) not in seen:
            seen.add((s["way"], s["i"]))
            out.append(s)
    return out, ctrl


def short(P: Prep, i: int, stop: float) -> tuple[float, int, str] | None:
    e = P.o[i + 1]
    for k in range(i + 1, i + 1 + SHORT):
        if k >= len(P.c):
            return None
        if P.l[k] <= stop:
            return (min(stop, P.o[k]) / e - 1) * 100 if k > i + 1 else (stop / e - 1) * 100, k - i, "손절"
    return (P.c[i + SHORT] / e - 1) * 100, SHORT, "5일"


def trade(P: Prep, i: int, stop: float, ex: str):
    return _sim(P, i, stop, "card") if ex == "card" else short(P, i, stop)


def walk(code: str) -> tuple[list[dict], list[tuple]]:
    df = G["prices"][code]
    P = Prep(df)
    bos: dict[int, float] = {}
    for date, pv, close in G["bf"][code]:
        ts = pd.Timestamp(date)
        if ts not in df.index:
            continue
        i = df.index.get_loc(ts)
        k = P.c[i] / close if close else 1
        pv = pv * (k if abs(k - 1) > 0.03 else 1)
        bos[i] = max(pv, bos.get(i, 0))
    sig, ctrl = signals(P, sorted(bos.items()))
    vol50 = df["volume"].rolling(50).mean().shift(1).to_numpy(float)
    vol = df["volume"].to_numpy(float)
    rows, cs = [], []
    for ex in EXITS:
        busy: dict[str, int] = {}
        for s in sig:
            i = s["i"]
            if i + 1 >= len(P.c) or i < busy.get(s["way"], -1):
                continue
            e, stop = P.o[i + 1], s["low"] * 0.995
            if not e > stop or (e - stop) / e * 100 > C.MAX_STOP_PCT:
                continue
            x = trade(P, i, stop, ex)
            if x is None:
                continue
            rp = (e - stop) / e * 100
            busy[s["way"]] = i + x[1]                     # 파는 날까지는 새 신호를 세지 않음
            rows.append({"way": s["way"], "ex": ex, "code": code, "date": df.index[i].strftime("%Y-%m-%d"), "entry": e, "stop": stop,
                         "risk": rp, "pnl": x[0] - COST, "R": (x[0] - COST) / rp, "hold": x[1], "why": x[2],
                         "depth": (1 - s["low"] / P.h[s["pk"]]) * 100, "days": i - s["pk"], "vol": vol[i] / vol50[i] if vol50[i] else np.nan})
    for i in ctrl:
        if i + 1 >= len(P.c):
            continue
        e, m = P.o[i + 1], df.index[i].strftime("%Y-%m")
        for ex in EXITS:
            for b in range(int(C.MAX_STOP_PCT)):
                rp = b + 0.5
                x = trade(P, i, e * (1 - rp / 100), ex)
                if x is not None:
                    cs.append((ex, m, b, df.index[i].strftime("%Y-%m-%d"), (x[0] - COST) / rp))
    return rows, cs


def p_pos(v: np.ndarray, month: np.ndarray, n: int = 20000) -> float:
    k, i = np.unique(month, return_inverse=True)
    a, c = np.bincount(i, v), np.bincount(i)
    r = np.random.default_rng(7).integers(0, len(k), (n, len(k)))
    return float(np.mean(a[r].sum(1) / c[r].sum(1) > 0))


def matched(g: pd.DataFrame, ctrl: pd.DataFrame, mid: str) -> np.ndarray:
    """신호 거래마다 비교 대상 평균 R (같은 달·같은 손절폭 칸, 없으면 같은 절반·같은 칸)."""
    a = ctrl.groupby(["month", "bin"])["R"].mean()
    b = ctrl.assign(early=ctrl["date"] < mid).groupby(["early", "bin"])["R"].mean()
    out = []
    for m, r, e in zip(g["date"].str[:7], g["risk"], g["date"] < mid):
        k = min(int(r), int(C.MAX_STOP_PCT) - 1)
        out.append(a.get((m, k), b.get((bool(e), k), np.nan)))
    return np.array(out, float)


def check(g: pd.DataFrame, ctrl: pd.DataFrame, mid: str) -> dict:
    v = g["R"].to_numpy(float)
    e = (g["date"] < mid).to_numpy()
    base = matched(g, ctrl, mid)
    top = max(1, int(np.ceil(len(v) * .01)))
    r = {"n": len(v), "avg": v.mean(), "early": v[e].mean(), "late": v[~e].mean(), "median": np.median(v), "win": (v > 0).mean() * 100,
         "pnl": g["pnl"].mean(), "risk": g["risk"].median(), "hold": g["hold"].mean(), "trim1": np.sort(v)[:-top].mean(),
         "cap5": np.minimum(v, 5).mean(), "cost": (v - EXTRA / g["risk"].to_numpy(float)).mean(), "p": p_pos(v, g["date"].str[:7].to_numpy()),
         "base_early": np.nanmean(base[e]), "base_late": np.nanmean(base[~e])}
    ok = [r["n"] >= 200, r["early"] > 0 and r["late"] > 0, r["trim1"] > 0, r["cap5"] > 0, r["cost"] > 0, r["p"] >= .99,
          r["early"] > r["base_early"] and r["late"] > r["base_late"]]
    return {k: round(float(x), 3) for k, x in r.items()} | {"ok": "".join("O" if o else "X" for o in ok), "pass": bool(all(ok))}


def groups(g: pd.DataFrame, mid: str) -> dict:
    out = {}
    for col, cuts in (("depth", [0, 5, 10, 99]), ("days", [-1, 2, 5, 99]), ("vol", [0, .5, 1, 999])):
        q = pd.cut(g[col], cuts)
        out[col] = {str(k): {"n": len(x), "avg": round(x["R"].mean(), 3), "early": round(x.loc[x["date"] < mid, "R"].mean(), 3),
                             "late": round(x.loc[x["date"] >= mid, "R"].mean(), 3)} for k, x in g.groupby(q, observed=True)}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="site")
    ap.add_argument("--bars-cache", default="")
    ap.add_argument("--end", default="2026-12-23")
    ap.add_argument("--out", default="trend_lab")
    a = ap.parse_args()
    bf: dict[str, list] = {}
    days = []
    for f in sorted((Path(a.src) / "ledger" / "bf").glob("*.csv.gz")):
        if f.name[:10] > a.end:
            continue
        days.append(f.name[:10])
        for r in B.read(f):
            if r["pivot"] and r["close"] and not r["setup"].startswith("EP 당일"):
                bf.setdefault(r["code"], []).append((r["date"], float(r["pivot"]), float(r["close"])))
    mid = days[len(days) // 2]
    prices = data.bars_bundle(Path(a.bars_cache) if a.bars_cache else None, list(bf), 1300)
    prices = {c: d[d.index <= pd.Timestamp(a.end)] for c, d in prices.items() if c in bf}
    G.update(prices={c: d for c, d in prices.items() if len(d) >= 60}, bf=bf)
    rows, cs = [], []
    with Pool(os.cpu_count()) as pool:
        for r, c in pool.imap_unordered(walk, list(G["prices"]), chunksize=16):
            rows += r
            cs += c
    t = pd.DataFrame(rows).sort_values(["way", "ex", "date", "code"])
    ctrl = pd.DataFrame(cs, columns=["ex", "month", "bin", "date", "R"])
    res = {"period": [days[0], a.end], "mid": mid, "stocks": len(G["prices"]), "breakouts": sum(map(len, bf.values())),
           "ctrl_days": len(ctrl) // 16, "main": {}, "ref": {}}
    for w in WAYS:
        for ex in EXITS:
            g = t[(t["way"] == w) & (t["ex"] == ex)]
            res["main"][f"{w}-{ex}"] = check(g, ctrl[ctrl["ex"] == ex], mid)
            res["ref"][f"{w}-{ex}"] = groups(g, mid)
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    (out / "result.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    t.round(3).to_csv(out / "trades.csv", index=False)
    for k, v in res["main"].items():
        print("RES|" + k + " " + json.dumps(v, ensure_ascii=False))
    print("REF|" + json.dumps(res["ref"], ensure_ascii=False))
    print("INFO|" + json.dumps({k: v for k, v in res.items() if k not in ("main", "ref")}, ensure_ascii=False))
    # 가격을 다른 출처로 다시 계산해 보는 대조용 (최근 두 달)
    for r in t[t["date"] >= "2026-10-20"].round(3).to_csv(index=False).splitlines():
        print("TR|" + r)


if __name__ == "__main__":
    main()
