"""지금 방식 + 조용한 종목 (28번, 연구용). 고르는 실력만: 파는 법 없음.  python -m tools.calm_lab  · 기준은 research/blind-2026-12 에 재기 전에 고정"""
from __future__ import annotations

import gzip
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from screener import data

from .bench_check import bench
from .index_ma50_lab import passed
from .vcp_prob_lab import touch

ADR_MAX, UP_MAX, HOLD = 4.5, 40., 60
PERIODS = (("옛날", "2016-01-01", "2022-10-31"), ("최근", "2022-11-01", "2026-09-30"))
N_MIN, P_UP, GAP = 100, 60., 10.
KEY = Path("research/blind-2026-12/key.jsonl")


def calm(d: pd.DataFrame, date: str) -> tuple[float, float]:
    """(돌파 전날까지 20일 평균 고저폭 %, 돌파한 날까지 61일 최저가에서 오른 %). 가린 차트와 같은 계산."""
    d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)].loc[:date]
    h, lo = d["high"].to_numpy(float), d["low"].to_numpy(float)
    if len(d) < 61:
        return np.nan, np.nan
    return float((h[-21:-1] / lo[-21:-1] - 1).mean() * 100), float((d["close"].iloc[-1] / lo[-61:].min() - 1) * 100)


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    u = data.universe()
    mk = dict(zip(u["code"], u["market"]))
    codes = [k for k in raw if k in mk]
    ks = data.ohlcv("KOSPI", 3000)[["open", "close"]].astype(float)
    days = ks.index
    f = {x: pd.DataFrame({k: raw[k][x].astype(float) for k in codes}).reindex(days) for x in ("open", "high", "low", "close", "volume")}
    B, _, _, _, liq = bench(f, codes, mk, u, ks)
    O, H, L = (f[x].where(f[x] > 0).to_numpy() for x in ("open", "high", "low"))
    CL = f["close"].ffill(limit=30).to_numpy()
    lq, col = liq.to_numpy(), {k: j for j, k in enumerate(codes)}
    key = [json.loads(x) for x in KEY.read_text().splitlines()]
    print("KEY|규칙 통과 번호", [x["no"] for x in key if (lambda a, b: a <= ADR_MAX and b <= UP_MAX)(*calm(raw[x["code"]], x["date"]))])
    seen, out, drop = {(x["code"], x["date"]) for x in key}, [], {}
    src = pd.concat([passed("old", "2022-10-31"), passed("site", "2026-09-30")]).drop_duplicates(["code", "date"])
    memo: dict = {}
    for r in src.itertuples():
        i = days.get_indexer([pd.Timestamp(r.date)])[0]
        why = "종목 없음" if r.code not in col else "가린 차트" if (r.code, r.date) in seen else "기간 밖" if i < 0 or not PERIODS[0][1] <= r.date <= PERIODS[1][2] else "60일 안 지남" if i + HOLD >= len(days) else ""
        if not why and np.isnan(O[i + 1, col[r.code]]):
            why = "다음 날 못 삼"
        a, b = (np.nan, np.nan) if why else calm(raw[r.code], r.date)
        if not why and np.isnan(a):
            why = "일봉 부족"
        if why:
            drop[why] = drop.get(why, 0) + 1
            continue
        j = col[r.code]
        if i not in memo:
            t = touch(O, H, L, i, .1)
            z = t[lq[i + 1]]
            memo[i] = t, float(np.nanmean(z))
        t, al = memo[i]
        e = O[i + 1, j]
        out.append({"code": r.code, "date": r.date, "setup": r.setup, "adr": a, "low60": b, "up": t[j], "all": al, "ret": (CL[i + HOLD, j] / e - 1) * 100,
                    "hi": (np.nanmax(H[i + 1:i + HOLD + 1, j]) / e - 1) * 100, "lo": (np.nanmin(L[i + 1:i + HOLD + 1, j]) / e - 1) * 100, **{n: (cl[i + HOLD] / op[i + 1] - 1) * 100 for n, (op, cl) in B.items()}})
    d = pd.DataFrame(out)
    print("INFO|뺀 것", json.dumps(drop, ensure_ascii=False), "마지막 날", days[-1].date(), "종가 빈 것", int(d["ret"].isna().sum()))
    A1, A2 = d["adr"] <= ADR_MAX, d["low60"] <= UP_MAX

    def line(tag: str, x: pd.DataFrame) -> dict:
        if len(x) < 5:
            return {}
        z = x[x["up"].notna()]
        r = {"n": len(x), "안닿음": int(x["up"].isna().sum()), "먼저오름": round(z["up"].mean() * 100, 1), "같은날모두": round(z["all"].mean() * 100, 1), "60일뒤": round(x["ret"].mean(), 2), "가운데": round(x["ret"].median(), 2),
             "60일뒤이익": round((x["ret"] > 0).mean() * 100, 1), **{n: round(x[n].mean(), 2) for n in ("평균 종목", "반도체 둘 뺀 코스피", "코스피")}, "최고": round(x["hi"].median(), 1), "최저": round(x["lo"].median(), 1), "+20닿음": round((x["hi"] >= 20).mean() * 100, 1)}
        for nm, v in (("확률차95%", (z["up"] - z["all"]) * 100), ("평균종목차95%", x["ret"] - x["평균 종목"])):
            m = v.groupby(x["date"].str[:7]).agg(["sum", "count"]).to_numpy()
            g = np.random.default_rng(7).integers(0, len(m), (5000, len(m)))
            r[nm] = np.percentile(m[g, 0].sum(1) / m[g, 1].sum(1), [2.5, 97.5]).round(1).tolist()
        print(f"RES|{tag} " + json.dumps(r, ensure_ascii=False))
        return r
    ok = []
    for p, a, b in PERIODS:
        t = (d["date"] >= a) & (d["date"] <= b)
        x, y = line(f"{p} 조용한 것", d[t & A1 & A2]), line(f"{p} 나머지", d[t & ~(A1 & A2)])
        line(f"{p} 지금 방식 전체", d[t])
        line(f"{p} 참고 출렁임만", d[t & A1])
        line(f"{p} 참고 덜 오름만", d[t & A2])
        c = [x["n"] >= N_MIN, x["먼저오름"] >= P_UP, x["먼저오름"] - x["같은날모두"] >= GAP and x["먼저오름"] > y["먼저오름"], x["60일뒤"] > max(x["평균 종목"], x["반도체 둘 뺀 코스피"])]
        print(f"JUDGE|{p}", c)
        ok += c
    print("JUDGE|", "통과" if all(ok) else "기준 미달")
    for yy, x in d[A1 & A2].groupby(d["date"].str[:4]):
        line(f"해 {yy} 조용한 것", x)
    for r in d[A1 & A2 & d["up"].notna()].sample(12, random_state=3).itertuples():
        print("EX|" + json.dumps({"code": r.code, "date": r.date, "adr": round(r.adr, 2), "low60": round(r.low60, 1), "up": r.up, "ret": round(r.ret, 2)}))


if __name__ == "__main__":
    main()
