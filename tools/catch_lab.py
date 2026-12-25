"""시험 32: 목록이 크게 간 종목을 가기 전에 올렸나. 지금 흐름 / 거래량 조건 뺀 흐름 / 다음 순위 / 합친 것.
기준은 research/list-catch-2026-12/README.md 에 재기 전에 고정.  python -m tools.catch_lab [bars11y.pkl.gz]  (lab/ 필요, 네이버 안 부름)"""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as sw

from screener import config as C, wide

from .calm_lab import PERIODS
from .cand_list import BIG, FWD, episodes

NAMES = ("지금 흐름", "거래량 조건 뺀 흐름", "다음 순위", "합친 것")


def flows(h, lo, c, v) -> tuple[np.ndarray, np.ndarray]:
    b, old = wide.flags(h, lo, c, v)["on"].to_numpy(bool), wide.RUN_VOL
    wide.RUN_VOL = 1.5                         # 시험 때의 '지금 흐름'
    try:
        return wide.flags(h, lo, c, v)["on"].to_numpy(bool), b
    finally:
        wide.RUN_VOL = old


def strength(h, lo, c) -> pd.DataFrame:
    """날마다 RS 재료(가중 수익률), 1·3·6개월 수익률, ADR20, 추세 템플릿 앞 7칸의 합 (scan.py·patterns.trend_template 와 같은 식)."""
    s, H, L = pd.Series(c), pd.Series(h), pd.Series(lo)
    m50, m150, m200 = (s.rolling(n).mean() for n in (50, 150, 200))
    tt = ((s > m150) & (s > m200)).astype(int) + (m150 > m200) + (m200 > m200.shift(21)) + ((m50 > m150) & (m50 > m200)) + (s > m50) \
        + (s >= L.rolling(252).min() * 1.30) + (s >= H.rolling(252).max() * .75)
    r = pd.DataFrame({"wr": sum(w * (s / s.shift(n) - 1) for n, w in C.RS_WEIGHTS), "tt7": tt.astype(int),
                      "adr": ((H / L - 1) * 100).rolling(20).mean(), **{f"r{n}": s / s.shift(n) - 1 for n in (21, 63, 126)}})
    r[np.arange(len(c)) < C.MIN_CANDLES - 1] = np.nan
    return r


def next_rank(day: pd.DataFrame) -> pd.Index:
    """그날 전 종목 표 → '다음 순위' 50개의 위치. day: wr·tt7·adr·r21·r63·r126·liq."""
    rs = (day["wr"].rank(pct=True) * 98 + 1).round()
    lead = np.zeros(len(day), bool)
    for n in (21, 63, 126):
        lead |= (day[f"r{n}"] >= day[f"r{n}"].quantile(1 - C.LEADER_TOP_PCT / 100)).to_numpy()
    lead &= (day["adr"] >= C.LEADER_ADR_MIN).to_numpy()
    tt = day["tt7"] + (rs >= 70)
    k = day.index[(rs >= C.RS_MIN) & (tt >= C.NEAR_TT_MIN) & day["liq"]]
    key = pd.DataFrame({"t": tt[k], "l": lead[day.index.get_indexer(k)], "r": rs[k]})
    return key.sort_values(["t", "l", "r"], ascending=False, kind="stable").index[:C.NEAR_N]


def main() -> None:
    raw = pd.read_pickle(sys.argv[1] if len(sys.argv) > 1 else "bars11/bars11y.pkl.gz")
    mk = pd.read_csv("lab/universe.csv", dtype={"code": str}).set_index("code")["market"].to_dict()
    X = []
    for k in (k for k in raw if k in mk):
        d = raw[k]
        d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)]
        if len(d) < C.MIN_CANDLES:
            continue
        h, lo, c, v = (d[z].to_numpy(float) for z in ("high", "low", "close", "volume"))
        n, r = len(c), strength(h, lo, c)
        r["liq"] = pd.Series(c * v).rolling(20).mean().to_numpy() >= (C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ)
        r["a"], r["b"] = flows(h, lo, c, v)
        r["up"] = np.nan
        r.loc[:n - FWD - 1, "up"] = sw(h, FWD)[1:].max(1) / c[:n - FWD] - 1
        r["i"], r["code"], r["date"] = np.arange(n), k, d.index.strftime("%Y-%m-%d")
        X.append(r[r["date"] >= PERIODS[0][1]])
    A = pd.concat(X, ignore_index=True)
    A["n"] = False
    for _, g in A[A["wr"].notna()].groupby("date"):
        A.loc[next_rank(g), "n"] = True
    for z in ("a", "b"):
        A[z] &= A["liq"]
    A["u"] = A["b"] | A["n"]
    A["in"] = A["up"].notna() & (A["i"] >= 250) & A["liq"]
    A["big"] = A["in"] & (A["up"] >= BIG)
    ep = []
    for _, g in A.groupby("code", sort=False):
        big, on = g["big"].to_numpy(), g[["a", "b", "n", "u"]].to_numpy()
        for s, e in episodes(big):
            ep.append((g["date"].iat[s], *(on[s:e + 1] & big[s:e + 1, None]).any(0)))
    E = pd.DataFrame(ep, columns=["date", "a", "b", "n", "u"])
    out = {}
    for t, lo_, hi_ in PERIODS:
        z, y = A[A["in"] & A["date"].between(lo_, hi_)], E[E["date"].between(lo_, hi_)]
        for q, nm in zip("abnu", NAMES):
            g = z.groupby("date")[q].sum()
            out[t, q] = (y[q].mean() * 100, g.mean())
            print(f"CATCH|{t}|{nm} " + json.dumps({"크게 간 상승": len(y), "가기 전에 올린 비율%": round(y[q].mean() * 100, 1), "하루 목록 수": [round(float(g.mean()), 1), int(g.quantile(.1)), int(g.quantile(.9))],
                  "전체 중 목록 비율%": round(z[q].mean() * 100, 1), "목록 종목이 60일 안 +50%": round(z.loc[z[q], "big"].mean() * 100, 1), "아무 종목": round(z["big"].mean() * 100, 1)}, ensure_ascii=False))
    for q, nm in zip("bnu", NAMES[1:]):
        c1, c2 = all(out[t, q][0] >= out[t, "a"][0] + 10 for t, *_ in PERIODS), all(out[t, q][1] <= 150 for t, *_ in PERIODS)
        print(f"JUDGE|{nm} 10%p 이상 더 올림 {'O' if c1 else 'X'} · 하루 150 이하 {'O' if c2 else 'X'} → {'통과' if c1 and c2 else '기준 미달'}")
    last = A["date"].max()
    print("INFO|마지막 날", last, {nm: int(A.loc[A["date"] == last, q].sum()) for q, nm in zip("abnu", NAMES)})
    print("LAST|" + json.dumps(A.loc[(A["date"] == last) & A["n"], "code"].tolist()))


if __name__ == "__main__":
    main()
