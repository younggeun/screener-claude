"""시험 36: 크게 무너졌던 종목이 거래가 터지며 살아나 버티다 다시 갈 때, 언제가 나은가. 기준은 research/rebirth-2027-01 (재기 전에 고정).

python -m tools.rebirth_lab 자료폴더 count          수익 없이 건수와 예로 든 종목만
python -m tools.rebirth_lab 자료폴더 old            옛날만 열어 24칸을 재고 하나를 고름
python -m tools.rebirth_lab 자료폴더 new 칸이름     고른 칸 하나를 최근에서 한 번
"""
from __future__ import annotations

import gzip
import pickle
import sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from screener import data, wide

from . import frozen
from .vcp_prob_lab import touch

YEAR, SKIP, DROP, FLOOR, WORSE = 250, 20, .50, 60, .15      # 1년 고점(최근 20일 뺌) · 반토막 · 최근 60일에 그 전 저점보다 15% 넘게 더 안 빠짐
JUMP, VOLX, AVG, DAY = .05, 2., 5e8, 50e8                   # 터진 날: +5%, 거래량 2배, 앞 20일 평균 거래대금 5억, 그날 50억
LIFE, HELD, REST = 60, 10, 5                                # 한 번 터진 것을 60일까지 봄 · 버팀 = 10일째 · 다시 감 = 5일 넘게 쉰 뒤
RISE, FALL = (.2, .4, .7, 1., 1.5), (.5, .6)               # 폭은 '이상' 이라 60% 칸은 50% 칸에 들어 있음
STAGE = ("터짐", "버팀", "다시 감")
CUT, START = "2022-11-01", "2016-01-01"
SEEN = {"053030": "바이넥스", "100790": "미래에셋벤처투자", "027360": "아주IB투자", "004020": "현대제철"}   # 계획을 짜는 데 쓴 종목: 채점에서 뺌
HOLD, COST, BIG, LIMIT = 60, .20, .20, 1.29


def fell(h, lo, i: int) -> tuple[float, float] | None:
    """i 날까지 본 (1년 고점, 그 뒤 저점)."""
    s = i - YEAR + 1
    if s < 0:
        return None
    p = s + int(h[s:i + 1 - SKIP].argmax())
    return float(h[p]), float(lo[p:i + 1].min())


def events(h, lo, c, v, on) -> list[tuple[int, str, float, float, float]]:
    """(신호 날, 단계, 빠졌던 폭, 저점에서 오른 폭). 그날까지의 값만 쓴다. on: 흐름 규칙에 맞은 날."""
    n, out, tv = len(c), [], c * v
    av, at = (pd.Series(x).rolling(20).mean().shift(1).to_numpy() for x in (v, tv))
    burst = np.r_[False, c[1:] >= c[:-1] * (1 + JUMP)] & (v >= VOLX * av) & (at >= AVG) & (tv >= DAY)
    t = None
    for i in range(YEAR + FLOOR, n):
        if t is not None and (c[i] < lo[t] or i - t > LIFE):
            t = None
        w = fell(h, lo, i)
        rec = lambda g: out.append((i, g, 1 - w[1] / w[0], c[i] / w[1] - 1, w[0]))  # noqa: E731, B023
        if t is None:
            if not burst[i] or 1 - w[1] / w[0] < DROP:
                continue
            old = lo[i - YEAR + 1:i - FLOOR + 1].min()
            if lo[i - FLOOR + 1:i + 1].min() < old * (1 - WORSE):
                continue
            t, top, at_, again, flow = i, c[i], i, False, False
            rec(STAGE[0])
        else:
            if i - t == HELD:
                rec(STAGE[1])
            if c[i] > top:
                if i - at_ >= REST and not again:
                    again = True
                    rec(STAGE[2])
                top, at_ = c[i], i
        if on[i] and not flow:
            flow = True
            rec("흐름")
    return out


def one(a) -> list[dict]:
    k, d = a
    d = d[(d["volume"] > 0) & (d["low"] > 0) & (d["high"] > 0)]
    if len(d) < YEAR + FLOOR + 5:
        return []
    h, lo, c, v = (d[x].to_numpy(float) for x in ("high", "low", "close", "volume"))
    on = wide.flags(h, lo, c, v)["on"].to_numpy()
    return [{"code": k, "date": d.index[i], "g": g, "fall": f, "rise": r, "peak": k0, "c": c[i]} for i, g, f, r, k0 in events(h, lo, c, v, on)]


CELLS = [(g, f, b) for g in STAGE for f in FALL for b in range(4)]
NAME = {x: f"{x[0]}/{x[1]:.0%}+/{RISE[x[2]]:.0%}~{RISE[x[2] + 1]:.0%}".replace("%", "") for x in CELLS}


def pick_cell(r: pd.DataFrame, x) -> pd.DataFrame:
    g, f, b = x
    return r[(r["g"] == g) & (r["fall"] >= f) & (r["rise"] >= RISE[b]) & (r["rise"] < RISE[b + 1])]


def collect(root: Path) -> tuple[dict, pd.DataFrame]:
    raw = pickle.load(gzip.open(root / "bars11y.pkl.gz", "rb"))
    with Pool() as p:
        r = pd.DataFrame([x for y in p.imap_unordered(one, raw.items(), chunksize=40) for x in y]).sort_values(["date", "code", "g"], ignore_index=True)
    r["p"] = np.where(r["date"] < CUT, "옛날", "최근")
    return raw, r[r["date"] >= START]


class Market:
    """날짜 × 종목 표와, 신호 날마다의 비교값."""

    def __init__(self, root: Path, raw: dict):
        frozen.install(root / "lab")
        u = data.universe()
        self.ix = {k: data.ohlcv(k, 4000)[["open", "close"]].astype(float) for k in ("KOSPI", "KOSDAQ")}
        self.days, self.codes = self.ix["KOSPI"].index, list(raw)
        mk = dict(zip(u["code"], u["market"]))
        self.mk = np.array([0 if mk.get(k) == "KOSPI" else 1 for k in self.codes])
        f = {x: pd.DataFrame({k: raw[k][x].astype(float) for k in self.codes}).reindex(self.days) for x in ("open", "high", "low", "close", "volume")}
        dead = ~((f["volume"] > 0) & (f["low"] > 0))
        self.o, self.h, self.lo = (f[x].mask(dead).to_numpy() for x in ("open", "high", "low"))
        c = f["close"].mask(dead)
        self.c = c.ffill().to_numpy()
        self.liq = ((c * f["volume"]).rolling(20, min_periods=15).mean() >= AVG).to_numpy()
        self.val = (c * f["volume"]).rolling(20, min_periods=15).mean().to_numpy()
        self.vol = c.ffill().pct_change(fill_method=None).rolling(60, min_periods=40).std().to_numpy()
        self.pos = {d: i for i, d in enumerate(self.days)}
        self.col = {k: j for j, k in enumerate(self.codes)}
        self.on = np.zeros(self.c.shape, bool)
        for k, d in raw.items():
            d = d[(d["volume"] > 0) & (d["low"] > 0) & (d["high"] > 0)]
            x = wide.flags(*(d[q].to_numpy(float) for q in ("high", "low", "close", "volume")))["on"].to_numpy()
            at = [self.pos[t] for t in d.index[x] if t in self.pos]
            self.on[at, self.col[k]] = True
        I = np.stack([self.ix[k].reindex(self.days).to_numpy() for k in ("KOSPI", "KOSDAQ")])
        self.io, self.ic = I[:, :, 0], I[:, :, 1]
        self.memo = {}

    def day(self, i: int) -> dict:
        """i 날 신호 → i+1 시가에 산 모든 종목의 결과."""
        if i not in self.memo:
            e = self.o[i + 1].copy()
            e[e >= self.c[i] * LIMIT] = np.nan
            up, up2 = touch(self.o, self.h, self.lo, i, .1), touch(self.o, self.h, self.lo, i, .1, .2)
            up[np.isnan(e)] = up2[np.isnan(e)] = np.nan
            ret = (self.c[i + HOLD] / e - 1) * 100 - COST
            idx = ((self.ic[:, i + HOLD] / self.io[:, i + 1] - 1) * 100)[self.mk]
            big = np.where(np.isnan(e), np.nan, self.c[i + 1:i + HOLD + 1].min(0) <= e * (1 - BIG))
            ok = self.liq[i] & ~np.isnan(ret)
            d = np.full(len(e), -1)
            v = ok & ~np.isnan(self.vol[i])
            d[v] = (pd.Series(self.vol[i][v]).rank(pct=True, method="first").to_numpy() * 9.9999).astype(int)
            like = np.array([big[d == k].mean() if (d == k).any() else np.nan for k in range(10)])
            fl = ok & self.on[i]
            self.memo[i] = {"up": up, "up2": up2, "ret": ret, "idx": idx, "big": big, "like": np.where(d >= 0, like[d], np.nan), "ok": np.flatnonzero(ok),
                            "all": np.nanmean(up[ok]), "all2": np.nanmean(up2[ok]), "flow": ret[fl].mean() if fl.any() else np.nan,
                            "top": np.nanmax(np.where(np.isnan(self.h[i + 1:i + HOLD + 1]), 0, self.h[i + 1:i + HOLD + 1]), 0)}
        return self.memo[i]


def score(M: Market, r: pd.DataFrame) -> pd.DataFrame:
    out = []
    last: dict[str, int] = {}
    for w in r.itertuples():
        i, j = M.pos.get(w.date), M.col[w.code]
        if i is None or i + HOLD >= len(M.days) or i - last.get(w.code, -999) < HOLD:
            continue
        d = M.day(i)
        if np.isnan(d["ret"][j]):
            continue
        last[w.code] = i
        out.append({"code": w.code, "date": w.date, "i": i, "up": d["up"][j], "all": d["all"], "up2": d["up2"][j], "all2": d["all2"], "ret": d["ret"][j], "idx": d["idx"][j], "big": d["big"][j], "like": d["like"][j],
                    "flow": d["flow"], "back": d["top"][j] >= w.peak, "val": M.val[i, j]})
    return pd.DataFrame(out)


def judge(x: pd.DataFrame, least: int) -> tuple[dict, list[bool]]:
    z, y = x[x["up"].notna()], x.sort_values("ret").iloc[:-5]
    ex = x["ret"] - x["idx"]
    yr = ex.groupby(x["date"].dt.year).mean()
    f, k = x[x["flow"].notna()], x[x["like"].notna()]
    q = {"건": len(x), "먼저": z["up"].mean() * 100, "모든": z["all"].mean() * 100, "차": (z["up"] - z["all"]).mean() * 100, "60일": x["ret"].mean(), "지수": x["idx"].mean(), "지수차": ex.mean(), "가운데": x["ret"].median(),
         "크게잃음": k["big"].mean() * 100, "비슷한종목": k["like"].mean() * 100, "위5빼고차": (y["ret"] - y["idx"]).mean(), "이긴해": f"{(yr > 0).sum()}/{len(yr)}", "흐름차": (f["ret"] - f["flow"]).mean(),
         "+20먼저": x["up2"].mean() * 100, "모든+20": x["all2"].mean() * 100, "전고점회복": x["back"].mean() * 100}
    ok = [q["차"] >= 5, q["지수차"] >= 2, q["크게잃음"] <= q["비슷한종목"], q["위5빼고차"] > 0, (yr > 0).mean() > .5, q["흐름차"] > 0, len(x) >= least]
    return {a: round(float(b), 1) if isinstance(b, float) else b for a, b in q.items()}, [bool(b) for b in ok]


def luck(M: Market, cells: dict[str, pd.DataFrame], n: int = 1000) -> np.ndarray:
    """신호마다 같은 날 아무 종목. 돌려주는 값: n × (먼저 차, 지수차) 의 24칸 가운데 최고."""
    g = np.random.default_rng(36)
    best = np.full((n, 2), -np.inf)
    for x in cells.values():
        a = np.zeros((n, 2))
        m = np.zeros(n)
        for i, k in x["i"].value_counts().items():
            d = M.day(i)
            j = d["ok"][g.integers(0, len(d["ok"]), (n, k))]
            u = d["up"][j] - d["all"]
            a[:, 0] += np.nansum(u, 1)
            m += (~np.isnan(u)).sum(1)
            a[:, 1] += (d["ret"][j] - d["idx"][j]).sum(1)
        best = np.maximum(best, np.c_[a[:, 0] / m * 100, a[:, 1] / len(x)])
    return best


def near(x) -> list:
    g, f, b = x
    return [(g, f, q) for q in (b - 1, b + 1) if 0 <= q < 4] + [(g, FALL[1 - FALL.index(f)], b)]


def main(root: Path, mode: str, *pick: str) -> None:
    raw, r = collect(root)
    if mode == "count":
        x = r[~r["code"].isin(SEEN)]
        for q in CELLS:
            print(f"{NAME[q]:22}", pick_cell(x, q).groupby("p").size().to_dict())
        print(x.groupby(["g", "p"]).size().unstack().to_string())
        for k, n in SEEN.items():
            print(n)
            for w in r[(r["code"] == k) & (r["date"] >= "2026-07-01")].itertuples():
                print("  ", w.date.date(), w.g, f"{w.c:.0f} 빠졌던 폭 -{w.fall:.0%} 저점에서 +{w.rise:.0%}")
        return
    M = Market(root, raw)
    p, least = ("옛날", 150) if mode == "old" else ("최근", 100)
    r = r[(r["p"] == p) & ~r["code"].isin(SEEN)]
    want = CELLS if mode == "old" else [k for k, v in NAME.items() if v == pick[0]]
    X = {q: score(M, pick_cell(r, q)) for q in want}
    R = {q: judge(x, least) for q, x in X.items()}
    for q, (v, ok) in R.items():
        print("RES|", p, NAME[q], v, "".join("OX"[not b] for b in ok))
    for g in (*STAGE, "흐름"):
        print("REF|", p, g, "전체", judge(score(M, r[(r["g"] == g) & (r["fall"] >= .5)]), least)[0])
    if mode == "old":
        b = luck(M, {NAME[q]: x for q, x in X.items()})
        t = np.percentile(b, 95, axis=0)
        print("LUCK| 우연 24칸 최고의 95% 자리: 먼저 차", round(t[0], 1), "지수차", round(t[1], 1))
        left = []
        for q, (v, ok) in R.items():
            m = [R[k][0] for k in near(q)]
            side = np.mean([a["차"] for a in m]) >= 2.5 and np.mean([a["지수차"] for a in m]) > 0
            if all(ok):
                print("CELL|", NAME[q], "옆 칸", bool(side), "우연", v["차"] > t[0] and v["지수차"] > t[1])
                if side and v["차"] > t[0] and v["지수차"] > t[1]:
                    left.append((v["지수차"], NAME[q]))
        print("PICK|", max(left)[1] if left else "없음 → 탈락 (최근은 열지 않음)")
    else:
        for q, (v, ok) in R.items():
            x = X[q]
            print("REF| 30억 이상만", judge(x[x["val"] >= 30e8], least)[0])
            print("JUDGE|", NAME[q], ok, "통과" if all(ok) else "탈락")
    pd.concat([x.assign(cell=NAME[q]) for q, x in X.items()]).to_csv(root / f"rebirth_{mode}.csv", index=False)


if __name__ == "__main__":
    main(Path(sys.argv[1]), *sys.argv[2:])
