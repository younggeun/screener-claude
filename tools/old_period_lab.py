"""한 번도 안 본 기간(2016 ~ 2022-10)에서 후보 4가지 시험 (연구용).

python -m tools.old_period_lab --src old --bars-cache bars11/bars11y.pkl.gz
정의·통과 기준은 research/old-period-2026-12/README.md 에 일봉을 받기 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from screener import breakouts as B, data

from . import bo_stats as S, dryup_lab as D, dryup_near as N, trend_lab as T

LAST, EX, P_MIN, MARGIN = "2022-10-31", "card", .99, .10
NAMES = {"1": "고점 근처 조용", "2": "손절폭 초과 플래그", "3": "눌림 B", "4": "눌림 C"}


def judge(r: dict) -> dict:
    """trend_lab.check 결과에 이번 기준(6: 99%, 8: +0.10R)을 붙임."""
    ok = [r["n"] >= 200, r["early"] > 0 and r["late"] > 0, r["trim1"] > 0, r["cap5"] > 0, r["cost"] > 0, r["p"] >= P_MIN,
          r["early"] > r["base_early"] and r["late"] > r["base_late"], r["avg"] >= MARGIN]
    say = "통과" if all(ok) else "판단 못 함" if not ok[0] and all(ok[1:]) else "탈락"
    return r | {"ok": "".join("O" if o else "X" for o in ok), "pass": say}


def extra(g: pd.DataFrame) -> dict:
    s = np.sort(g["R"].to_numpy(float))[::-1]
    return {"no_top5": round(float(s[5:].mean()), 3), "months": int(g["date"].str[:7].nunique()), "codes": int(g["code"].nunique()),
            "year": {k: [len(x), round(float(x.mean()), 2)] for k, x in g.groupby(g["date"].str[:4])["R"]}}


def job(code: str):
    keep = lambda rs, k: [r for r in rs if r[k] <= LAST]  # noqa: E731
    r1, c1 = N.walk(code)
    r2, c2 = T.walk(code) if code in T.G["bf"] else ([], [])
    return (keep([r for r in r1 if r["lim"] == 3 and r["ex"] == EX], "date"), keep([c for c in c1 if c[0] == EX], 3),
            keep([r for r in r2 if r["ex"] == EX], "date"), keep([c for c in c2 if c[0] == EX], 3))


def ledger(src: str) -> tuple[pd.DataFrame, str]:
    """돌파 장부 + 매도 결과 (tools/wide_flag_lab.py 와 같은 거르기)."""
    x = S.load_exits(src).merge(S._read_dir(src, "bo")[["date", "code", "setup", "cancel"]], on=["date", "code", "setup"], how="left")
    for c in ("from_high", "risk_pct", "rs", "pivot", "stop", "close", "dropped", *(f"{r}_{k}" for r in S.RULE_NAMES for k in ("R", "pnl"))):
        x[c] = pd.to_numeric(x[c], errors="coerce")
    x = x[(pd.to_numeric(x["cancel"], errors="coerce").fillna(0) == 0) & (x["date"] <= LAST)].dropna(subset=["card_R", "main_R", "choch_R"])
    x["lead"] = x["leader"].astype(str).isin(["1", "True", "1.0"])
    x["flag"] = x["setup"].astype(str).str.startswith("플래그")
    x["wide"] = x["why"].fillna("").astype(str).str.startswith("손절폭") & (x["status"] != "C")
    return x


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="old")
    ap.add_argument("--bars-cache", default="bars11/bars11y.pkl.gz")
    a = ap.parse_args()
    days, all_, piv = [], {}, {}
    for f in sorted((Path(a.src) / "ledger" / "bf").glob("*.csv.gz")):
        days.append(f.name[:10])
        for r in B.read(f):
            if r["pivot"] and r["close"]:
                all_.setdefault(r["code"], set()).add(r["date"])
                if not r["setup"].startswith("EP 당일"):
                    piv.setdefault(r["code"], []).append((r["date"], float(r["pivot"]), float(r["close"])))
    assert days[-1] <= LAST, days[-1]
    mid = days[len(days) // 2]
    prices = data.bars_bundle(Path(a.bars_cache), list(all_), 3000)
    # 파는 날까지 결과가 다 나오도록 60거래일 넘게 뒤까지 둔다. 신호는 LAST 까지만 센다
    prices = {c: d[d.index <= pd.Timestamp("2023-06-30")] for c, d in prices.items() if c in all_}
    prices = {c: d for c, d in prices.items() if len(d) >= 60}
    D.G.update(prices=prices, bf=all_)
    T.G.update(prices=prices, bf=piv)
    out = [[], [], [], []]
    with Pool(os.cpu_count()) as pool:
        for res in pool.imap_unordered(job, list(prices), chunksize=8):
            for o, r in zip(out, res):
                o += r
    cols = ["ex", "month", "bin", "date", "R"]
    near, cn, pull, cp = pd.DataFrame(out[0]), pd.DataFrame(out[1], columns=cols), pd.DataFrame(out[2]), pd.DataFrame(out[3], columns=cols)
    x = ledger(a.src)
    pick = x["lead"] & x["wide"] & (x["from_high"] >= -15)
    asR = lambda t: t.assign(R=t["card_R"], pnl=t["card_pnl"], risk=t["risk_pct"], hold=pd.to_numeric(t["card_hold"]))  # noqa: E731
    wide, other = asR(S.dedupe(x[pick & x["flag"]])), S.dedupe(x[pick & ~x["flag"]])
    res = {"1": (near, cn), "3": (pull[pull["way"] == "B"], cp), "4": (pull[pull["way"] == "C"], cp)}
    for k in NAMES:
        if k == "2":
            g = wide
            r = T.check(g, cp, mid) | {"base_early": round(float(other.loc[other["date"] < mid, "card_R"].mean()), 3),
                                       "base_late": round(float(other.loc[other["date"] >= mid, "card_R"].mean()), 3)}
        else:
            g = res[k][0]
            r = T.check(g, res[k][1], mid)
        print(f"RES|{k} {NAMES[k]} " + json.dumps(judge(r) | extra(g), ensure_ascii=False))
        for q in g.nlargest(6, "R")[["code", "date", "pnl", "R", "risk", "hold"]].round(2).to_dict("records"):
            print(f"TOP|{k} " + json.dumps(q, ensure_ascii=False))
    p = S.dedupe(x[(x["status"] == "C") & (x["dropped"] == 0)])
    for name, t in (("통과", p), ("전체", S.dedupe(x))):
        for r in S.RULE_NAMES:
            v = t[f"{r}_R"].dropna()
            y = v.groupby(t.loc[v.index, "date"].str[:4]).agg(["size", "mean"]).round(2)
            print(f"REF|{name} {r} " + json.dumps(S.rule_stat(t, r) | {"early": round(float(v[t["date"] < mid].mean()), 3),
                  "late": round(float(v[t["date"] >= mid].mean()), 3), "year": {k: [int(q["size"]), float(q["mean"])] for k, q in y.iterrows()}}, ensure_ascii=False))
    for g, t in p.groupby(p["regime"].astype(str)):
        print(f"REF|국면 {g} n={len(t)} card {t['card_R'].mean():+.3f} main {t['main_R'].mean():+.3f} choch {t['choch_R'].mean():+.3f}")
    print("INFO|" + json.dumps({"period": [days[0], days[-1]], "days": len(days), "mid": mid, "stocks": len(prices), "ledger": len(x),
                                "last_signal": [max(near["date"]), max(pull["date"]), max(x["date"])]}))


if __name__ == "__main__":
    main()
