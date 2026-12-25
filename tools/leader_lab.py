"""차트에 보이는 주도주 + 돌파의 오를 확률 (연구용).  python -m tools.leader_lab --src old --recent site --bars bars11/bars11y.pkl.gz

정의·통과 기준은 research/leader-chart-2026-12/README.md 에 재기 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle

import numpy as np
import pandas as pd

from screener import config as C, data

from . import bo_stats as S
from .account_lab import MDD_MAX, account, build, perf
from .index_ma50_lab import LAST, passed

DOWN_N, TOP, RS_NEW, YEAR, VOL_N, VOL_X, FWD, STEP = 60, .20, 10, 252, 50, 1.2, 20, .10
N_MIN, P_UP, GAP = 100, .60, .10


def outcome(o: np.ndarray, h: np.ndarray, lo: np.ndarray, fwd: int = FWD, step: float = STEP) -> np.ndarray:
    """신호일마다 다음 날 시가에 사서: 1 올랐음 · 0 내렸음(같은 날 둘 다 포함) · .5 둘 다 안 닿음 · nan 못 잼. 줄=날, 칸=종목."""
    n = len(o)
    res = np.full(o.shape, np.nan)
    for i in range(n - fwd):
        e = o[i + 1]
        H, L = h[i + 1:i + 1 + fwd] >= e * (1 + step), lo[i + 1:i + 1 + fwd] <= e * (1 - step)
        big = fwd + 1
        u = np.where(H.any(0), H.argmax(0), big)
        d = np.where(L.any(0), L.argmax(0), big)
        res[i] = np.where(np.isnan(e), np.nan, np.where((u == big) & (d == big), .5, (u < d).astype(float)))
    return res


def signs(c: pd.DataFrame, v: pd.DataFrame, ix: pd.DataFrame, liq: pd.DataFrame) -> dict[str, np.ndarray]:
    """ix: 종목마다 자기 시장 지수 종가 (c 와 같은 모양)."""
    r, ri = c.pct_change(fill_method=None), ix.pct_change(fill_method=None)
    held = (r - ri).where(ri < 0, 0.).where(r.notna()).rolling(DOWN_N, min_periods=DOWN_N).sum()
    rank = held.where(liq).rank(axis=1, pct=True)
    line = c / ix
    lead = line.rolling(RS_NEW, min_periods=1).max() >= line.rolling(YEAR, min_periods=YEAR).max()
    up = v.where(r > 0, 0.).rolling(VOL_N, min_periods=VOL_N).sum()
    dn = v.where(r < 0, 0.).rolling(VOL_N, min_periods=VOL_N).sum()
    return {"버팀": (rank > 1 - TOP).to_numpy(), "먼저 신고가": lead.to_numpy(), "거래량": (up >= dn * VOL_X).where(dn.notna(), False).to_numpy(bool)}


def rate(x: np.ndarray, base: np.ndarray) -> dict:
    return {"n": len(x), "up": round(float((x == 1).mean()), 4), "down": round(float((x == 0).mean()), 4), "none": round(float((x == .5).mean()), 4),
            "all": round(float(base.mean()), 4)} if len(x) else {"n": 0}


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
    idx = {m: data.ohlcv(m, 3000)[["open", "close"]].astype(float) for m in ("KOSPI", "KOSDAQ")}
    days = idx["KOSPI"].index
    col = {k: j for j, k in enumerate(codes)}
    f = {x: pd.DataFrame({k: raw[k][x].astype(float) for k in codes}).reindex(days) for x in ("open", "high", "low", "close", "volume")}
    c, op = f["close"], f["open"].where(f["open"] > 0)                             # 정지일은 시가 0 → 그날 못 삼
    hi, lo = f["high"].where(f["high"] > 0), f["low"].where(f["low"] > 0)
    floor = pd.Series({k: C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ for k in codes})
    liq = (c * f["volume"]).rolling(20, min_periods=20).mean().ge(floor, axis=1) & (c.notna().cumsum() >= C.MIN_CANDLES) & c.notna()
    ixp = pd.DataFrame({k: idx[mk[k]]["close"].reindex(days).ffill() for k in codes})
    sg = signs(c, f["volume"], ixp, liq)
    three = sg["버팀"] & sg["먼저 신고가"] & sg["거래량"] & liq.to_numpy()
    y = outcome(op.to_numpy(), hi.to_numpy(), lo.to_numpy())
    ok = liq.to_numpy() & ~np.isnan(y)
    base = np.array([(y[i, ok[i]] == 1).mean() if ok[i].any() else np.nan for i in range(len(days))])
    kc = idx["KOSPI"]["close"].to_numpy()
    crit = {k: [] for k in "1234"}
    for tag, src, last in (("옛날", a.src, LAST), ("최근", a.recent, "9999")):
        p = passed(src, last)
        p["size_"] = p["size"].fillna(1.)
        i = days.get_indexer(pd.to_datetime(p["date"]))
        j = np.array([col.get(k, -1) for k in p["code"]])
        good = (i >= 0) & (j >= 0)
        good[good] = ~np.isnan(y[i[good], j[good]])
        p, i, j = p[good].reset_index(drop=True), i[good], j[good]
        i0 = int(i.min())
        i1 = int(days.searchsorted(pd.Timestamp(LAST if tag == "옛날" else S.load_exits(src)["date"].max()), side="right") - 1)
        print(f"INFO|{tag} {days[i0].date()} ~ {days[i1].date()} 돌파 {len(p)} (못 잰 것 {int((~good).sum())}) 날마다 종목 수 {ok[i0:i1 + 1].sum(1).mean():.0f} 주도주 수 {three[i0:i1 + 1].sum(1).mean():.1f} 거래대금 기준 맞는 돌파 {liq.to_numpy()[i, j].mean():.3f}")
        Y, B = y[i, j], base[i]
        on = three[i, j]
        w = np.zeros_like(ok); w[i0:i1 + 1] = ok[i0:i1 + 1]
        g = {"모든 종목": w, "㉡ 주도주 전부": w & three} | {f"참고 {k} (전체)": w & v for k, v in sg.items()}
        R = {}
        for n, m in g.items():
            q = np.nonzero(m)
            R[n] = rate(y[q], base[q[0]])
        R |= {"㉠ 통과한 돌파": rate(Y, B), "㉢ 주도주+돌파": rate(Y[on], B[on]), "참고 돌파인데 주도주 아님": rate(Y[~on], B[~on])}
        s3 = {k: v[i, j] for k, v in sg.items()}
        R |= {f"참고 돌파+{k}": rate(Y[v], B[v]) for k, v in s3.items()}
        for n, r in R.items():
            print(f"RES|{tag} {n} " + json.dumps(r))
        yr = p["date"].str[:4].to_numpy()
        print(f"YEAR|{tag} ㉢ " + json.dumps({k: [int((on & (yr == k)).sum()), round(float((Y[on & (yr == k)] == 1).mean()), 2), round(float((Y[yr == k] == 1).mean()), 2),
                                              round(float(B[yr == k].mean()), 2)] for k in np.unique(yr) if (on & (yr == k)).any()}))
        T, X, A = R["㉢ 주도주+돌파"], account(build(p[on], {k: raw[k] for k in set(p["code"])}, days, "card"), i0, i1), R["㉠ 통과한 돌파"]
        m, k = perf(X["eq"], days[i0:i1 + 1]), perf(kc[i0:i1 + 1], days[i0:i1 + 1])
        print(f"ACC|{tag} ㉢ {json.dumps({a_: round(float(b), 4) for a_, b in m.items()})} 산 것 {X['took']} 투자 비율 {X['inv']:.2f} 코스피 {json.dumps({a_: round(float(b), 4) for a_, b in k.items()})}")
        crit["1"].append(T["n"] >= N_MIN)
        crit["2"].append(T.get("up", 0) >= P_UP)
        crit["3"].append(T["n"] > 0 and T["up"] - A["up"] >= GAP and T["up"] - T["all"] >= GAP)
        crit["4"].append(m["cagr"] > k["cagr"] and m["mdd"] >= MDD_MAX)
        for q in list(np.random.default_rng(5).permutation(np.flatnonzero(on)))[:4]:
            e = op.iat[i[q] + 1, j[q]]
            print(f"CHECK|{tag} {p['code'][q]} 신호 {p['date'][q]} 산날 {days[i[q] + 1].date()} {e:.0f} 결과 {Y[q]} 지수내린날 합 순위 상위 여부 {s3['버팀'][q]}")
    print("JUDGE|" + json.dumps({k: "".join("O" if x else "X" for x in v) for k, v in crit.items()} | {"통과": all(map(all, crit.values()))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
