"""시험 35: 새로 상장한 종목이 10% 넘게 빠졌다가 첫날 고가를 다시 넘으면 더 가나. 기준은 research/ipo-first-high-2027-01 (재기 전에 고정).

python -m tools.ipo_high_lab 자료폴더   (폴더: bars11y.pkl.gz, bars-alpha.pkl.gz, lab/, 있으면 ipo-price.json)
"""
from __future__ import annotations

import gzip
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from screener import config as C
from screener import data

from . import frozen
from .vcp_prob_lab import touch

DAYS, DIP, HOLD, COST, BIG, N_MIN, GAP = 60, .10, 60, .20, .20, 30, 5.0
PERIODS = (("옛날", "2016-01-01", "2023-06-25"), ("최근", "2023-06-26", "2099-01-01"))
MAIN = "첫날 고가"


def signal(o, h, c, val, line: float, floor: float, dip: bool) -> int | None:
    """선을 넘은 첫날의 위치 (상장 첫날 = 0). dip: 그 전에 10% 넘게 밑에서 마감한 적이 있어야 / 없어야. 거래가 모자란 날에 넘었으면 버린다."""
    was = False
    for t in range(1, min(DAYS, len(c))):
        was = was or c[t - 1] <= line * (1 - DIP)
        if c[t - 1] <= line < h[t]:
            if was != dip:
                if dip:
                    continue
                return None
            return t if val[max(0, t - 20):t].mean() >= floor else None
    return None


def first(o, h, lo, c, t: int, e: float, w: float = .1) -> float:
    """산 날 t, 산 값 e. 1 위 · 0 아래 · nan 아직."""
    gap = o[t] >= e                                      # 시가에 산 날은 하루의 저가가 모두 산 뒤
    if c[t] <= e * (1 - w) or (gap and lo[t] <= e * (1 - w)):
        return 0.
    if h[t] >= e * (1 + w):
        return 1.
    for q in range(t + 1, len(c)):
        if lo[q] <= e * (1 - w):
            return 0.
        if h[q] >= e * (1 + w):
            return 1.
    return np.nan


def boot(x: pd.Series, date: pd.Series) -> list[float]:
    m = x.groupby(date.str[:7]).agg(["sum", "count"]).to_numpy()
    q = np.random.default_rng(7).integers(0, len(m), (5000, len(m)))
    return np.percentile(m[q, 0].sum(1) / m[q, 1].sum(1), [2.5, 97.5]).round(1).tolist()


def main(root: Path) -> None:
    raw = {**pickle.load(gzip.open(root / "bars11y.pkl.gz", "rb"))}
    alpha = pickle.load(gzip.open(root / "bars-alpha.pkl.gz", "rb"))
    raw.update({k: v for k, v in alpha.items() if k not in raw})
    frozen.install(root / "lab")
    u = data.universe()
    mk = dict(zip(u["code"], u["market"]))
    no = [k for k in raw if k not in mk]                 # 영문 코드 종목은 시장이 목록에 없다 → 코스닥 기준 거래대금
    IX = {k: data.ohlcv(k, 4000)[["open", "close"]].astype(float) for k in ("KOSPI", "KOSDAQ")}
    days = IX["KOSPI"].index
    P = root / "ipo-price.json"
    price = json.loads(P.read_text()) if P.exists() else {}
    codes = list(raw)
    f = {x: pd.DataFrame({k: raw[k][x].astype(float) for k in codes}).reindex(days) for x in ("open", "high", "low", "close", "volume")}
    floor = pd.Series({k: C.LIQ_KOSPI if mk.get(k) == "KOSPI" else C.LIQ_KOSDAQ for k in codes})
    liq = ((f["close"] * f["volume"]).rolling(20, min_periods=20).mean().ge(floor, axis=1) & (f["close"].notna().cumsum() >= C.MIN_CANDLES)).shift(1, fill_value=False).to_numpy()
    O, H, L = (f[x].where(f[x] > 0).to_numpy() for x in ("open", "high", "low"))
    pos, memo, out, drop, n_new, offers = {d: i for i, d in enumerate(days)}, {}, [], {}, 0, 0
    for k in codes:
        d = raw[k]
        d = d[(d["volume"] > 0) & (d["high"] > 0)]
        if len(d) < 2 or d.index[0] < pd.Timestamp("2016-01-01"):
            continue
        n_new += 1
        o, h, lo, c = (d[x].to_numpy(float) for x in ("open", "high", "low", "close"))
        val, fl = c * d["volume"].to_numpy(float), floor[k]
        lines = [(MAIN, h[0], True), ("바로 넘음 (참고)", h[0], False), ("첫날 시초가", o[0], True)]
        v = price.get(k)
        if v and len(v) > 3 and v[3] == str(d.index[0].date()) and v[5] > 0 and float(v[1] or 0) > 0:      # 공모가를 수정주가로 맞춤
            offers += 1
            lines.append(("공모가", float(v[1]) * c[0] / v[5], True))
        for g, line, dip in lines:
            t = signal(o, h, c, val, line, fl, dip)
            if t is None:
                continue
            i = pos.get(d.index[t])
            if i is None or i + HOLD - 1 >= len(days):
                drop[g] = drop.get(g, 0) + 1
                continue
            e = max(line, o[t])
            if i not in memo:
                memo[i] = float(np.nanmean(touch(O, H, L, i - 1, .1)[liq[i]]))
            z = d.loc[days[i]:days[i + HOLD - 1]]
            cl, hi = z["close"].to_numpy(float), z["high"].to_numpy(float)
            top = np.nanmax(hi)
            out.append({"g": g, "code": k, "date": str(days[i].date()), "t": t + 1, "line": line, "e": e, "up": first(o, h, lo, c, t, e), "all": memo[i],
                        "ret": (cl[-1] / e - 1) * 100 - COST, "top": (top / e - 1) * 100, "big": bool(cl.min() <= e * (1 - BIG)),
                        **{m: (x["close"].iloc[i + HOLD - 1] / x["open"].iloc[i] - 1) * 100 for m, x in ((m, IX[m].reindex(days)) for m in IX)}})
    r = pd.DataFrame(out)
    print("INFO|새 상장", n_new, "· 시장 모름", len(no), "· 공모가 맞춘 종목", offers, "· 60일 안 지나 뺌", json.dumps(drop, ensure_ascii=False), "· 마지막 날", days[-1].date())
    ok = {}
    for g in r["g"].unique():
        for p, a, b in PERIODS:
            x = r[(r["g"] == g) & (r["date"] >= a) & (r["date"] <= b)]
            z = x[x["up"].notna()]
            if len(x) < 3:
                print("RES|", p, g, "건수", len(x))
                continue
            y = x.sort_values("ret").iloc[:-5]
            q = {"건": len(x), "먼저오름": z["up"].mean() * 100, "모든종목": z["all"].mean() * 100, "차이95%": boot((z["up"] - z["all"]) * 100, z["date"]), "60일뒤": x["ret"].mean(), "코스피": x["KOSPI"].mean(), "코스닥": x["KOSDAQ"].mean(),
                 "코스닥차95%": boot(x["ret"] - x["KOSDAQ"], x["date"]), "가운데": x["ret"].median(), "위5빼면": y["ret"].mean(), "그때코스피": y["KOSPI"].mean(), "그때코스닥": y["KOSDAQ"].mean(),
                 "+20": (x["top"] >= 20).mean() * 100, "+30": (x["top"] >= 30).mean() * 100, "크게잃음": x["big"].mean() * 100, "상장며칠째": x["t"].median()}
            q = {k: round(v, 1) if isinstance(v, float) else v for k, v in q.items()}
            print("RES|", p, g, json.dumps(q, ensure_ascii=False, default=float))
            if g == MAIN:
                ok[p] = [q["건"] >= N_MIN, z["up"].mean() * 100 - z["all"].mean() * 100 >= GAP, x["ret"].mean() > max(x["KOSPI"].mean(), x["KOSDAQ"].mean()), y["ret"].mean() > max(y["KOSPI"].mean(), y["KOSDAQ"].mean())]
    print("JUDGE| [30건, +5%p, 지수보다, 위 5건 빼도]", ok, "→", "판단 못 함" if not all(v[0] for v in ok.values()) else "통과" if all(map(all, ok.values())) else "탈락")
    for w in r[r["g"] == MAIN].sample(6, random_state=5).itertuples():
        print("EX|", w.code, w.date, f"{w.t}일째 선 {w.line:.0f} 산 값 {w.e:.0f} 위 {w.up} 60일 {w.ret:.1f} 최고 {w.top:.1f}")
    r.to_csv(root / "ipo_events.csv", index=False)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
