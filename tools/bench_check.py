"""비교 대상 확인 (참고용, 합격 여부를 정하지 않는다): 코스피가 반도체 두 종목 때문에 올랐나.  python -m tools.bench_check

이미 잰 매매(26번 정석, 지금 방식)를 ㉠ 코스피 ㉡ 삼성전자·SK하이닉스를 뺀 코스피(근사) ㉢ 거래대금 기준을 넘는 종목의 평균 과 같은 기간으로 비교.
㉡ 은 지금 상장 주식 수 × 옛 수정주가로 만든 근사값이라 증자·없어진 종목이 빠져 있다.
"""
from __future__ import annotations

import gzip
import json
import pickle

import numpy as np
import pandas as pd

from screener import config as C, data
from screener.exits import Prep

from .account_lab import clean
from .index_ma50_lab import passed
from .vcp_find import find_user
from .vcp_prob_lab import PERIODS, ride, stairs

CHIP = ("005930", "000660")


def bench(f: dict, codes: list, mk: dict, u: pd.DataFrame, ks: pd.DataFrame) -> tuple[dict, pd.DataFrame, pd.Series, pd.Series, pd.DataFrame]:
    """비교 대상마다 (시가 기준 누적, 종가 기준 누적). 뒤는 연도별 출력에 쓰는 중간값과 거래대금 통과표 (하루 전 기준)."""
    c, o = f["close"].ffill(limit=30), f["open"].where(f["open"] > 0)
    floor = pd.Series({k: C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ for k in codes})
    liq = ((f["close"] * f["volume"]).rolling(20, min_periods=20).mean().ge(floor, axis=1) & (f["close"].notna().cumsum() >= C.MIN_CANDLES)).shift(1, fill_value=False)
    night, day = (o / c.shift(1) - 1).clip(-.35, .35), (f["close"] / o - 1).clip(-.5, .5)          # 밤사이, 낮
    cap = u.set_index("code")["mcap_eok"].reindex(codes).astype(float) * 1e8
    sh = cap / c.iloc[-1]
    W = (c.shift(1) * sh)
    kospi = pd.Series({k: mk[k] == "KOSPI" for k in codes})
    ex = kospi & ~kospi.index.isin(CHIP)

    def two(w: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """(낮 시가 기준 누적, 종가 기준 누적)"""
        w = w.where(night.notna() & day.notna(), 0.).fillna(0.)
        n, d = ((night.fillna(0) * w).sum(axis=1) / w.sum(axis=1)).fillna(0), ((day.fillna(0) * w).sum(axis=1) / w.sum(axis=1)).fillna(0)
        cl = ((1 + n) * (1 + d)).cumprod()
        return (cl.shift(1, fill_value=1.) * (1 + n)).to_numpy(), cl.to_numpy()
    B = {"코스피": (ks["open"].to_numpy(), ks["close"].to_numpy()), "코스피 다시 만든 것": two(W * kospi.astype(float)), "반도체 둘 뺀 코스피": two(W * ex.astype(float)), "평균 종목": two(liq.astype(float))}
    return B, W, kospi, floor, liq


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    u = data.universe()
    mk = dict(zip(u["code"], u["market"]))
    codes = [k for k in raw if k in mk]
    ks = data.ohlcv("KOSPI", 3000)[["open", "close"]].astype(float)
    days = ks.index
    f = {x: pd.DataFrame({k: raw[k][x].astype(float) for k in codes}).reindex(days) for x in ("open", "close", "volume")}
    B, W, kospi, floor, _ = bench(f, codes, mk, u, ks)
    y = days.year.astype(str)
    for n, (_, cl) in B.items():
        s = pd.Series(cl, index=days)
        e = s.groupby(y).last()
        print("YEAR|" + n, json.dumps({k: round((e[k] / (e.shift(1)[k] if i else s.iloc[0]) - 1) * 100, 1) for i, k in enumerate(e.index)}, ensure_ascii=False))
    print("YEAR|두 종목 비중", json.dumps({k: round(float(v), 2) for k, v in (W[list(CHIP)].sum(axis=1) / (W * kospi.astype(float)).sum(axis=1)).groupby(y).last().items()}))
    rows = [("정석", k, x["date"], np.nan) for k in codes for x in find_user(raw[k], float(floor[k]))]
    for src, last in (("old", "2022-10-31"), ("site", "2026-10-31")):
        rows += [("지금 방식", r.code, r.date, float(r.stop) / float(r.entry)) for r in passed(src, last).itertuples()]
    preps, out = {}, []
    for g, k, dt, ratio in rows:
        if k not in mk or k not in raw or not PERIODS[0][1] <= dt <= PERIODS[1][2]:
            continue
        P = preps.get(k) or preps.setdefault(k, Prep(clean(raw[k])))
        q = P.idx.get_indexer([pd.Timestamp(dt)])[0]
        if q < 0 or q + 1 >= len(P.c) or (g != "정석" and ratio >= 1):
            continue
        e = P.o[q + 1]
        ret, kk, live, ups = stairs(P, q) if g == "정석" else (*ride(P, q, e * ratio), 1)
        a, b = days.get_indexer([P.idx[q + 1], P.idx[kk]])
        if min(a, b) < 0:
            continue
        out.append({"g": g, "date": dt, "ret": ret, **{n: ((cl if live or not ups else op)[b] / op[a] - 1) * 100 for n, (op, cl) in B.items()}})
    d = pd.DataFrame(out)
    names = list(B)
    for g, z in d.groupby("g"):
        groups = [(t, z[(z["date"] >= a) & (z["date"] <= b)]) for t, a, b in PERIODS] + [("2025년 전까지 (2022-11~2024)", z[(z["date"] >= "2022-11-01") & (z["date"] < "2025")]), ("2025년부터", z[z["date"] >= "2025"])] + list(z.groupby(z["date"].str[:4]))
        for t, x in groups:
            r = {"n": len(x), "매매": round(x["ret"].mean(), 2), **{n: round(x[n].mean(), 2) for n in names}}
            for n in ("반도체 둘 뺀 코스피", "평균 종목"):
                m = (x["ret"] - x[n]).groupby(x["date"].str[:7]).agg(["sum", "count"]).to_numpy()
                i = np.random.default_rng(7).integers(0, len(m), (5000, len(m)))
                r[n + " 차이95%"] = np.percentile(m[i, 0].sum(1) / m[i, 1].sum(1), [2.5, 97.5]).round(2).tolist()
            print(f"BENCH|{g} {t} " + json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    main()
