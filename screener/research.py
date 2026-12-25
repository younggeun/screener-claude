"""전략 개선 연구용 백테스트.  python -m screener.research --bars 1100 --out research.json

backtest.py와 같은 데이터·같은 신호(scan.analyse)를 쓰되,
- 신호마다 특징(기법·셋업·RS·주도주·EP 이후 여부·손절폭·거래량 배수·이평선 이격·국면 비중 …)을 남기고
- 같은 가격 경로에서 청산 규칙 여러 개를 동시에 채점한다 (진입은 모두 다음 날 시가).
결과는 기법·셋업·조건별 × 청산 규칙별 승률·기대값(R). 전략 1.3(scan.analyse)은 S6 규칙을 반영했으므로 S0 현재 ≈ S6 이어야 한다. 페이지에 올리지 않는다 (연구용, 로그·파일로만).

청산 규칙 (모두 손절가 이탈 시 손절, 비용 왕복 0.20% (세금만))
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
EXITS = ("r3", "r2", "r3_10", "be_r3", "half", "ma10", "t1", "t3", "r1_5", "r15_5",
         "ma10_60", "ma20", "ch2c", "ch3c", "ch5c", "ch3i", "psh")
STRUCT = ("ma10_60", "ma20", "ch2c", "ch3c", "ch5c", "ch3i", "psh")   # 스윙 구조 청산 비교 (60일 보유 한도)
SHORT = ("t1", "t3", "r1_5", "r15_5")   # 단타: 다음날 종가 · 3일 종가 · 1R/5일 · 1.5R/5일 (모두 손절 포함)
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

    def pivots(kk, kind):
        """스윙 저점/고점: 좌우 kk봉 중 극값. (봉 위치, 값, 확정일=위치+kk). 확정 전엔 쓰지 않음 (미래 참조 없음)."""
        a = l if kind == "low" else h
        lo, hi = max(kk, i - 120), min(n - kk, i + 62)
        out = []
        for j in range(lo, hi):
            w = a[j - kk:j + kk + 1]
            if (a[j] == w.min()) if kind == "low" else (a[j] == w.max()):
                out.append((j, a[j], j + kk))
        return out

    def choch(kk, close_based=True, hold=60):
        """CHoCH: 상승 구조의 마지막 스윙 저점(HL)을 깨면 청산. 새 스윙 저점이 확정될 때마다 기준을 올림."""
        piv = pivots(kk, "low")
        ref, pi = None, 0
        while pi < len(piv) and piv[pi][2] <= i:            # 진입 전 확정된 마지막 스윙 저점
            ref = piv[pi][1]
            pi += 1
        for k in range(i + 1, min(i + 1 + hold, n)):
            if l[k] <= stop:
                return R(min(stop, o[k]) if k > i + 1 else stop), k - i
            if ref is not None and ref > stop:
                if close_based and c[k] < ref:
                    return (R(o[k + 1]), k - i) if k + 1 < n else (None, 0)
                if not close_based and l[k] < ref:
                    return R(min(ref, o[k]) if k > i + 1 else ref), k - i
            while pi < len(piv) and piv[pi][2] <= k:          # 오늘 확정된 새 스윙 저점 → 기준 올림 (내리진 않음)
                ref = piv[pi][1] if ref is None else max(ref, piv[pi][1])
                pi += 1
        return (None, 0) if i + hold >= n else (R(c[i + hold]), hold)

    def ma_trail(ma, hold=60):
        m = ma
        for k in range(i + 1, min(i + 1 + hold, n)):
            if l[k] <= stop:
                return R(min(stop, o[k]) if k > i + 1 else stop), k - i
            if c[k] < m[k]:
                return (R(o[k + 1]), k - i) if k + 1 < n else (None, 0)
        return (None, 0) if i + hold >= n else (R(c[i + hold]), hold)

    def prev_swing_high(hold=60):
        """이전 스윙 고점 익절: 진입가 위에 있는 가장 가까운 과거 스윙 고점(5봉)에서 매도, 없으면 10일선 추적."""
        tgt = [v for j, v, cf in pivots(5, "high") if cf <= i and v > e * 1.02]
        if not tgt:
            return ma_trail(m10, hold)
        t = min(tgt)
        for k in range(i + 1, min(i + 1 + hold, n)):
            if l[k] <= stop:
                return R(min(stop, o[k]) if k > i + 1 else stop), k - i
            if h[k] >= t:
                return R(max(t, o[k]) if k > i + 1 else t), k - i
            if c[k] < m10[k]:
                return (R(o[k + 1]), k - i) if k + 1 < n else (None, 0)
        return (None, 0) if i + hold >= n else (R(c[i + hold]), hold)

    m20 = pd.Series(c).rolling(20).mean().to_numpy()
    st_ = {"ma10_60": ma_trail(m10), "ma20": ma_trail(m20), "ch2c": choch(2), "ch3c": choch(3), "ch5c": choch(5),
           "ch3i": choch(3, False), "psh": prev_swing_high()}
    out = {"r3": target(3, 20), "r2": target(2, 20), "r3_10": target(3, 10), "be_r3": target(3, 20, True),
           "half": trail(True), "ma10": trail(False), "stop_pct": round(sp, 2),
           "t1": target(99, 1), "t3": target(99, 3), "r1_5": target(1, 5), "r15_5": target(1.5, 5),
           **{k: v[0] for k, v in st_.items()}, **{f"d_{k}": v[1] for k, v in st_.items()}}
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
                "attack": size >= 1,
                "ret5": round(float((c.iloc[i] / c.iloc[i - 5] - 1) * 100), 2),
                "gap_up": bool(df["open"].iloc[i] > df["high"].iloc[i - 1]),
                "close_hi": bool(clv.iloc[i] >= 0.8)}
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


MIN_D, MIN_V, MIN_R = 80, 40, 0.10


def _scan_combos(t, combos, disc, val) -> list[dict]:
    out = []
    for name, m in combos.items():
        d, v = t[disc & m], t[val & m]
        if len(d) < MIN_D or len(v) < MIN_V:
            continue
        for ex in SHORT:
            dm, vm = float(d[ex].mean()), float(v[ex].mean())
            if dm >= MIN_R and vm >= MIN_R:
                out.append({"조건": name, "청산": ex, "발견": {"n": len(d), "R": round(dm, 3), "승률": round(float((d[ex] > 0).mean() * 100), 1)},
                            "검증": {"n": len(v), "R": round(vm, 3), "승률": round(float((v[ex] > 0).mean() * 100), 1)}})
    return out


def bear_study(rows: list[dict]) -> dict:
    """지수 200일선 아래 날의 신호만: 특징 조건별 단타 기대값. 발견(~2022) / 검증(2023~) 둘 다 보고, 둘 다 플러스인 것만 후보."""
    t = pd.DataFrame(rows)
    t = t[(t["who"] == "전체") & (~t["above200"])].copy()
    fh = t["from_high"].fillna(-100)
    conds = {
        "전체": t["code"].notna(), "RS 90+": t["rs"].fillna(0) >= 90, "RS 95+": t["rs"].fillna(0) >= 95,
        "주도주": t["leader"], "고점 −10% 안": fh >= -10, "고점 −25% 밖": fh < -25,
        "돌파": t["kind"] == "돌파", "눌림": t["kind"] == "눌림", "EP 당일": t["ep_today"],
        "EP 이후": t["after_ep"], "거래량 2배+": t["vol_x"].fillna(0) >= 2, "거래량 5배+": t["vol_x"].fillna(0) >= 5,
        "손절 3% 미만": t["stop_pct"] < 3, "손절 5% 이상": t["stop_pct"] >= 5,
        "템플릿 6+": t["tt"] >= 6, "템플릿 3 이하": t["tt"] <= 3,
        "5일 +10% 이상": t["ret5"] >= 10, "5일 하락": t["ret5"] < 0, "갭상승": t["gap_up"], "종가 고가권": t["close_hi"],
        "20일선 아래": t["ma20_gap"] < 0, "50일선 위": t["ma50_gap"] > 0, "국면 방어": t["size"] <= 0,
        "50일선 상승(지수)": t["ma50_up"],
    }
    keys = list(conds)
    combos = {k: conds[k] for k in keys}
    for a in range(1, len(keys)):
        for b in range(a + 1, len(keys)):
            combos[f"{keys[a]} & {keys[b]}"] = conds[keys[a]] & conds[keys[b]]
    disc, val = t["date"] <= "2022-12-31", t["date"] >= "2023-01-01"
    out, cands = {"전체": {"발견": None, "검증": None}}, []
    found = _scan_combos(t, combos, disc, val)
    # 우연 기준: 같은 기간 안에서 청산 결과를 무작위로 섞어 5번 돌렸을 때 기준을 넘는 조합 수 (진짜가 이보다 확실히 많아야 의미)
    rng = np.random.default_rng(7)
    noise = []
    for _ in range(5):
        sh = t.copy()
        for msk in (disc, val):
            idx = sh.index[msk]
            sh.loc[idx, list(SHORT)] = sh.loc[idx, list(SHORT)].to_numpy()[rng.permutation(len(idx))]
        noise.append(len(_scan_combos(sh, combos, disc, val)))

    def st(x):
        return {"n": int(len(x)), **{k: round(float(x[k].mean()), 3) for k in SHORT + ("r3", "ma10")},
                "win_t3": round(float((x["t3"] > 0).mean() * 100), 1)} if len(x) else {"n": 0}
    out["전체"] = {"발견": st(t[disc]), "검증": st(t[val])}
    found.sort(key=lambda c: -min(c["발견"]["R"], c["검증"]["R"]))
    out["후보"] = found[:40]
    out["후보 수"] = len(found)
    out["우연 기준 후보 수(5회)"] = noise
    out["n_시험"] = len(combos) * len(SHORT)
    out["기준"] = f"발견 n≥{MIN_D}·검증 n≥{MIN_V}, 두 기간 모두 R ≥ {MIN_R}"
    for k in ("RS 90+", "고점 −10% 안", "돌파", "눌림", "EP 당일", "국면 방어", "5일 하락"):
        out[k] = {"발견": st(t[disc & conds[k]]), "검증": st(t[val & conds[k]])}
    return out


# ---------------- A. 국면별 청산: 신호일 지수가 200일선 위면 추세 추적, 아래면 짧게 ----------------
EXIT_COMBOS = {"모두 3R": ("r3", "r3"), "모두 10일선": ("ma10", "ma10"), "모두 절반익절": ("half", "half"),
               "위 10일선 / 아래 2R": ("ma10", "r2"), "위 10일선 / 아래 1R·5일": ("ma10", "r1_5"),
               "위 10일선 / 아래 3일": ("ma10", "t3"), "위 10일선 / 아래 1.5R·5일": ("ma10", "r15_5"),
               "위 절반익절 / 아래 2R": ("half", "r2"), "위 10일선 / 아래 진입 안 함": ("ma10", None)}


def exit_by_regime(rows: list[dict]) -> dict:
    """같은 신호(겹침 판단은 3R 기준 그대로)에 청산만 국면별로 바꿨을 때. 구간별 총 R·건당 R."""
    t = pd.DataFrame(rows)
    out = {}
    for strat in ("S6 = 1.3 현재 (S3+거래량≤5배)", "S5 S4+거래량≤5배"):
        g = t[(t["who"] == "S:" + strat) & (t["size"] > 0)]
        res = {}
        for name, (up, dn) in EXIT_COMBOS.items():
            r = np.where(g["above200"], g[up], g[dn] if dn else np.nan)
            x = pd.Series(r, index=g.index).dropna()
            dd = g.loc[x.index, "date"]
            per = {}
            for pn, a, b in PERIODS:
                m = (dd >= a) & (dd <= b)
                if m.any():
                    per[pn] = {"n": int(m.sum()), "합": round(float(x[m].sum()), 1), "건당": round(float(x[m].mean()), 3)}
            eq = x.loc[dd.sort_values().index].cumsum()
            res[name] = {"n": int(len(x)), "합": round(float(x.sum()), 1), "건당": round(float(x.mean()), 3),
                         "승률": round(float((x > 0).mean() * 100), 1),
                         "최대낙폭R": round(float((eq.cummax() - eq).max()), 1), "구간": per}
        out[strat] = res
    return out


# ---------------- C. 조정장에서 버틴 종목이 바닥 이후 더 오르나 ----------------
def _troughs(ic: pd.Series, drop: float = 15.0, rise: float = 15.0) -> list[pd.Timestamp]:
    """지수가 직전 고점 대비 drop% 넘게 빠졌다가, 저점에서 rise% 넘게 오른 저점들."""
    out, peak, low, low_d = [], ic.iloc[0], ic.iloc[0], ic.index[0]
    state = "up"
    for d, v in ic.items():
        if state == "up":
            peak = max(peak, v)
            if v <= peak * (1 - drop / 100):
                state, low, low_d = "down", v, d
        else:
            if v < low:
                low, low_d = v, d
            if v >= low * (1 + rise / 100):
                out.append(low_d)
                state, peak = "up", v
    return out


def survivors(rows: list[dict], prices: dict, meta: dict, index: dict) -> dict:
    """저점 T에서: (a) 52주 고점 −15% 안을 지킨 종목, (b) T 전 60거래일 안에 1.3 신호가 난 종목, (c) 나머지.
    T 이후 63·126거래일 수익률 중앙값·지수 이긴 비율. 거래대금 기준 통과 종목만."""
    t = pd.DataFrame(rows)
    sig = t[t["who"] == "S:S6 = 1.3 현재 (S3+거래량≤5배)"][["code", "date"]]
    out = {}
    for m, idx in index.items():
        ic = idx["close"]
        for T in _troughs(ic):
            if T < G["test0"]:
                continue
            pos = ic.index.get_loc(T)
            if pos + 63 >= len(ic):
                continue
            t60 = ic.index[max(0, pos - 60)].strftime("%Y-%m-%d")
            s_codes = set(sig[(sig["date"] >= t60) & (sig["date"] <= T.strftime("%Y-%m-%d"))]["code"])
            res = {"near": [], "signal": [], "rest": []}
            idx_r = {h: float(ic.iloc[min(pos + h, len(ic) - 1)] / ic.iloc[pos] - 1) * 100 for h in (63, 126)}
            for code, df in prices.items():
                if meta[code]["market"] != m or T not in df.index:
                    continue
                i = df.index.get_loc(T)
                if i < 252 or i + 63 >= len(df):
                    continue
                c = df["close"]
                if float((c * df["volume"]).iloc[i - 19:i + 1].mean()) < (C.LIQ_KOSPI if m == "KOSPI" else C.LIQ_KOSDAQ):
                    continue
                fh = (c.iloc[i] / df["high"].iloc[i - 251:i + 1].max() - 1) * 100
                r = {h: float(c.iloc[min(i + h, len(c) - 1)] / c.iloc[i] - 1) * 100 for h in (63, 126) if i + h < len(c)}
                grp = "signal" if code in s_codes else "near" if fh >= -15 else "rest"
                res[grp].append(r)
            summ = {}
            for g, lst in res.items():
                if not lst:
                    continue
                d = pd.DataFrame(lst)
                summ[g] = {"n": len(d)} | {f"{h}일 중앙값%": round(float(d[h].median()), 1) for h in d.columns} \
                    | {f"{h}일 지수 이김%": round(float((d[h] > idx_r[h]).mean() * 100), 1) for h in d.columns} \
                    | {f"{h}일 +50% 이상%": round(float((d[h] >= 50).mean() * 100), 1) for h in d.columns}
            out[f"{m} {T.strftime('%Y-%m-%d')}"] = {"지수": {f"{h}일%": round(v, 1) for h, v in idx_r.items()}, **summ}
    return out


def stats(t: pd.DataFrame) -> dict:
    out = {"n": int(len(t))}
    if t.empty:
        return out
    for k in EXITS:
        out[k] = round(float(t[k].mean()), 3)
    out["win_r3"] = round(float((t["r3"] > 0).mean() * 100), 1)
    for k in ("ma10_60", "ch3c", "ma20"):
        if k in t:
            out[f"win_{k}"] = round(float((t[k] > 0).mean() * 100), 1)
            out[f"big_{k}"] = round(float((t[k] >= 3).mean() * 100), 1)        # 3R 이상 큰 수익 비율
            out[f"days_{k}"] = float(t[f"d_{k}"].median())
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
                            "per_year_struct": {y: {k: round(float(g[g["date"].str[:4] == y][k].mean()), 3) for k in STRUCT}
                                                for y in yrs if (g["date"].str[:4] == y).any()},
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
    rep["bear"] = bear_study(rows)
    rep["exit_by_regime"] = exit_by_regime(rows)
    rep["survivors"] = survivors(rows, prices, meta, index)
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
