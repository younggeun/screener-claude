"""후보 목록 초안 (연구용, 게시 없음): 흐름을 탄 뒤 지지(A) · 뚫기 직전(B) 을 업종별로. 크게 간 종목을 가기 전에 올렸는지도 센다.  python -m tools.cand_list"""
from __future__ import annotations

import gzip
import json
import pickle

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as sw

from screener import config as C, data, groups

from .calm_lab import PERIODS
from .flow_find import find
from .flow_lab import entry
from .index_ma50_lab import passed

SHOW, BIG, FWD, JOIN = .05, .50, 60, 20       # 뚫을 자리까지 거리 · 크게 감 · 앞으로 볼 날 · 이만큼 안 떨어졌으면 같은 상승


def listed(x: dict, o: np.ndarray, h: np.ndarray, c: np.ndarray, m50: np.ndarray) -> tuple[np.ndarray, int | None]:
    """목록에 올라 있는 날들 (그림이 나온 날 ~ 뚫거나 깨기 전날, 자리까지 5% 안), 뚫은 날."""
    a, _ = entry(o, h, c, m50, x)
    line = np.full(len(c), x["sup"] * .98) if x["kind"] == "A" else m50
    bad = np.flatnonzero(c[x["i"] + 1:] < line[x["i"] + 1:])
    end = min(a if a is not None else len(c), x["i"] + 1 + int(bad[0]) if len(bad) else len(c))
    d = np.arange(x["i"], end)
    return d[c[d] >= x["top"] * (1 - SHOW)], a


def episodes(m: np.ndarray) -> list[tuple[int, int]]:
    """참인 날들을 20일 안에서 이어 붙인 구간."""
    k = np.flatnonzero(m)
    if not len(k):
        return []
    cut = np.flatnonzero(np.diff(k) > JOIN)
    return list(zip(k[np.r_[0, cut + 1]].tolist(), k[np.r_[cut, len(k) - 1]].tolist()))


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    u = data.universe()
    mk, nm = dict(zip(u["code"], u["market"])), dict(zip(u["code"], u["name"]))
    codes = [k for k in raw if k in mk]
    last = max(raw[k].index[-1] for k in codes[:200])
    print("INFO|일봉 마지막 날", last.date(), "그날까지 있는 종목", sum(raw[k].index[-1] == last for k in codes), "/", len(codes))
    gm = groups.fetch_map()
    pk: dict[str, set] = {}
    for r in pd.concat([passed("old", "2022-10-31"), passed("site", "2026-12-31")]).itertuples():
        pk.setdefault(r.code, set()).add(r.date)
    now, days, ep, base, ret20, liq_now = [], {"A": [], "B": []}, [], [], {}, set()
    firsts: dict[str, list] = {"A": [], "B": [], "지금 방식 돌파": []}
    for k in codes:
        d = raw[k]
        d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)]
        if len(d) < 260:
            continue
        o, h, c, v = (d[z].to_numpy(float) for z in ("open", "high", "close", "volume"))
        dt, floor = d.index.strftime("%Y-%m-%d").to_numpy(), float(C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ)
        val = pd.Series(c * v).rolling(20).mean().to_numpy()
        m50 = pd.Series(c).rolling(50).mean().to_numpy()
        if val[-1] >= floor:
            liq_now.add(k)
            ret20[k] = (c[-1] / c[-21] - 1) * 100
        full = np.zeros(len(c), bool)
        full[:len(c) - FWD] = True
        up = np.zeros(len(c))
        up[:len(c) - FWD] = sw(h, FWD)[1:].max(1) / c[:len(c) - FWD] - 1
        inp = (dt >= PERIODS[0][1]) & full & (np.arange(len(c)) >= 250) & (val >= floor)
        on = {"A": np.zeros(len(c), bool), "B": np.zeros(len(c), bool), "지금 방식 돌파": np.isin(dt, list(pk.get(k, ())))}
        for x in find(raw[k], floor):
            t, a = listed(x, o, h, c, m50)
            on[x["kind"]][t] = True
            firsts[x["kind"]].append((dt[x["i"]], up[x["i"]], inp[x["i"]]))
            n = len(c) - 1
            if dt[-1] == str(last.date()) and val[-1] >= floor and (n in t or a == n):
                now.append({"code": k, "name": nm[k], "kind": x["kind"], "date": x["date"], "top": x["top"], "sup": x.get("sup"), "why": x.get("why"), "close": c[-1], "broke": a == n, "chg": round((c[-1] / c[-2] - 1) * 100, 1),
                            "value": round(val[-1] / 1e8), "run": round((x["top"] / d["low"].to_numpy(float)[x["a"]] - 1) * 100) if "a" in x else None, "tops": len(x.get("tops", [])), "off": {q: x.get(q) - (n - 129) if x.get(q) is not None else None for q in ("p", "q", "sup_i")},
                            "topx": [q - (n - 129) for q in x.get("tops", [])], "bars": d[["open", "high", "low", "close"]].iloc[-130:].astype(float).to_numpy().tolist(), "vol": (v[-130:] / v[-50:].mean()).round(2).tolist(), "m50": m50[-130:].round(1).tolist()})
        firsts["지금 방식 돌파"] += [(dt[i], up[i], inp[i]) for i in np.flatnonzero(on["지금 방식 돌파"])]
        for g in "AB":
            days[g] += dt[on[g] & (dt >= PERIODS[0][1])].tolist()
        base += list(zip(dt[inp], up[inp] >= BIG))
        for s, e in episodes(inp & (up >= BIG)):
            q = slice(s, e + 1)
            ep.append({"date": dt[s], "code": k, **{g: bool((on[g][q] & (up[q] >= BIG)).any()) for g in on}})
    E, bs = pd.DataFrame(ep), pd.DataFrame(base, columns=["date", "big"])
    E["A+B"] = E["A"] | E["B"]
    E["셋 다"] = E["A+B"] | E["지금 방식 돌파"]
    for p, a, b in PERIODS:
        z, y = E[(E["date"] >= a) & (E["date"] <= b)], bs[(bs["date"] >= a) & (bs["date"] <= b)]
        nd = y["date"].nunique()
        r = {"크게 간 상승": len(z), "잡은 비율%": {g: round(z[g].mean() * 100, 1) for g in ("A", "B", "A+B", "지금 방식 돌파", "셋 다")}, "아무 날 아무 종목이 60일 안 +50%": round(y["big"].mean() * 100, 1)}
        r["올라온 뒤 +50% 간 비율%"] = {g: (len(w := [q[1] >= BIG for q in f if q[2] and a <= q[0] <= b]), round(float(np.mean(w)) * 100, 1)) for g, f in firsts.items()}
        r["하루 목록 수"] = {g: round(sum(a <= t <= b for t in days[g]) / nd, 1) for g in "AB"}
        r["새로 오르는 수/일"] = {g: round(sum(a <= q[0] <= b for q in f) / nd, 2) for g, f in firsts.items()}
        print(f"COUNT|{p} " + json.dumps(r, ensure_ascii=False))
    of = {k: gm["groups"][n] for k, n in gm["stocks"].items()}
    s = pd.Series(ret20).groupby(lambda k: of.get(k, "기타")).agg(["mean", "count"])
    s = s[s["count"] >= 5].sort_values("mean", ascending=False).reset_index(names="g")
    rank = {r.g: (i + 1, round(r.mean, 1)) for i, r in enumerate(s.itertuples())}
    print("INFO|업종 수", len(rank), "20일 상위", list(rank.items())[:8])
    for x in now:
        g = of.get(x["code"], "기타")
        print("NOW|" + json.dumps(x | {"group": g, "rank": rank.get(g), "groups": len(rank)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
