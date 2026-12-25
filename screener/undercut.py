"""언더컷 & 랠리 연구 (단타, 하락장 중심). 페이지에 올리지 않는다. 한투 키 안 씀 (네이버 일봉).

python -m screener.undercut --bars 1650 --out undercut.json

신호: 기준선(직전 N일 최저가, 또는 50·200일선)을 장중에 0.5~5% 깨고 내려갔다가 종가가 기준선 위, 당일 범위 위쪽(CLV ≥ 0.5)에서 끝남.
진입: 다음 날 시가 (시가가 손절가 이하면 취소). 손절: 언더컷 당일 저가 −0.5% (손절폭 최대 8%).
청산 규칙은 research.exits 와 같음 (t1·t3·1R/5일·1.5R/5일·10일선·3R …). 비용 왕복 0.20% (세금만).
지수 200일선 아래/위, 발견(2021-07~2022)/검증(2023~) 나눠 보고, 결과를 섞은 우연 기준과 비교.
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

REFS = ("low10", "low20", "low30", "ma50", "ma200")
TEST0 = "2021-07-01"
SHORT = RS.SHORT + ("ma10",)


def signals(df: pd.DataFrame, liq_min: float) -> list[dict]:
    o, h, l, c, v = (df[k] for k in ("open", "high", "low", "close", "volume"))
    rng = (h - l).replace(0, np.nan)
    clv = ((c - l) / rng).fillna(0.5)
    vol20 = v.rolling(20).mean().shift(1)
    liq = (c * v).rolling(20).mean()
    ma10 = sma(c, 10)
    refs = {"low10": l.shift(1).rolling(10).min(), "low20": l.shift(1).rolling(20).min(),
            "low30": l.shift(1).rolling(30).min(), "ma50": sma(c, 50), "ma200": sma(c, 200)}
    own200 = c > sma(c, 200)
    hi252 = h.rolling(252, min_periods=120).max()
    out = []
    for name, ref in refs.items():
        depth = (1 - l / ref) * 100
        ok = (depth >= 0.5) & (depth <= 5) & (c > ref) & (clv >= 0.5) & (liq >= liq_min)
        if name.startswith("ma"):
            ok &= c.shift(1) > ref.shift(1)          # 이평선 위에 있다가 장중에만 깬 경우
        ok &= df.index >= pd.Timestamp(TEST0)
        busy = -1
        for i in np.flatnonzero(ok.to_numpy()):
            if i <= busy or i + 1 >= len(df):
                continue
            stop = float(l.iloc[i]) * 0.995
            x = RS.exits(df, ma10, i, stop)
            if not x or x.get("cancel"):
                continue
            busy = x.pop("end")
            out.append({"ref": name, "date": df.index[i].strftime("%Y-%m-%d"), "i": int(i),
                        "depth": round(float(depth.iloc[i]), 2), "vol_x": round(float(v.iloc[i] / vol20.iloc[i]), 2) if vol20.iloc[i] else None,
                        "clv": round(float(clv.iloc[i]), 2), "own200": bool(own200.iloc[i]),
                        "from_high": round(float((c.iloc[i] / hi252.iloc[i] - 1) * 100), 1) if not pd.isna(hi252.iloc[i]) else None,
                        "ret5": round(float((c.iloc[i] / c.iloc[i - 5] - 1) * 100), 2), **x})
    return out


def st(x: pd.DataFrame) -> dict:
    if not len(x):
        return {"n": 0}
    return {"n": int(len(x)), **{k: round(float(x[k].mean()), 3) for k in SHORT + ("r3",)},
            "win_t3": round(float((x["t3"] > 0).mean() * 100), 1), "stop_pct": round(float(x["stop_pct"].median()), 2)}


MIN_D, MIN_V, MIN_R = 60, 30, 0.10


def scan_combos(t: pd.DataFrame, conds: dict, disc, val) -> list[dict]:
    out = []
    for name, m in conds.items():
        d, v = t[disc & m], t[val & m]
        if len(d) < MIN_D or len(v) < MIN_V:
            continue
        for ex in SHORT:
            dm, vm = float(d[ex].mean()), float(v[ex].mean())
            if dm >= MIN_R and vm >= MIN_R:
                out.append({"조건": name, "청산": ex, "발견": {"n": len(d), "R": round(dm, 3), "승률": round(float((d[ex] > 0).mean() * 100), 1)},
                            "검증": {"n": len(v), "R": round(vm, 3), "승률": round(float((v[ex] > 0).mean() * 100), 1)}})
    return out


def study(t: pd.DataFrame) -> dict:
    disc, val = t["date"] <= "2022-12-31", t["date"] >= "2023-01-01"
    fh = t["from_high"].fillna(-100)
    base = {f"기준 {r}": t["ref"] == r for r in REFS}
    extra = {"거래량 1배+": t["vol_x"].fillna(0) >= 1, "거래량 1.5배+": t["vol_x"].fillna(0) >= 1.5,
             "얕게(≤2%)": t["depth"] <= 2, "깊게(>2%)": t["depth"] > 2, "종가 고가권(CLV≥0.8)": t["clv"] >= 0.8,
             "종목 200일선 위": t["own200"], "종목 200일선 아래": ~t["own200"], "고점 −20% 안": fh >= -20,
             "고점 −40% 밖": fh < -40, "5일 하락": t["ret5"] < 0}
    conds = dict(base)
    for bn, bm in base.items():
        for en, em in extra.items():
            conds[f"{bn} & {en}"] = bm & em
    found = scan_combos(t, conds, disc, val)
    found.sort(key=lambda c: -min(c["발견"]["R"], c["검증"]["R"]))
    rng = np.random.default_rng(7)
    noise = []
    for _ in range(5):
        sh = t.copy()
        for msk in (disc, val):
            idx = sh.index[msk]
            sh.loc[idx, list(SHORT)] = sh.loc[idx, list(SHORT)].to_numpy()[rng.permutation(len(idx))]
        noise.append(len(scan_combos(sh, conds, disc, val)))
    return {"기준별": {k: {"발견": st(t[disc & m]), "검증": st(t[val & m])} for k, m in base.items()},
            "후보": found[:30], "후보 수": len(found), "우연 기준 후보 수(5회)": noise,
            "n_시험": len(conds) * len(SHORT), "기준": f"발견 n≥{MIN_D}·검증 n≥{MIN_V}, 두 기간 모두 R ≥ {MIN_R}"}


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
        ab = above[m]
        for r in rows:
            r |= {"code": code, "market": m, "idx_above200": bool(ab.get(pd.Timestamp(r["date"]), False))}
        return rows
    rows = []
    with ThreadPoolExecutor(C.WORKERS) as ex:
        for res in ex.map(job, list(meta)):
            rows += res
    t = pd.DataFrame(rows)
    return {"n": len(t), "period": [t["date"].min(), t["date"].max()],
            "하락장(지수 200일선 아래)": study(t[~t["idx_above200"]].reset_index(drop=True)),
            "상승장(지수 200일선 위)": study(t[t["idx_above200"]].reset_index(drop=True))}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", type=int, default=1650)
    ap.add_argument("--out", default="undercut.json")
    a = ap.parse_args()
    rep = run(a.bars)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False))
    for k, v in rep.items():
        print(f"## {k}: {json.dumps(v, ensure_ascii=False)}")
