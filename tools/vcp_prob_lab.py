"""정석 자리의 오를 확률과 추세를 끝까지 탔을 때의 수익 (연구용).  python -m tools.vcp_prob_lab --src old --recent site --bars bars11/bars11y.pkl.gz

정의·통과 기준은 research/vcp-2026-12/README.md '3-2' 에 재기 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle

import numpy as np
import pandas as pd

from screener import config as C, data
from screener.costfix import COST
from screener.exits import Prep
from screener.going import _run

from .account_lab import clean
from .index_ma50_lab import passed
from .vcp_find import find_user

PERIODS = (("옛날", "2015-12-01", "2022-10-31"), ("최근", "2022-11-01", "2026-10-31"))
N_MIN, P_UP, GAP = 100, .60, .10
WIDTH, REST, CHASE = .10, 2, .05     # 파는 선 폭 · 고점 뒤 쉰 거래일 · 쫓아 사기(참고)


def touch(o: np.ndarray, h: np.ndarray, lo: np.ndarray, i: int, w: float, up: float | None = None) -> np.ndarray:
    """i 다음 날 시가에 사서 ±w (up 을 주면 +up 과 −w) 중 먼저 닿은 쪽. 1 위 · 0 아래(같은 날 둘 다 포함) · nan 아직 둘 다 아님/못 삼. 날짜 제한 없음."""
    e = o[i + 1]
    res = np.full(o.shape[1], np.nan)
    left, a, step = np.flatnonzero(~np.isnan(e)), i + 1, 40
    while len(left) and a < len(o):
        U, D = h[a:a + step][:, left] >= e[left] * (1 + (up or w)), lo[a:a + step][:, left] <= e[left] * (1 - w)
        big = step + 1
        u, d = np.where(U.any(0), U.argmax(0), big), np.where(D.any(0), D.argmax(0), big)
        hit = (u < big) | (d < big)
        res[left[hit]] = (u < d)[hit]
        left, a, step = left[~hit], a + step, step * 2
    return res


def ride(P: Prep, i: int, stop: float) -> tuple[float, int, bool]:
    """(세금 뺀 수익 %, 판 위치, 아직 들고 있음). 파는 선은 사이트의 추세 기준 저점, 종가가 깨면 다음 날 시가."""
    e, (_, end) = P.o[i + 1], _run(P, i, stop)
    live = end is None or end + 1 >= len(P.c)
    k = len(P.c) - 1 if live else end + 1
    return ((P.c[k] if live else P.o[k]) / e - 1) * 100 - COST, k, live


def stairs(P: Prep, i: int) -> tuple[float, int, bool, int]:
    """사용자 파는 법. (세금 뺀 수익 %, 판 위치, 아직 들고 있음, 선을 올린 횟수).
    처음 선 = 산 시가 −10% (장중), 쉬었다가 고점을 종가로 넘을 때마다 선 = 넘은 고점 −10% (종가 이탈 → 다음 날 시가)."""
    e, n, ups = P.o[i + 1], len(P.c), 0
    line, peak, pk = e * (1 - WIDTH), P.h[i + 1], i + 1
    got = lambda x: (x / e - 1) * 100 - COST  # noqa: E731
    for q in range(i + 1, n):
        if not ups and P.l[q] <= line:
            return got(min(P.o[q], line)), q, False, ups
        if ups and P.c[q] < line:
            return (got(P.o[q + 1]), q + 1, False, ups) if q + 1 < n else (got(P.c[q]), q, True, ups)
        if q - pk > REST and P.c[q] > peak and peak * (1 - WIDTH) > line:
            line, ups = peak * (1 - WIDTH), ups + 1
        if P.h[q] >= peak:
            peak, pk = P.h[q], q
    return got(P.c[-1]), n - 1, True, ups


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="old")
    ap.add_argument("--recent", default="site")
    ap.add_argument("--bars", default="bars11/bars11y.pkl.gz")
    a = ap.parse_args()
    raw = pickle.load(gzip.open(a.bars, "rb"))
    u = data.universe()
    mk = dict(zip(u["code"], u["market"]))
    codes = [k for k in raw if k in mk]
    col = {k: j for j, k in enumerate(codes)}
    ks = data.ohlcv("KOSPI", 3000)[["open", "close"]].astype(float)
    days = ks.index
    f = {x: pd.DataFrame({k: raw[k][x].astype(float) for k in codes}).reindex(days) for x in ("open", "high", "low", "close", "volume")}
    O, H, L = (f[x].where(f[x] > 0).to_numpy() for x in ("open", "high", "low"))
    floor = pd.Series({k: C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ for k in codes})
    liq = ((f["close"] * f["volume"]).rolling(20, min_periods=20).mean().ge(floor, axis=1) & (f["close"].notna().cumsum() >= C.MIN_CANDLES) & f["close"].notna()).to_numpy()
    rows = []
    for k in codes:
        for x in find_user(raw[k], float(floor[k])):
            rows.append({"g": "정석", "code": k, "date": x["date"], "stop": x["stop"], "ratio": np.nan, "seat": x["seat"], "n_cs": len(x["cs"]), "up200": x["above200"], "pivot": x["pivot"]})
    for src, last in ((a.src, "2022-10-31"), (a.recent, "2026-10-31")):
        for r in passed(src, last).itertuples():
            rows.append({"g": "지금 방식", "code": r.code, "date": r.date, "stop": np.nan, "ratio": float(r.stop) / float(r.entry), "seat": 0, "n_cs": 0, "up200": True, "pivot": np.nan})
            rows.append(rows[-1] | {"g": "지금 방식+새 파는 법"})
    preps, out, drop = {}, [], {}
    for r in rows:
        i = days.get_indexer([pd.Timestamp(r["date"])])[0]
        if r["code"] not in col or i < 0 or i + 1 >= len(days) or not PERIODS[0][1] <= r["date"] <= PERIODS[1][2]:
            continue
        j = col[r["code"]]
        if r["code"] not in preps:
            preps[r["code"]] = Prep(clean(raw[r["code"]]))
        P, e = preps[r["code"]], O[i + 1, j]
        q = P.idx.get_indexer([days[i]])[0]
        new = r["g"] != "지금 방식"
        stop = e * (1 - WIDTH) if new else r["ratio"] * e
        if np.isnan(e) or not stop < e or q < 0 or q + 1 >= len(P.c) or P.idx[q + 1] != days[i + 1]:
            drop[r["g"]] = drop.get(r["g"], 0) + 1
            continue
        w = WIDTH if new else 1 - stop / e
        t = touch(O, H, L, i, w)
        b = t[liq[i]]
        b = b[~np.isnan(b)]
        ret, k, live, ups = stairs(P, q) if new else (*ride(P, q, stop), 0)
        kd = P.idx[k]
        at_line = new and not live and not ups                                # 장중 손절은 그날 종가의 코스피와 비교
        kx = ks["close"].asof(kd) if live or at_line else ks["open"].asof(kd)
        out.append(r | {"w": w, "up": t[j], "all": b.mean() if len(b) else np.nan, "ret": ret, "live": live, "hold": k - q, "kospi": (kx / ks["open"].iloc[i + 1] - 1) * 100,
                        "buy": str(days[i + 1].date()), "sell": str(kd.date()), "e": e, "x": e * (1 + (ret + COST) / 100), "stop": stop, "ups": ups, "chase": e / r["pivot"] - 1})
    d = pd.DataFrame(out)
    print("INFO|뺀 것 (다음 날 못 샀거나 이미 파는 선 아래)", json.dumps(drop, ensure_ascii=False), "마지막 날", days[-1].date())

    def line(tag: str, x: pd.DataFrame) -> dict:
        z = x[x["up"].notna()]
        if len(x) < 5:
            return {}
        ex = (x["ret"] - x["kospi"]).groupby(x["date"].str[:7]).agg(["sum", "count"]).to_numpy()
        g = np.random.default_rng(7).integers(0, len(ex), (5000, len(ex)))
        bs = ex[g, 0].sum(1) / ex[g, 1].sum(1)
        r = {"n": len(x), "안닿음": int(x["up"].isna().sum()), "오를확률": round(z["up"].mean() * 100, 1), "같은날모두": round(z["all"].mean() * 100, 1), "폭": round(x["w"].median() * 100, 1),
             "평균수익": round(x["ret"].mean(), 2), "코스피": round(x["kospi"].mean(), 2), "차이95%": np.percentile(bs, [2.5, 97.5]).round(2).tolist(), "가운데": round(x["ret"].median(), 2),
             "이익비율": round((x["ret"] > 0).mean() * 100, 1), "이익평균": round(x.loc[x["ret"] > 0, "ret"].mean(), 1), "손실평균": round(x.loc[x["ret"] <= 0, "ret"].mean(), 1),
             "보유일": int(x["hold"].median()), "+50%넘음": round((x["ret"] > 50).mean() * 100, 1), "상위1%뺀평균": round(x["ret"].sort_values().iloc[:-max(1, len(x) // 100)].mean(), 2), "들고있음": int(x["live"].sum())}
        print(f"RES|{tag} " + json.dumps(r, ensure_ascii=False))
        return r
    ok = {k: [] for k in "1234"}
    for tag, lo_, hi_ in PERIODS:
        y = d[(d["date"] >= lo_) & (d["date"] <= hi_)]
        v, now = y[y["g"] == "정석"], y[y["g"] == "지금 방식"]
        A, B = line(f"{tag} 정석", v), line(f"{tag} 지금 방식", now)
        line(f"{tag} 참고 지금 방식+새 파는 법", y[y["g"] == "지금 방식+새 파는 법"])
        for n, m in (("첫 자리", v["seat"] == 1), ("다음 자리", v["seat"] > 1), ("수축 1번", v["n_cs"] == 1), ("수축 2번 이상", v["n_cs"] > 1), ("200일선 위", v["up200"]), ("200일선 아래", ~v["up200"].astype(bool)),
                     ("돌파선 5% 안에서 삼", v["chase"] <= CHASE), ("5% 넘게 쫓아 삼", v["chase"] > CHASE),
                     ("선 0번 올림", v["ups"] == 0), ("선 1번", v["ups"] == 1), ("선 2번 이상", v["ups"] > 1)):
            line(f"{tag} 참고 {n}", v[m])
        for yr, z in v.groupby(v["date"].str[:4]):
            line(f"{tag} 해 {yr}", z)
        ok["1"].append(A["n"] >= N_MIN)
        ok["2"].append(A["오를확률"] >= P_UP * 100)
        ok["3"].append(A["오를확률"] - A["같은날모두"] >= GAP * 100 and A["오를확률"] > B["오를확률"])
        ok["4"].append(A["평균수익"] > A["코스피"])
        for r in v.sample(5, random_state=3).itertuples():
            print(f"CHECK|{tag} {r.code} 신호 {r.date} 산날 {r.buy} {r.e:.0f} 파는선 {r.stop:.0f} 올림 {r.ups} 먼저 {r.up} 판날 {r.sell} {r.x:.0f} 수익 {r.ret:.2f} 들고있음 {r.live} 코스피 {r.kospi:.2f}")
    print("JUDGE|" + json.dumps({k: "".join("O" if x else "X" for x in v) for k, v in ok.items()} | {"통과": all(map(all, ok.values()))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
