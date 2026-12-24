"""추세가 시작한 날 알아볼 수 있나 (연구용).  python -m tools.trend_start_lab --src site --bars-cache bars/bars5y.pkl.gz

정의·통과 기준은 research/trend-start-2026-12/README.md 에 측정 전에 고정.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from screener import breakouts as B, data, going
from screener.exits import COST, Prep

MID, LAST = "2024-12-03", "2026-06-30"
FEATS = ["rs", "tt", "leader", "from_high", "adr20", "ma50_gap", "log_vol", "clv", "chg", "r_attack", "r_defense", "ep"]


def reason(r: dict) -> str:
    if r["status"] in ("C", "P"):
        return "통과"
    for k in ("52주 고점", "과열", "손절폭"):
        if k in r["why"]:
            return k
    return "EP 당일" if r["setup"].startswith("EP 당일") else "그 밖"


def trades(rows: list[dict], df: pd.DataFrame) -> list[dict]:
    """한 종목의 장부 줄(날짜순) → 추세마다 하나."""
    P, out, until = Prep(df), [], -1
    days: dict[str, dict] = {}
    for r in rows:
        ep = r["setup"].startswith("EP 당일")
        o = days.get(r["date"])
        if o is None or (o["setup"].startswith("EP 당일"), -float(o["pivot"])) > (ep, -float(r["pivot"])):
            days[r["date"]] = r
    n = len(df)
    for d in sorted(days):
        ts = pd.Timestamp(d)
        if ts not in df.index:
            continue
        i = df.index.get_loc(ts)
        if i < until or i + 1 >= n:
            continue
        _, end = going._run(P, i)
        until = n if end is None else end
        e = P.o[i + 1]
        last = n - 1 if end is None else end
        px = P.o[end + 1] if end is not None and end + 1 < n else P.c[last]
        r = days[d]
        f = lambda k: float(r[k]) if r[k] not in ("", None) else np.nan  # noqa: E731
        out.append({"code": r["code"], "date": d, "why": reason(r), "end": None if end is None else df.index[end].strftime("%Y-%m-%d"),
                    "top": (P.c[i + 1:last + 1].max() / e - 1) * 100, "ret": (px / e - 1) * 100 - COST, "days": last - i,
                    "rs": f("rs"), "tt": f("tt"), "leader": f("leader"), "from_high": f("from_high"), "adr20": f("adr20"),
                    "ma50_gap": f("ma50_gap"), "log_vol": np.log(max(f("vol_x"), .1)) if r["vol_x"] else np.nan, "clv": f("clv"), "chg": f("chg"),
                    "r_attack": float(r["regime"] == "공격"), "r_defense": float(r["regime"] == "방어"), "ep": float(r["setup"].startswith("EP 당일"))})
    return out


def table(t: pd.DataFrame) -> dict:
    def one(g):
        return {"n": len(g), "big20": round((g["top"] >= 20).mean() * 100, 1), "big50": round((g["top"] >= 50).mean() * 100, 1),
                "mean": round(g["ret"].mean(), 2), "median": round(g["ret"].median(), 2), "p10": round(g["ret"].quantile(.1), 1),
                "days": round(g["days"].median(), 0)}
    return {k: {h: one(x) for h, x in (("all", g), ("early", g[g["date"] < MID]), ("late", g[g["date"] >= MID])) if len(x)}
            for k, g in [("전체", t)] + list(t.groupby("why"))}


def fit(X: np.ndarray, y: np.ndarray, l2: float = 1.0) -> np.ndarray:
    X = np.c_[np.ones(len(X)), X]
    w = np.zeros(X.shape[1])
    R = l2 * np.eye(X.shape[1]); R[0, 0] = 0
    for _ in range(50):
        p = 1 / (1 + np.exp(-X @ w))
        s = np.linalg.solve((X * (p * (1 - p))[:, None]).T @ X + R, X.T @ (y - p) - R @ w)
        w += s
        if abs(s).max() < 1e-8:
            break
    return w


def rank_test(t: pd.DataFrame) -> dict:
    tr, te = t[(t["date"] < MID) & t["end"].notna() & (t["end"].fillna("9") < MID)], t[t["date"] >= MID].copy()
    med, mu, sd = tr[FEATS].median(), tr[FEATS].fillna(tr[FEATS].median()).mean(), tr[FEATS].fillna(tr[FEATS].median()).std().replace(0, 1)
    z = lambda x: ((x[FEATS].fillna(med) - mu) / sd).clip(-4, 4).to_numpy(float)  # noqa: E731
    w = fit(z(tr), (tr["top"] >= 20).to_numpy(float))
    te["p"] = 1 / (1 + np.exp(-(np.c_[np.ones(len(te)), z(te)] @ w)))
    te["top5"] = te["p"].rank(pct=True) > .8
    a, b = te[te["top5"]], te
    m = te["date"].str[:7].to_numpy()
    k, i = np.unique(m, return_inverse=True)
    v, s = te["ret"].to_numpy(float), te["top5"].to_numpy(float)
    A, C, D, E = np.bincount(i, v * s), np.bincount(i, s), np.bincount(i, v), np.bincount(i)
    r = np.random.default_rng(7).integers(0, len(k), (20000, len(k)))
    p = float(np.mean(A[r].sum(1) / np.maximum(C[r].sum(1), 1) - D[r].sum(1) / E[r].sum(1) > 0))
    trim = lambda x: np.sort(x)[:-max(1, int(np.ceil(len(x) * .01)))].mean()  # noqa: E731
    big = lambda g: (g["top"] >= 20).mean() * 100  # noqa: E731
    out = {"train": len(tr), "test": len(te), "top_n": len(a), "big_top": big(a), "big_all": big(b), "ret_top": a["ret"].mean(), "ret_all": b["ret"].mean(),
           "med_top": a["ret"].median(), "med_all": b["ret"].median(), "trim_top": trim(a["ret"].to_numpy()), "trim_all": trim(v), "p": p}
    ok = [out["big_top"] >= 1.3 * out["big_all"], out["ret_top"] > 0 and out["ret_top"] > out["ret_all"], p >= .95, out["trim_top"] > out["trim_all"]]
    q = pd.qcut(te["p"].rank(method="first"), 5, labels=False)
    out = {x: round(float(y), 3) for x, y in out.items()}
    return out | {"ok": "".join("O" if x else "X" for x in ok), "pass": bool(all(ok)),
                  "fifths": [{"big20": round(big(g), 1), "mean": round(g["ret"].mean(), 2), "median": round(g["ret"].median(), 2)} for _, g in te.groupby(q)],
                  "model": {"feats": FEATS, "w": [round(float(x), 4) for x in w], "med": med.round(4).tolist(), "mu": mu.round(4).tolist(), "sd": sd.round(4).tolist()}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="site")
    ap.add_argument("--bars-cache", default="")
    ap.add_argument("--end", default="2026-12-23")
    a = ap.parse_args()
    bf: dict[str, list] = {}
    for f in sorted((Path(a.src) / "ledger" / "bf").glob("*.csv.gz")):
        if f.name[:10] <= a.end:
            for r in B.read(f):
                if r["pivot"] and r["close"]:
                    bf.setdefault(r["code"], []).append(r)
    px = data.bars_bundle(Path(a.bars_cache) if a.bars_cache else None, list(bf), 1300)
    rows = []
    for c, rs in bf.items():
        d = px.get(c)
        d = None if d is None else d[d.index <= pd.Timestamp(a.end)]
        if d is not None and len(d) >= 60:
            rows += trades(rs, d)
    t = pd.DataFrame(rows)
    print("INFO|" + json.dumps({"trends": len(t), "counted": int((t["date"] <= LAST).sum()), "stocks": t["code"].nunique()}))
    t = t[t["date"] <= LAST]
    for k, v in table(t).items():
        print("TAB|" + k + " " + json.dumps(v))
    print("RANK|" + json.dumps(rank_test(t), ensure_ascii=False))


if __name__ == "__main__":
    main()
