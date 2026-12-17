"""전략 개선 연구용 백테스트.  python -m screener.research --bars 1100 --out research.json

backtest.py와 같은 데이터·같은 신호(scan.analyse)를 쓰되,
- 신호마다 특징(기법·셋업·RS·주도주·EP 이후 여부·손절폭·거래량 배수·이평선 이격·국면 비중 …)을 남기고
- 같은 가격 경로에서 청산 규칙 여러 개를 동시에 채점한다 (진입은 모두 다음 날 시가).
결과는 기법·셋업·조건별 × 청산 규칙별 승률·기대값(R). 전략 1.3(scan.analyse)은 S6 규칙을 반영했으므로 S0 현재 ≈ S6 이어야 한다. 페이지에 올리지 않는다 (연구용, 로그·파일로만).

청산 규칙 (모두 손절가 이탈 시 손절, 비용 왕복 0.25%)
- r3   : 3R 목표 · 20일 (현재 백테스트 규칙)
- r2   : 2R 목표 · 20일
- r3_10: 3R 목표 · 10일
- be_r3: 1R 도달 후 손절을 본전으로 · 3R 목표 · 20일
- half : 2R에서 절반 익절, 나머지는 종가가 10일선 아래면 다음 날 시가 청산 · 최대 40일
- ma10 : 목표 없이 종가가 10일선 아래면 다음 날 시가 청산 · 최대 40일
"""
from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from . import backtest as B
from . import config as C
from . import data, scan
from .indicators import adr_pct, sma

COST = B.COST
EXITS = ("r3", "r2", "r3_10", "be_r3", "half", "ma10")
G = B.G


def exits(df: pd.DataFrame, ma10: pd.Series, i: int, stop0: float) -> dict | None:
    """i일 종가 신호 → i+1 시가 진입. 규칙별 R. 아직 안 끝난 규칙이 있으면 None."""
    n = len(df)
    if i + 1 >= n:
        return None
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    m10 = ma10.to_numpy(float)
    e = o[i + 1]
    if e <= stop0:
        return {"cancel": True}
    stop = max(stop0, e * (1 - C.MAX_STOP_PCT / 100))
    r = e - stop
    sp = r / e * 100

    def R(px):
        return ((px / e - 1) * 100 - COST) / sp

    def target(mult, hold, be=False):
        st, t = stop, e + mult * r
        for k in range(i + 1, min(i + 1 + hold, n)):
            if l[k] <= st:
                return R(min(st, o[k]) if k > i + 1 else st)
            if h[k] >= t:
                return R(max(t, o[k]) if k > i + 1 else t)
            if be and h[k] >= e + r:
                st = max(st, e)
        if i + hold >= n:
            return None
        return R(c[i + hold])

    def trail(half: bool, hold=40):
        got, rest, t2 = 0.0, 1.0, e + 2 * r
        for k in range(i + 1, min(i + 1 + hold, n)):
            if l[k] <= stop:
                return got + rest * R(min(stop, o[k]) if k > i + 1 else stop)
            if half and rest == 1.0 and h[k] >= t2:
                got, rest = 0.5 * R(max(t2, o[k]) if k > i + 1 else t2), 0.5
            if c[k] < m10[k] and k + 1 < n:
                return got + rest * R(o[k + 1])
            if c[k] < m10[k]:
                return None
        if i + hold >= n:
            return None
        return got + rest * R(c[i + hold])

    out = {"r3": target(3, 20), "r2": target(2, 20), "r3_10": target(3, 10), "be_r3": target(3, 20, True),
           "half": trail(True), "ma10": trail(False), "stop_pct": round(sp, 2)}
    if any(out[k] is None for k in EXITS):
        return None
    # 겹침 판단용: r3 규칙이 끝난 날 (backtest와 같은 기준)
    for k in range(i + 1, min(i + 21, n)):
        if l[k] <= stop or h[k] >= e + 3 * r:
            out["end"] = k
            break
    else:
        out["end"] = i + 20
    return out


# ---------------- 후보 규칙 묶음 (셋업 단위로 거른 뒤 손절폭이 가장 좁은 것) ----------------
PULL = ("10일선 눌림", "20일선 눌림")


def _base(x):
    return x["setup"].replace(" (EP 후)", "")


STRATS = {
    "S0 1.1 (거르기 없음)": dict(),
    "S1 손절≥3%·고점−15%": dict(min_stop=3, near_high=-15),
    "S2 S1+EP당일·20일선 제외": dict(min_stop=3, near_high=-15, drop=("EP 당일", "20일선 눌림")),
    "S3 S2+10일선은 템플릿7+": dict(min_stop=3, near_high=-15, drop=("EP 당일", "20일선 눌림"), pull_tt=7),
    "S4 S1+돌파만": dict(min_stop=3, near_high=-15, kinds=("돌파",), drop=("EP 당일",)),
    "S5 S4+거래량≤5배": dict(min_stop=3, near_high=-15, kinds=("돌파",), drop=("EP 당일",), max_vol=5),
    "S6 = 1.3 현재 (S3+거래량≤5배)": dict(min_stop=3, near_high=-15, drop=("EP 당일", "20일선 눌림"), pull_tt=7, max_vol=5),
}
# 시장 필터 (지수 기준, 신규 진입만 막음): 200일선 위 / 50일선 상승 / 국면 공격(100%)만
MKT = {"M1 지수>200일선": ("above200",), "M2 지수 50일선 상승": ("ma50_up",),
       "M3 국면 공격만": ("attack",), "M4 200일선 위+50일선 상승": ("above200", "ma50_up")}
for _b in ("S6 = 1.3 현재 (S3+거래량≤5배)", "S5 S4+거래량≤5배"):
    for _m, _need in MKT.items():
        STRATS[f"{_b[:2]}+{_m}"] = STRATS[_b] | {"mkt": _need}


def pick(setups: list[dict], feat: dict, close: float, rule: dict):
    if any(not feat.get(k) for k in rule.get("mkt", ())):
        return None
    if rule.get("near_high") is not None and (feat["from_high"] is None or feat["from_high"] < rule["near_high"]):
        return None
    if rule.get("max_vol") and feat["vol_x"] and feat["vol_x"] > rule["max_vol"]:
        return None
    ok = []
    for x in setups:
        if x["kind"] not in rule.get("kinds", ("돌파", "눌림")):
            continue
        if _base(x) in rule.get("drop", ()):
            continue
        if rule.get("pull_tt") and _base(x) in PULL and feat["tt"] < rule["pull_tt"]:
            continue
        rp = scan.risk_plan(x, close, 1.0, rule.get("min_stop", 0.0))
        if rp and rp["stop_pct"] >= rule.get("min_stop", 0):
            ok.append((rp, x))
    return min(ok, key=lambda p: p[0]["stop_pct"]) if ok else None


def _plan0(setups: list[dict], close: float):
    """1.1과 같은 계획: 진입 가능한 셋업 중 손절폭 가장 좁은 것 (손절 하한 없음, 상한 8%)."""
    plans = [(scan.risk_plan(x, close, 1.0, 0.0), x) for x in setups if x["kind"] in ("돌파", "눌림")]
    plans = [p for p in plans if p[0]]
    return min(plans, key=lambda p: p[0]["stop_pct"]) if plans else None


# 시장 구간 (KOSPI 기준 대략): 금리인상 하락장이 핵심
PERIODS = [("2021H2 고점·하락 시작", "2021-07-01", "2021-12-31"),
           ("2022 금리인상 하락장", "2022-01-01", "2022-10-31"),
           ("2022-11~2023 반등·박스", "2022-11-01", "2023-12-31"),
           ("2024", "2024-01-01", "2024-12-31"),
           ("2025", "2025-01-01", "2025-12-31"),
           ("2026", "2026-01-01", "2026-12-31")]


def walk(code: str) -> list[dict]:
    df = G["prices"][code]; meta = G["meta"][code]; P = G["panels"]
    c, v = df["close"], df["volume"]
    vol50 = v.rolling(50).mean().shift(1)
    vol20 = v.rolling(20).mean().shift(1)
    ma10, ma20, ma50 = sma(c, 10), sma(c, 20), sma(c, 50)
    clv = ((c - df["low"]) / (df["high"] - df["low"]).replace(0, np.nan)).fillna(0.5)
    ep = (c.pct_change() * 100 >= C.EP_GAIN) & (v >= vol50 * C.EP_VOL)
    ep40 = ep.rolling(C.EP_LOOKBACK, min_periods=1).max().astype(bool)
    hi55 = df["high"].shift(1).rolling(C.TURTLE_DAYS).max()
    hi252 = df["high"].rolling(252, min_periods=120).max()
    leader = P["leader"][code].reindex(df.index).fillna(False).astype(bool)
    liq = P["liq_ok"][code].reindex(df.index).fillna(False).astype(bool)
    rs = P["rs"][code].reindex(df.index)
    brk = ((v >= vol50 * C.BREAKOUT_VOL) | (v >= vol20 * C.WS_VOL)) & (clv >= C.BREAKOUT_CLV)
    pull = (ma10 > ma20) & (ma20 > ma20.shift(5)) & (leader | ep40) & (clv >= 0.5)
    gate = liq & (brk | (c > hi55) | pull | ep)
    out, open_until = [], {}
    for i in np.flatnonzero(gate.to_numpy() & (df.index >= G["test0"])):
        if i < B.WARMUP - 40:
            continue
        d = df.index[i]
        sub = df.iloc[max(0, i - B.WARMUP + 1):i + 1]
        r = rs.iloc[i]
        ctx = {"rs": {code: None if pd.isna(r) else int(r)}, "leaders": {code} if leader.iloc[i] else set(),
               "regimes": {meta["market"]: {"size": 1.0}}, "index": G["index"]}
        try:
            s = scan.analyse(code, meta, sub, ctx, strict=False)   # 1.1 신호 전부 → 전략별 거르기는 pick()에서
        except Exception:  # noqa: BLE001
            continue
        if not s:
            continue
        size = P["regime"][meta["market"]].get(d, 1.0)
        mk = G["mkt"][meta["market"]]
        feat = {"code": code, "market": meta["market"], "date": d.strftime("%Y-%m-%d"), "size": size,
                "rs": None if pd.isna(r) else int(r), "leader": bool(leader.iloc[i]), "ep40": bool(ep40.iloc[i]),
                "ep_today": bool(ep.iloc[i]), "vol_x": round(float(v.iloc[i] / vol50.iloc[i]), 2) if vol50.iloc[i] else None,
                "ma20_gap": round(float((c.iloc[i] / ma20.iloc[i] - 1) * 100), 2),
                "ma50_gap": round(float((c.iloc[i] / ma50.iloc[i] - 1) * 100), 2),
                "from_high": round(float((c.iloc[i] / hi252.iloc[i] - 1) * 100), 2) if not pd.isna(hi252.iloc[i]) else None,
                "adr20": round(adr_pct(sub, 20), 2), "tt": int(sum(s["tt"])), "n_methods": len(s["methods"]),
                "above200": bool(mk["above200"].get(d, False)), "ma50_up": bool(mk["ma50_up"].get(d, False)),
                "attack": size >= 1}
        for name, rule in STRATS.items():
            key = "S:" + name
            if open_until.get(key, -1) >= i:
                continue
            p = pick(s["setups"], feat, float(c.iloc[i]), rule)
            if not p:
                continue
            x = exits(df, ma10, i, p[0]["stop"])
            if not x or x.get("cancel"):
                continue
            open_until[key] = x.pop("end")
            out.append(feat | {"who": key, "setup": _base(p[1]), "after_ep": "(EP 후)" in p[1]["setup"],
                               "method": p[1]["method"], "kind": p[1]["kind"], **x})
        groups = {"전체": s["setups"]} | {m: [x for x in s["setups"] if x["method"] == m] for m in s["methods"]}
        for who, setups in groups.items():
            if open_until.get(who, -1) >= i:
                continue
            p = _plan0(setups, float(c.iloc[i]))
            if not p:
                continue
            x = exits(df, ma10, i, p[0]["stop"])
            if not x or x.get("cancel"):
                continue
            open_until[who] = x.pop("end")
            out.append(feat | {"who": who, "setup": p[1]["setup"].replace(" (EP 후)", ""), "after_ep": "(EP 후)" in p[1]["setup"],
                               "method": p[1]["method"], "kind": p[1]["kind"], **x})
    return out


def stats(t: pd.DataFrame) -> dict:
    out = {"n": int(len(t))}
    if t.empty:
        return out
    for k in EXITS:
        out[k] = round(float(t[k].mean()), 3)
    out["win_r3"] = round(float((t["r3"] > 0).mean() * 100), 1)
    out["win_half"] = round(float((t["half"] > 0).mean() * 100), 1)
    return out


def table(t: pd.DataFrame, by, min_n: int = 30) -> dict:
    g = t.groupby(by, observed=True)
    return {str(k): stats(x) for k, x in g if len(x) >= min_n}


def summarize(rows: list[dict]) -> dict:
    t = pd.DataFrame(rows)
    st = t[t["who"].str.startswith("S:") & (t["size"] > 0)].copy()
    st["who"] = st["who"].str[2:]
    t = t[~t["who"].str.startswith("S:")]
    on = t[t["size"] > 0]                       # 국면 반영 (방어 국면 신규 진입 없음)
    all_ = on[on["who"] == "전체"]
    km = on[on["who"] == "쿨라메기"]
    filt = {
        "기준(전체)": all_,
        "RS 90+": all_[all_["rs"] >= 90],
        "RS 80 미만": all_[all_["rs"] < 80],
        "주도주": all_[all_["leader"]],
        "주도주 아님": all_[~all_["leader"]],
        "EP 이후": all_[all_["after_ep"]],
        "추세 템플릿 7+": all_[all_["tt"] >= 7],
        "추세 템플릿 6 이하": all_[all_["tt"] <= 6],
        "손절폭 5% 미만": all_[all_["stop_pct"] < 5],
        "손절폭 5~8%": all_[all_["stop_pct"] >= 5],
        "거래량 2배+": all_[all_["vol_x"] >= 2],
        "20일선 이격 5% 이내": all_[all_["ma20_gap"].abs() <= 5],
        "52주 고점 −10% 이내": all_[all_["from_high"] >= -10],
        "52주 고점 −25% 아래": all_[all_["from_high"] < -25],
        "기법 2개+": all_[all_["n_methods"] >= 2],
        "국면 공격(100%)": all_[all_["size"] >= 1],
        "국면 주의(50%)": all_[(all_["size"] > 0) & (all_["size"] < 1)],
        "RS 90+ & 템플릿 7+": all_[(all_["rs"] >= 90) & (all_["tt"] >= 7)],
        "RS 90+ & 고점 −10%": all_[(all_["rs"] >= 90) & (all_["from_high"] >= -10)],
        "템플릿 7+ & 고점 −10%": all_[(all_["tt"] >= 7) & (all_["from_high"] >= -10)],
    }
    yrs = sorted(st["date"].str[:4].unique())
    strat = {k: stats(g) | {"per_year_n": {y: int((g["date"].str[:4] == y).sum()) for y in yrs},
                            "per_year_ma10": {y: round(float(g[g["date"].str[:4] == y]["ma10"].mean()), 3) for y in yrs
                                              if (g["date"].str[:4] == y).any()},
                            "per_year_r3": {y: round(float(g[g["date"].str[:4] == y]["r3"].mean()), 3) for y in yrs
                                            if (g["date"].str[:4] == y).any()},
                            "by_method": {m: stats(x) for m, x in g.groupby("method") if len(x) >= 20},
                            "by_period": {name: stats(g[(g["date"] >= a) & (g["date"] <= b)])
                                          for name, a, b in PERIODS if ((g["date"] >= a) & (g["date"] <= b)).any()}}
             for k, g in st.groupby("who")}
    return {
        "strategies": strat,
        "n_rows": int(len(t)), "period": [t["date"].min(), t["date"].max()],
        "exits": EXITS,
        "by_method": table(on, "who"),
        "by_setup": table(all_, "setup"),
        "kullamagi_setup": table(km, "setup"),
        "filters": {k: stats(v) for k, v in filt.items()},
        "by_year": table(all_, all_["date"].str[:4]),
        "by_year_rs90_tt7": table(all_[(all_["rs"] >= 90) & (all_["tt"] >= 7)],
                                  all_[(all_["rs"] >= 90) & (all_["tt"] >= 7)]["date"].str[:4], 10),
        "by_rs": table(all_, pd.cut(all_["rs"], [0, 70, 80, 90, 95, 100])),
        "by_tt": table(all_, "tt"),
        "by_from_high": table(all_, pd.cut(all_["from_high"], [-100, -40, -25, -15, -10, -5, 0.1])),
        "by_vol_x": table(all_, pd.cut(all_["vol_x"], [0, 1, 1.5, 2, 3, 5, 1000])),
        "by_stop": table(all_, pd.cut(all_["stop_pct"], [0, 3, 5, 6.5, 8.01])),
    }


def run(bars: int, procs: int) -> tuple[dict, list[dict]]:
    t0 = time.time()
    index = {m: data.ohlcv(m, bars) for m in ("KOSPI", "KOSDAQ")}
    uni = data.universe()
    meta = {r.code: {"name": r.name, "market": r.market} for r in uni.itertuples()}

    def job(code):
        try:
            return code, data.ohlcv(code, bars)
        except Exception:  # noqa: BLE001
            return code, None
    prices = {}
    with ThreadPoolExecutor(C.WORKERS) as ex:
        for code, df in ex.map(job, list(meta)):
            if df is not None and len(df) >= C.MIN_CANDLES + 60:
                prices[code] = df
    days = index["KOSPI"].index
    test0 = days[min(B.WARMUP, len(days) - 1)]
    mkt = {}
    for m, idx in index.items():
        ic = idx["close"]; m50 = sma(ic, 50); m200 = sma(ic, 200)
        mkt[m] = {"above200": (ic > m200).to_dict(), "ma50_up": (m50 > m50.shift(5)).to_dict()}
    G.update({"prices": prices, "meta": meta, "index": index, "test0": test0, "mkt": mkt,
              "panels": B.panels(prices, meta, index, days[days >= test0])})
    t1 = time.time()
    rows: list[dict] = []
    with Pool(procs) as pool:
        for res in pool.imap_unordered(walk, list(prices), chunksize=8):
            rows += res
    rep = summarize(rows)
    rep["seconds"] = {"fetch": round(t1 - t0), "walk": round(time.time() - t1)}
    rep["stocks"] = len(prices)
    return rep, rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", type=int, default=1100)
    ap.add_argument("--procs", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--out", default="research.json")
    a = ap.parse_args()
    rep, rows = run(a.bars, a.procs)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False, default=str))
    pd.DataFrame(rows).to_csv(Path(a.out).with_suffix(".csv.gz"), index=False)
    for k, v in rep.items():
        print(f"## {k}: {json.dumps(v, ensure_ascii=False, default=str)}")
