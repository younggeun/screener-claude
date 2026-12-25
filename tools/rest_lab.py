"""쉬었다가 고점을 넘는 종목 (29번 가·나·다, 연구용). 파는 법 없음.  python -m tools.rest_lab  · 기준은 research/blind-2026-12 에 재기 전에 고정"""
from __future__ import annotations

import gzip
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as sw

from screener import data

from .bench_check import bench
from .calm_lab import GAP, HOLD, N_MIN, P_UP, PERIODS
from .index_ma50_lab import passed
from .vcp_prob_lab import touch

LOOK, REST, UNDER, NEAR = 60, 8, .05, 10
KEYS = [Path(f"research/blind-2026-12/key{x}.jsonl") for x in ("", "2")]


def shape(d: pd.DataFrame) -> pd.DataFrame:
    """날마다 앞 60거래일 고점(peak)과 쉰 날(rest), 가·나·다 모양인지. 그날까지의 값만 씀. 거래 없는 날은 뺌."""
    d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)]
    if len(d) <= LOOK:
        return pd.DataFrame()
    h, c, v = (d[k].to_numpy(float) for k in ("high", "close", "volume"))
    w = sw(h, LOOK)[:-1]                                              # i 앞 60개 (i = LOOK..)
    a = w.argmax(1)
    r = pd.DataFrame({"peak": w.max(1), "rest": LOOK - 1 - a, "pid": np.arange(len(a)) + a, "close": c[LOOK:]}, index=d.index[LOOK:])
    s = d["close"].astype(float)
    m50, m200 = s.rolling(50).mean(), s.rolling(200).mean()
    up = ((s > m50) & (m50 > m200)).loc[r.index]
    hold = (s > m50).astype(float).shift(1).rolling(NEAR).min().loc[r.index] == 1
    h10, v5 = d["high"].astype(float).shift(1).rolling(NEAR).max().loc[r.index], d["volume"].astype(float).shift(1).rolling(5).mean().loc[r.index]
    ok, wait = r["rest"] >= REST, (r["close"] <= r["peak"]) & (r["close"] >= r["peak"] * (1 - UNDER))
    r["가"] = ok & (r["close"] > r["peak"])
    r["나"] = ok & wait & up
    r["다"] = r["나"] & hold & (r["close"] > h10) & (v[LOOK:] > v5)
    return r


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
    S = {k: shape(raw[k]) for k in codes}
    cards = [json.loads(x) for p in KEYS for x in p.read_text().splitlines()]
    at = lambda x, back=0: S[x["code"]].iloc[S[x["code"]].index.get_loc(pd.Timestamp(x["date"])) - back]  # noqa: E731
    print("KEY|가 모양 (31~60)", [x["no"] for x in cards if x["no"] > 30 and at(x)["가"]], "전날 다 모양", [x["no"] for x in cards if x["no"] > 30 and at(x, 1)["다"]])
    ban = {(x["code"], i - b) for x in cards for i in [days.get_loc(pd.Timestamp(x["date"]))] for b in range(LOOK + 1)}
    pos = {str(d.date()): i for i, d in enumerate(days)}
    src = pd.concat([passed("old", "2022-10-31"), passed("site", "2026-09-30")]).drop_duplicates(["code", "date"])
    ev = [("가" if S[r.code].at[pd.Timestamp(r.date), "가"] else "나머지", r.code, r.date) for r in src.itertuples() if r.code in col and r.date in pos and pd.Timestamp(r.date) in S[r.code].index]
    for k in codes:
        z = S[k]
        if len(z):
            z = z.assign(date=z.index.strftime("%Y-%m-%d"))
            z = z[z["date"].isin(pos)]
            z = z[[lq[min(pos[t] + 1, len(days) - 1), col[k]] for t in z["date"]]]
            for g in "나다":
                ev += [(g, k, t) for t in z[z[g]].drop_duplicates("pid")["date"]]
    memo, out, drop = {}, [], {}
    for g, k, dt in ev:
        i, j = pos[dt], col[k]
        why = "가린 차트" if (k, i) in ban else "기간 밖" if not PERIODS[0][1] <= dt <= PERIODS[1][2] else "60일 안 지남" if i + HOLD >= len(days) else "다음 날 못 삼" if np.isnan(O[i + 1, j]) else ""
        if why:
            drop[g + " " + why] = drop.get(g + " " + why, 0) + 1
            continue
        if i not in memo:
            t = touch(O, H, L, i, .1)
            memo[i] = t, float(np.nanmean(t[lq[i + 1]]))
        t, al = memo[i]
        e, z = O[i + 1, j], S[k].loc[days[i]]
        out.append({"g": g, "code": k, "date": dt, "up": t[j], "all": al, "ret": (CL[i + HOLD, j] / e - 1) * 100, "hi": (np.nanmax(H[i + 1:i + HOLD + 1, j]) / e - 1) * 100,
                    "broke": bool(np.nanmax(f["close"].to_numpy()[i + 1:i + 21, j]) > z["peak"]), "peak": z["peak"], "rest": z["rest"], **{n: (cl[i + HOLD] / op[i + 1] - 1) * 100 for n, (op, cl) in B.items()}})
    d = pd.DataFrame(out)
    print("INFO|뺀 것", json.dumps(drop, ensure_ascii=False), "마지막 날", days[-1].date(), "종가 빈 것", int(d["ret"].isna().sum()))

    def line(tag: str, x: pd.DataFrame) -> dict:
        if len(x) < 5:
            return {}
        z = x[x["up"].notna()]
        r = {"n": len(x), "안닿음": int(x["up"].isna().sum()), "먼저오름": round(z["up"].mean() * 100, 1), "같은날모두": round(z["all"].mean() * 100, 1), "60일뒤": round(x["ret"].mean(), 2), "가운데": round(x["ret"].median(), 2),
             **{n: round(x[n].mean(), 2) for n in ("평균 종목", "반도체 둘 뺀 코스피", "코스피")}, "최고": round(x["hi"].median(), 1), "+20닿음": round((x["hi"] >= 20).mean() * 100, 1), "20일안돌파": round(x["broke"].mean() * 100, 1)}
        for nm, v in (("확률차95%", (z["up"] - z["all"]) * 100), ("평균종목차95%", x["ret"] - x["평균 종목"])):
            m = v.groupby(x["date"].str[:7]).agg(["sum", "count"]).to_numpy()
            q = np.random.default_rng(7).integers(0, len(m), (5000, len(m)))
            r[nm] = np.percentile(m[q, 0].sum(1) / m[q, 1].sum(1), [2.5, 97.5]).round(1).tolist()
        print(f"RES|{tag} " + json.dumps(r, ensure_ascii=False))
        return r
    ok: dict[str, list] = {"가": [], "나": [], "다": []}
    for p, a, b in PERIODS:
        x = {g: line(f"{p} {g}", d[(d["g"] == g) & (d["date"] >= a) & (d["date"] <= b)]) for g in ("가", "나머지", "나", "다")}
        for g in ok:
            y, o = x[g], x["나머지" if g == "가" else "가"]
            c = [bool(v) for v in (y["n"] >= N_MIN, y["먼저오름"] >= P_UP, y["먼저오름"] - y["같은날모두"] >= GAP and y["먼저오름"] > o["먼저오름"], y["60일뒤"] > max(y["평균 종목"], y["반도체 둘 뺀 코스피"]))]
            print(f"JUDGE|{p} {g}", c)
            ok[g] += c
    print("JUDGE|", {g: "통과" if all(c) else "기준 미달" for g, c in ok.items()})
    for g in ok:
        for yy, x in d[d["g"] == g].groupby(d["date"].str[:4]):
            line(f"해 {yy} {g}", x)
        for r in d[(d["g"] == g) & (d["date"] > "2017")].sample(3, random_state=5).itertuples():
            print("EX|" + json.dumps({"g": g, "code": r.code, "date": r.date, "peak": float(r.peak), "rest": int(r.rest), "up": r.up, "ret": round(r.ret, 2)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
