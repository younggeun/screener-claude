"""넓은 후보 목록 (연구용, 게시 없음): 거래량이 붙으며 한번 크게 올랐고, 아직 버티고 있는 종목. 테마·업종 판단은 사용자가 한다.  python -m tools.cand_wide"""
from __future__ import annotations

import gzip
import json
import pickle

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as sw

from screener import config as C, data, groups

from .calm_lab import PERIODS
from .cand_list import BIG, FWD, episodes
from .flow_find import BACK, RUN_DAYS, RUN_UP, RUN_VOL, SW, shelf, swings

LOOK, FAR, NEAR, NEWS = 60, .15, .05, 5       # 고점 찾는 창 · 고점 아래 허용 거리 · 뚫기 직전 · 이 안에 고점이면 '달리는 중'


def flags(h: np.ndarray, lo: np.ndarray, c: np.ndarray, v: np.ndarray) -> pd.DataFrame:
    """날마다: on(목록에 오름), p(최근 60일 고점 위치), 저점. 그날까지의 값만 씀."""
    n = len(c)
    r = pd.DataFrame({"on": False, "p": -1, "a": -1, "from": np.nan}, index=range(n))
    if n < 260:
        return r
    i = np.arange(LOOK + RUN_DAYS + 50, n)
    p = i - LOOK + 1 + sw(h, LOOK)[i - LOOK + 1].argmax(1)
    w = sw(lo, RUN_DAYS)
    a = p - RUN_DAYS + w[p - RUN_DAYS].argmin(1)
    cs = np.r_[0, np.cumsum(v)]
    run_v, old_v = (cs[p + 1] - cs[a]) / (p + 1 - a), (cs[a] - cs[a - 50]) / 50
    cw = sw(c, LOOK)[i - LOOK + 1]
    low = np.where(np.arange(LOOK) >= (p - (i - LOOK + 1))[:, None], cw, np.inf).min(1)            # 고점 뒤 가장 낮은 종가
    m50 = pd.Series(c).rolling(50).mean().to_numpy()
    ok = (h[p] / lo[a] - 1 >= RUN_UP) & (run_v >= RUN_VOL * old_v) & (h[p] - low <= BACK * (h[p] - lo[a])) & (c[i] >= h[p] * (1 - FAR)) & (c[i] > m50[i])
    r.loc[i, "on"], r.loc[i, "p"], r.loc[i, "a"] = ok, p, a
    return r


def support(h: np.ndarray, lo: np.ndarray, c: np.ndarray, v: np.ndarray, m50: float, p: int, a: int) -> tuple[float, str]:
    """지금 값 바로 아래의 이전 고점·매물대. 고점 뒤 종가로 깨지지 않은 것만, 없으면 50일선."""
    n = len(c)
    x = [(float(h[k]), "이전 고점") for k in swings(h) if n - 250 <= k <= p - 10 and k + SW < n and lo[a] * 1.03 <= h[k] <= h[p] * .97]
    z = shelf((h + lo + c)[n - 250:p] / 3, v[n - 250:p], lo[a] * 1.03, h[p] * .97)
    x += [(z, "매물대")] if z else []
    x = [q for q in x if q[0] <= c[-1] and c[p:].min() >= q[0] * .98]
    return max(x) if x else (float(m50), "50일선")


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    u = data.universe()
    mk, nm = dict(zip(u["code"], u["market"])), dict(zip(u["code"], u["name"]))
    codes = [k for k in raw if k in mk]
    last = max(raw[k].index[-1] for k in codes[:200])
    gm = groups.fetch_map()
    now, ep, S = [], [], []
    for k in codes:
        d = raw[k]
        d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)]
        if len(d) < 260:
            continue
        h, lo, c, v = (d[z].to_numpy(float) for z in ("high", "low", "close", "volume"))
        dt, n = d.index.strftime("%Y-%m-%d").to_numpy(), len(c)
        val, liq = pd.Series(c * v).rolling(20).mean().to_numpy(), float(C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ)
        r = flags(h, lo, c, v)
        on = r["on"].to_numpy(bool) & (val >= liq)
        up = np.full(n, np.nan)
        up[:n - FWD] = sw(h, FWD)[1:].max(1) / c[:n - FWD] - 1
        inp = (dt >= PERIODS[0][1]) & ~np.isnan(up) & (np.arange(n) >= 250) & (val >= liq)
        new = on & ~pd.Series(on).shift(1, fill_value=False).rolling(20, min_periods=1).max().astype(bool).to_numpy()
        S.append(pd.DataFrame({"date": dt[inp], "on": on[inp], "new": new[inp], "big": up[inp] >= BIG}))
        for s, e in episodes(inp & (np.nan_to_num(up) >= BIG)):
            q = slice(s, e + 1)
            ep.append({"date": dt[s], "hit": bool((on[q] & (up[q] >= BIG)).any())})
        if d.index[-1] == last and on[-1]:
            m50 = pd.Series(c).rolling(50).mean().to_numpy()
            p, a = int(r["p"].iloc[-1]), int(r["a"].iloc[-1])
            sup, why = support(h, lo, c, v, m50[-1], p, a)
            pp = h[-LOOK - 1:-1].max()                                                              # 어제까지의 고점
            st = "오늘 돌파" if c[-1] > pp else "뚫었다 밀림" if h[-1] > pp else "뚫기 직전" if c[-1] >= pp * (1 - NEAR) else "지지 중"
            now.append({"code": k, "name": nm[k], "st": st, "top": pp, "sup": sup, "why": why, "close": c[-1], "chg": round((c[-1] / c[-2] - 1) * 100, 1), "value": round(val[-1] / 1e8), "run": round((h[p] / lo[a] - 1) * 100), "rest": n - 1 - p,
                        "volx": round(v[-1] / v[-51:-1].mean(), 1), "group": gm["groups"].get(gm["stocks"].get(k, ""), ""), "bars": d[["open", "high", "low", "close"]].iloc[-90:].astype(float).to_numpy().tolist()})
    A, E = pd.concat(S), pd.DataFrame(ep)
    for t, a, b in PERIODS:
        z, y = A[(A["date"] >= a) & (A["date"] <= b)], E[(E["date"] >= a) & (E["date"] <= b)]
        g = z.groupby("date")["on"].sum()
        print(f"COUNT|{t} " + json.dumps({"크게 간 상승": len(y), "가기 전에 목록에 있던 비율%": round(y["hit"].mean() * 100, 1), "하루 목록 수": [round(float(g.mean()), 1), int(g.quantile(.1)), int(g.quantile(.9))], "전체 중 목록 비율%": round(z["on"].mean() * 100, 1),
                                          "목록 종목이 60일 안 +50%": round(z.loc[z["on"], "big"].mean() * 100, 1), "새로 오른 것": [int(z["new"].sum()), round(z.loc[z["new"], "big"].mean() * 100, 1)], "아무 종목": round(z["big"].mean() * 100, 1)}, ensure_ascii=False))
    print("INFO|날짜", last.date(), "종목", len(now), pd.Series([x["st"] for x in now]).value_counts().to_dict())
    for x in now:
        print("NOW|" + json.dumps(x, ensure_ascii=False))


if __name__ == "__main__":
    main()
