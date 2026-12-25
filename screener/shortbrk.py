"""종목 200일선 위 + 단기 돌파 + 단기 정배열 연구 (지수 무관). 페이지에 올리지 않는다. 한투 키 안 씀 (네이버 일봉).

python -m screener.shortbrk --bars 1650 --out shortbrk.json

신호: 종목 종가 > 200일선, 종가가 직전 N일(10·20) 최고가 돌파, 당일 범위 위쪽(CLV ≥ 0.5), 거래대금 기준 통과.
특징: 단기 정배열(5>10>20 · 5>10>20>50 · 10>20>50), 200일선 상승, 거래량 배수, 52주 고점 거리 등.
진입: 다음 날 시가. 손절: 돌파 당일 저가 −0.5% (최대 8%). 청산은 research.exits 와 같음. 비용 왕복 0.20% (세금만).
지수 200일선 위/아래 따로 보고, '지수 무관' = 두 경우 모두 발견·검증 플러스인 조건만 후보.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from . import data
from . import research as RS
from .indicators import sma

TEST0 = "2021-07-01"
EX = ("t1", "t3", "r1_5", "r15_5", "ma10", "r3")


def signals(df: pd.DataFrame, liq_min: float) -> list[dict]:
    o, h, l, c, v = (df[k] for k in ("open", "high", "low", "close", "volume"))
    clv = ((c - l) / (h - l).replace(0, np.nan)).fillna(0.5)
    vol50 = v.rolling(50).mean().shift(1)
    liq = (c * v).rolling(20).mean()
    m5, m10, m20, m50, m200 = (sma(c, n) for n in (5, 10, 20, 50, 200))
    hi252 = h.rolling(252, min_periods=120).max()
    base = (c > m200) & (clv >= 0.5) & (liq >= liq_min) & (df.index >= pd.Timestamp(TEST0))
    mas = pd.concat([m5, m10, m20, m50], axis=1)
    spread = ((mas.max(axis=1) - mas.min(axis=1)) / c * 100).shift(1)        # 돌파 전날 기준 이평 수렴 폭 %
    mas3 = pd.concat([m5, m10, m20], axis=1)
    spread3 = ((mas3.max(axis=1) - mas3.min(axis=1)) / c * 100).shift(1)
    rng_pct = ((h - l) / c * 100)
    adr5, adr20 = rng_pct.rolling(5).mean().shift(1), rng_pct.rolling(20).mean().shift(1)
    feats = {"a5_10_20": (m5 > m10) & (m10 > m20), "a5_10_20_50": (m5 > m10) & (m10 > m20) & (m20 > m50),
             "a10_20_50": (m10 > m20) & (m20 > m50), "m200_up": m200 > m200.shift(20),
             "sq2": spread <= 2, "sq3": spread <= 3, "sq5": spread <= 5, "sq3_short": spread3 <= 2,
             "adr_contract": adr5 < adr20 * 0.8}
    out = []
    for n in (10, 20):
        brk = base & (c > h.shift(1).rolling(n).max())
        busy = -1
        for i in np.flatnonzero(brk.to_numpy()):
            if i <= busy or i + 1 >= len(df):
                continue
            x = RS.exits(df, m10, i, float(l.iloc[i]) * 0.995)
            if not x or x.get("cancel"):
                continue
            busy = x.pop("end")
            out.append({"n": n, "date": df.index[i].strftime("%Y-%m-%d"),
                        **{k: bool(s.iloc[i]) for k, s in feats.items()},
                        "vol_x": round(float(v.iloc[i] / vol50.iloc[i]), 2) if vol50.iloc[i] else None,
                        "from_high": round(float((c.iloc[i] / hi252.iloc[i] - 1) * 100), 1) if not pd.isna(hi252.iloc[i]) else None,
                        "ma20_gap": round(float((c.iloc[i] / m20.iloc[i] - 1) * 100), 2),
                        "chg": round(float((c.iloc[i] / c.iloc[i - 1] - 1) * 100), 2), **x})
    return out


def st(x: pd.DataFrame) -> dict:
    if not len(x):
        return {"n": 0}
    return {"n": int(len(x)), **{k: round(float(x[k].mean()), 3) for k in EX},
            "win_t3": round(float((x["t3"] > 0).mean() * 100), 1), "stop_pct": round(float(x["stop_pct"].median()), 2)}


def conditions(t: pd.DataFrame) -> dict:
    fh = t["from_high"].fillna(-100)
    base = {"10일 돌파": t["n"] == 10, "20일 돌파": t["n"] == 20}
    align = {"정배열 없음": t["n"] > 0, "5>10>20": t["a5_10_20"], "5>10>20>50": t["a5_10_20_50"], "10>20>50": t["a10_20_50"],
             "수렴 5·10·20·50 ≤2%": t["sq2"], "수렴 ≤3%": t["sq3"], "수렴 ≤5%": t["sq5"], "수렴 5·10·20 ≤2%": t["sq3_short"],
             "변동폭 수축(5일<20일×0.8)": t["adr_contract"], "수렴 ≤3% & 변동폭 수축": t["sq3"] & t["adr_contract"]}
    extra = {"": t["n"] > 0, "거래량 1.5배+": t["vol_x"].fillna(0) >= 1.5, "거래량 2배+": t["vol_x"].fillna(0) >= 2,
             "200일선 상승": t["m200_up"], "고점 −10% 안": fh >= -10, "20일선 +8% 이내": t["ma20_gap"] <= 8,
             "당일 +5% 이하": t["chg"] <= 5}
    out = {}
    for bn, bm in base.items():
        for an, am in align.items():
            for en, em in extra.items():
                out[" & ".join(x for x in (bn, an, en) if x)] = bm & am & em
    return out


MIN_D, MIN_V, MIN_R = 60, 30, 0.10


def study(t: pd.DataFrame) -> dict:
    """지수 위/아래 × 발견/검증 네 칸 모두 R ≥ MIN_R 이어야 '지수 무관' 후보."""
    conds = conditions(t)
    up = t["idx_above200"]
    cells = {"위·발견": up & (t["date"] <= "2022-12-31"), "위·검증": up & (t["date"] >= "2023-01-01"),
             "아래·발견": ~up & (t["date"] <= "2022-12-31"), "아래·검증": ~up & (t["date"] >= "2023-01-01")}

    def find(tt):
        res = []
        for name, m in conds.items():
            sub = {k: tt[m & c] for k, c in cells.items()}
            if min(len(sub[k]) for k in ("위·발견", "아래·발견")) < MIN_D or min(len(sub[k]) for k in ("위·검증", "아래·검증")) < MIN_V:
                continue
            for ex in EX:
                rs = {k: float(s[ex].mean()) for k, s in sub.items()}
                if min(rs.values()) >= MIN_R:
                    res.append({"조건": name, "청산": ex, **{k: {"n": len(sub[k]), "R": round(rs[k], 3)} for k in cells}})
        return res
    found = find(t)
    found.sort(key=lambda c: -min(c[k]["R"] for k in cells))
    rng = np.random.default_rng(7)
    noise = []
    for _ in range(5):
        sh = t.copy()
        for c in cells.values():
            idx = sh.index[c]
            sh.loc[idx, list(EX)] = sh.loc[idx, list(EX)].to_numpy()[rng.permutation(len(idx))]
        noise.append(len(find(sh)))
    table = {}
    for name in [k for k in conds if k.count("&") <= 1]:   # 기본·정배열 조합 요약
        m = conds[name]
        table[name] = {k: st(t[m & c]) for k, c in cells.items()}
    return {"요약": table, "후보": found[:30], "후보 수": len(found), "우연 기준 후보 수(5회)": noise,
            "n_시험": len(conds) * len(EX), "기준": f"지수 위·아래 × 발견·검증 네 칸 모두 R ≥ {MIN_R} (발견 n≥{MIN_D}, 검증 n≥{MIN_V})"}


def run(bars: int) -> dict:
    index = {m: data.ohlcv(m, bars) for m in ("KOSPI", "KOSDAQ")}
    above = {m: (d["close"] > sma(d["close"], 200)) for m, d in index.items()}
    uni = data.universe()
    meta = {r.code: r.market for r in uni.itertuples()}

    def job(code):
        try:
            df = data.ohlcv(code, bars)
        except Exception:  # noqa: BLE001
            return []
        if df is None or len(df) < 300:
            return []
        m = meta[code]
        rows = signals(df, C.LIQ_KOSPI if m == "KOSPI" else C.LIQ_KOSDAQ)
        for r in rows:
            r |= {"code": code, "market": m, "idx_above200": bool(above[m].get(pd.Timestamp(r["date"]), False))}
        return rows
    rows = []
    with ThreadPoolExecutor(C.WORKERS) as ex:
        for res in ex.map(job, list(meta)):
            rows += res
    t = pd.DataFrame(rows)
    return {"n": len(t), "period": [t["date"].min(), t["date"].max()], "study": study(t)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", type=int, default=1650)
    ap.add_argument("--out", default="shortbrk.json")
    a = ap.parse_args()
    rep = run(a.bars)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False))
    for k, v in rep.items():
        print(f"## {k}: {json.dumps(v, ensure_ascii=False)}")
