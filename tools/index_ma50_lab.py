"""지수가 50일선 아래면 비중을 줄이거나 쉬기 (연구용).  python -m tools.index_ma50_lab --src old [--recent site]

정의·통과 기준은 research/index-ma50-2026-12/README.md 에 측정 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

from screener import data

from . import bo_stats as S
from .regime_lab import p_better, ratio
from .trend_lab import p_pos

LAST, P_MIN, GAP = "2022-10-31", .975, .10
WAYS = {"절반": .5, "쉬기": 0.}


def above50(index: dict[str, pd.DataFrame]) -> dict[tuple[str, str], bool]:
    out = {}
    for m, d in index.items():
        c = d["close"]
        a = (c > c.rolling(50).mean())[49:]
        out |= {(k.strftime("%Y-%m-%d"), m): bool(v) for k, v in a.items()}
    return out


def drawdown(v: np.ndarray) -> float:
    c = np.concatenate([[0.], np.cumsum(v)])
    return float((c - np.maximum.accumulate(c)).min())


def measure(R, on, size, date, mid) -> dict:
    """R·on·size·date 는 날짜순."""
    e, month = date < mid, np.array([d[:7] for d in date])
    eq = np.ones(len(R))
    parts = {"all": np.ones(len(R), bool), "early": e, "late": ~e}
    f = lambda w: {k: round(ratio(R[i], w[i]), 3) for k, i in parts.items()}  # noqa: E731
    out = {"n": len(R), "n_on": int(on.sum()), "equal": f(eq), "now": f(size), "on": f(on.astype(float)), "off": f((~on).astype(float)),
           "p_on_pos": round(p_pos(R[on], month[on]), 3), "dd_equal": round(drawdown(R), 1), "ways": {}}
    for name, off in WAYS.items():
        w = np.where(on, 1., off)
        s, p = f(w), p_better(R, w, eq, month, n=20000)
        ok = [all(s[k] > out["equal"][k] for k in ("early", "late")), all(s[k] > out["now"][k] for k in ("early", "late")), p >= P_MIN,
              out["on"]["all"] - out["off"]["all"] >= GAP, out["off"]["early"] < 0 and out["off"]["late"] < 0]
        out["ways"][name] = s | {"p": round(p, 3), "ok": "".join("O" if o else "X" for o in ok), "pass": all(ok), "dd": round(drawdown(R * w), 1)}
    return out


def passed(src: str, last: str) -> pd.DataFrame:
    x = S.load_exits(src).merge(S._read_dir(src, "bo")[["date", "code", "setup", "cancel"]], on=["date", "code", "setup"], how="left")
    for c in ("card_R", "choch_R", "main_R", "size", "dropped"):
        x[c] = pd.to_numeric(x[c], errors="coerce")
    x = x[(pd.to_numeric(x["cancel"], errors="coerce").fillna(0) == 0) & (x["date"] <= last)].dropna(subset=["card_R", "main_R", "choch_R"])
    return S.dedupe(x[(x["status"] == "C") & (x["dropped"] == 0)]).sort_values(["date", "code"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="old")
    ap.add_argument("--recent", default="")
    a = ap.parse_args()
    index = {m: data.ohlcv(m, 3000) for m in ("KOSPI", "KOSDAQ")}
    up = above50(index)
    print("INFO|" + json.dumps({m: [str(d.index[0].date()), str(d.index[-1].date()), len(d)] for m, d in index.items()}))
    for tag, src, last, mid in (("옛날", a.src, LAST, "2019-06-05"), ("최근", a.recent, "9999", "2024-12-03")):
        if not src:
            continue
        p = passed(src, last)
        on = np.array([up.get(k) for k in zip(p["date"], p["market"])], object)
        assert all(v is not None for v in on), int(sum(v is None for v in on))
        on, date, size = on.astype(bool), p["date"].to_numpy(str), p["size"].to_numpy(float)
        assert not np.isnan(size).any()
        for r in ("card", "choch"):
            print(f"RES|{tag} {r} " + json.dumps(measure(p[f"{r}_R"].to_numpy(float), on, size, date, mid), ensure_ascii=False))
        y = p.assign(on=np.where(on, "켜짐", "꺼짐"), y=p["date"].str[:4]).groupby(["y", "on"])["card_R"].agg(["size", "mean"]).round(2)
        print(f"YEAR|{tag} " + json.dumps({f"{k[0]} {k[1]}": [int(v["size"]), float(v["mean"])] for k, v in y.iterrows()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
