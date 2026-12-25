"""지지할 곳을 지지하고 뚫는 종목을 뚫는 순간에 사기 (30번, 연구용). 파는 법 없음.  python -m tools.flow_lab  · 기준은 research/blind-2026-12 에 재기 전에 고정"""
from __future__ import annotations

import gzip
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from screener import config as C, data

from .bench_check import bench
from .calm_lab import GAP, HOLD, N_MIN, P_UP, PERIODS
from .flow_find import BREAK, find
from .index_ma50_lab import passed
from .vcp_prob_lab import touch

W = .10


def entry(o: np.ndarray, h: np.ndarray, c: np.ndarray, m50: np.ndarray, x: dict) -> tuple[int | None, int | None]:
    """(장중에 고점을 처음 넘은 날, 종가로 처음 넘은 날). 그 전날까지 지지(A)나 50일선(B)을 깼으면 없음."""
    line = np.full(len(c), x["sup"] * (1 - BREAK)) if x["kind"] == "A" else m50
    a = b = None
    for t in range(x["i"] + 1, len(c)):
        if c[t - 1] < line[t - 1]:
            break
        if a is None and h[t] > x["top"]:
            a = t
        if c[t] > x["top"]:
            b = t
            break
    return a, b


def first(e: float, h: np.ndarray, lo: np.ndarray, c: np.ndarray, t: int, strict: bool = False) -> float:
    """t 일 장중 e 에 사서 +10% 가 먼저면 1, −10% 가 먼저(같은 날 포함)면 0. 산 날은 종가로만 (strict 는 산 날 저가도 손실로)."""
    if c[t] <= e * (1 - W) or (strict and lo[t] <= e * (1 - W)):
        return 0.
    if c[t] >= e * (1 + W):
        return 1.
    d, u = np.flatnonzero(lo[t + 1:] <= e * (1 - W)), np.flatnonzero(h[t + 1:] >= e * (1 + W))
    if not len(d) and not len(u):
        return np.nan
    return float(len(u) > 0 and (not len(d) or u[0] < d[0]))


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
    CL, lq, col = f["close"].ffill(limit=30).to_numpy(), liq.to_numpy(), {k: j for j, k in enumerate(codes)}
    seen: dict[str, list] = {}
    for n in ("", "2", "3"):
        for x in map(json.loads, Path(f"research/blind-2026-12/key{n}.jsonl").read_text().splitlines()):
            seen.setdefault(x["code"], []).append(days.get_loc(pd.Timestamp(x["date"])))
    ev, drop = [], {}

    def no(g: str, why: str) -> None:
        drop[g + " " + why] = drop.get(g + " " + why, 0) + 1
    for k in codes:
        d = raw[k]
        d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)]
        o, h, lo, c = (d[z].to_numpy(float) for z in ("open", "high", "low", "close"))
        m50 = pd.Series(c).rolling(50).mean().to_numpy()
        for x in find(raw[k], float(C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ)):
            a, b = entry(o, h, c, m50, x)
            for g, t in ((x["kind"], a), (x["kind"] + " 참고 종가 뒤", b + 1 if b is not None and b + 1 < len(c) else None)):
                if t is None:
                    no(g, "못 뚫고 취소·대기")
                elif h[t] == lo[t]:
                    no(g, "점상한가라 못 삼")
                else:
                    e = max(o[t], x["top"]) if g in "AB" else o[t]
                    ev.append((g, k, d.index[t], e, first(e, h, lo, c, t) if g in "AB" else None, first(e, h, lo, c, t, True) if g in "AB" else None, x, c[t] > x["top"]))
    for r in pd.concat([passed("old", "2022-10-31"), passed("site", "2026-09-30")]).drop_duplicates(["code", "date"]).itertuples():
        i = days.get_indexer([pd.Timestamp(r.date)])[0]
        if r.code in col and 0 <= i < len(days) - 1 and not np.isnan(O[i + 1, col[r.code]]):
            ev.append(("지금 방식", r.code, days[i + 1], O[i + 1, col[r.code]], None, None, {"i": -1, "date": r.date}, True))
    memo, out = {}, []
    for g, k, dt, e, up, hard, x, held in ev:
        i, j = days.get_indexer([dt])[0], col[k]
        s = days.get_indexer([pd.Timestamp(x["date"])])[0]
        why = ("날짜 없음" if min(i, s) < 1 else "보여 준 차트" if any(abs(q - i) <= 60 or abs(q - s) <= 60 for q in seen.get(k, [])) else "기간 밖" if not PERIODS[0][1] <= str(dt.date()) <= PERIODS[1][2] else "60일 안 지남" if i + HOLD - 1 >= len(days) else "")
        if why:
            no(g, why)
            continue
        if i not in memo:
            t = touch(O, H, L, i - 1, W)
            memo[i] = t, float(np.nanmean(t[lq[i]]))
        t, al = memo[i]
        if up is None:
            up = hard = t[j]
        out.append({"g": g, "code": k, "date": str(dt.date()), "sig": x["date"], "e": e, "top": x.get("top"), "why": x.get("why", ""), "wait": i - s, "held": held, "up": up, "hard": hard, "all": al, "ret": (CL[i + HOLD - 1, j] / e - 1) * 100,
                    "hi": (np.nanmax(H[i + 1:i + HOLD, j]) / e - 1) * 100, **{n: (cl[i + HOLD - 1] / op[i] - 1) * 100 for n, (op, cl) in B.items()}})
    d = pd.DataFrame(out)
    print("INFO|뺀 것", json.dumps(drop, ensure_ascii=False), "마지막 날", days[-1].date(), "종가 빈 것", int(d["ret"].isna().sum()))

    def line(tag: str, x: pd.DataFrame) -> dict:
        if len(x) < 5:
            return {}
        z = x[x["up"].notna()]
        r = {"n": len(x), "안닿음": int(x["up"].isna().sum()), "먼저오름": round(z["up"].mean() * 100, 1), "엄하게": round(x["hard"].mean() * 100, 1), "같은날모두": round(z["all"].mean() * 100, 1), "60일뒤": round(x["ret"].mean(), 2), "가운데": round(x["ret"].median(), 2),
             **{n: round(x[n].mean(), 2) for n in ("평균 종목", "반도체 둘 뺀 코스피", "코스피")}, "최고": round(x["hi"].median(), 1), "+20닿음": round((x["hi"] >= 20).mean() * 100, 1), "+50닿음": round((x["hi"] >= 50).mean() * 100, 1), "그날종가도위": round(x["held"].mean() * 100, 1), "기다린날": int(x["wait"].median())}
        for nm, v in (("확률차95%", (z["up"] - z["all"]) * 100), ("평균종목차95%", x["ret"] - x["평균 종목"])):
            m = v.groupby(x["date"].str[:7]).agg(["sum", "count"]).to_numpy()
            q = np.random.default_rng(7).integers(0, len(m), (5000, len(m)))
            r[nm] = np.percentile(m[q, 0].sum(1) / m[q, 1].sum(1), [2.5, 97.5]).round(1).tolist()
        print(f"RES|{tag} " + json.dumps(r, ensure_ascii=False))
        return r
    ok: dict[str, list] = {"A": [], "B": []}
    for p, a, b in PERIODS:
        w = d[(d["date"] >= a) & (d["date"] <= b)]
        x = {g: line(f"{p} {g}", w[w["g"] == g]) for g in ("A", "B", "지금 방식", "A 참고 종가 뒤", "B 참고 종가 뒤")}
        for why in ("이전 고점", "매물대"):
            line(f"{p} A 참고 {why}", w[(w["g"] == "A") & (w["why"] == why)])
        for g in ok:
            y = x[g]
            c = [bool(v) for v in (y["n"] >= N_MIN, y["먼저오름"] >= P_UP, y["먼저오름"] - y["같은날모두"] >= GAP and y["먼저오름"] > x["지금 방식"]["먼저오름"], y["60일뒤"] > max(y["평균 종목"], y["반도체 둘 뺀 코스피"]))]
            print(f"JUDGE|{p} {g}", c)
            ok[g] += c
    print("JUDGE|", {g: "통과" if all(c) else "기준 미달" for g, c in ok.items()})
    for g in ok:
        for yy, x in d[d["g"] == g].groupby(d["date"].str[:4]):
            line(f"해 {yy} {g}", x)
        for r in d[(d["g"] == g) & (d["date"] > "2018")].sample(4, random_state=5).itertuples():
            print("EX|" + json.dumps({"g": g, "code": r.code, "sig": r.sig, "buy": r.date, "top": r.top, "e": r.e, "up": r.up, "ret": round(r.ret, 2)}))


if __name__ == "__main__":
    main()
