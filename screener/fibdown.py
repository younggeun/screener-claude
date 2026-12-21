"""하락 피보나치 검증. 페이지에 올리지 않는다. 한투 키 안 씀 (네이버 일봉).

python -m screener.fibdown --bars 1650 --out fibdown.json

사건 (미래 정보 없음):
  H  = 120일 최고가, 그 뒤 최저가 L, 낙폭 H→L ≥ 30%
  L  = 5봉 스윙 저점: L 뒤 5봉 동안 더 낮은 저가가 없을 때 확인 (확인일 c = L + 5봉)
  하락 피보 가격 = L + r × (H − L)

1) 저항 검증: 비율 r마다, c 이후 고가가 처음 그 가격에 닿으면(바닥 L 종가 이탈 전) 20봉 안에
   막힘 = 종가가 레벨 − 폭 10% 아래로 먼저 내려감 / 돌파 = 종가가 레벨 + 폭 5% 위로 먼저 올라감.
   피보(38.2·50·61.8·78.6) 막힘률이 이웃 대조 비율보다 튀면 '특별한 저항'.
   + 반등 고점 분포: c 이후 (L 종가 이탈 또는 60봉) 전까지 최고가가 하락 폭의 몇 %까지 갔나.
2) 바닥 반등 단타: c 종가 진입 (단, 아직 하락 폭 23.6% 아래일 때), 손절 L × 0.99,
   목표 = 하락 피보 r (지정가, 갭이면 시가), 30봉 지나면 종가 청산. 목표 비율별 R.
칸: 지수 200일선 위/아래 × 발굴(≤2022)/검증(2023~).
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
from .indicators import sma

TEST0 = "2021-07-01"
FIB = (0.382, 0.5, 0.618, 0.786)
RATIOS = (0.30, 0.35, 0.382, 0.40, 0.45, 0.50, 0.55, 0.60, 0.618, 0.65, 0.70, 0.75, 0.786, 0.85)
TARGETS = (0.236, 0.30, 0.35, 0.382, 0.45, 0.50, 0.55, 0.618)
K, DROP, LOOK, HOLD = 5, 0.30, 120, 30


def events(df: pd.DataFrame, liq_min: float) -> list[dict]:
    o, h, lo, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    liq = (df["close"] * df["volume"]).rolling(20).mean().to_numpy(float)
    dates, n = df.index, len(df)
    out, nxt = [], 0
    for l in range(LOOK, n - K - 2):
        cf = l + K                                   # 확인일
        if cf < nxt or dates[cf] < pd.Timestamp(TEST0):
            continue
        if lo[l] > lo[l - K:l].min() or lo[l] >= lo[l + 1:cf + 1].min():   # 5봉 스윙 저점 (왼쪽·오른쪽)
            continue
        hi_pos = l - LOOK + int(np.argmax(h[l - LOOK:l]))
        H, L = h[hi_pos], lo[l]
        if L > H * (1 - DROP) or liq[cf] < liq_min:
            continue
        if lo[hi_pos:l].min() < L:                   # H 이후 최저가가 이 저점이어야
            continue
        rng = H - L
        # 바닥 종가 이탈일 (사건 끝)
        brk = np.flatnonzero(c[cf + 1:] < L)
        end = cf + 1 + int(brk[0]) if brk.size else n
        ev = {"date": dates[cf].strftime("%Y-%m-%d"), "drop": round((1 - L / H) * 100, 1)}
        # 반등 고점 분포
        e60 = min(end, cf + 61, n)
        ev["peak"] = round(float((h[cf + 1:e60].max() - L) / rng), 3) if e60 > cf + 1 else None
        # 1) 레벨 반응
        res = {}
        for r in RATIOS:
            P = L + r * rng
            if c[cf] >= P:                           # 이미 위
                continue
            t = np.flatnonzero(h[cf + 1:end] >= P)
            if not t.size:
                continue
            t = cf + 1 + int(t[0])
            fut = c[t:min(t + 21, n)]
            dn = np.flatnonzero(fut <= P - 0.10 * rng)
            up = np.flatnonzero(fut >= P + 0.05 * rng)
            a, b = (dn[0] if dn.size else 99), (up[0] if up.size else 99)
            res[str(r)] = "rej" if a < b else ("brk" if b < a else "none")
        ev["lv"] = res
        # 2) 단타
        if c[cf] < L + 0.236 * rng:
            entry, stop = c[cf], L * 0.99
            R = entry - stop
            tr = {}
            for r in TARGETS:
                T = L + r * rng
                if T <= entry:
                    continue
                out_r = None
                for j in range(cf + 1, min(cf + 1 + HOLD, n)):
                    if o[j] <= stop or lo[j] <= stop:
                        out_r = (min(o[j], stop) - entry) / R
                        break
                    if h[j] >= T:
                        out_r = (max(o[j], T) - entry) / R
                        break
                if out_r is None:
                    j = min(cf + HOLD, n - 1)
                    out_r = (c[j] - entry) / R
                tr[str(r)] = round(float(out_r), 3)
            ev["risk%"] = round(R / entry * 100, 1)
            ev["tr"] = tr
        out.append(ev)
        nxt = cf + 20                                # 같은 하락의 연속 저점 중복 방지
    return out


def cells(t: pd.DataFrame) -> dict:
    disc = t["date"] <= "2022-12-31"
    up = t["idx_above200"]
    return {"전체": t, "지수 아래·발굴": t[~up & disc], "지수 아래·검증": t[~up & ~disc],
            "지수 위·발굴": t[up & disc], "지수 위·검증": t[up & ~disc]}


def summarize(t: pd.DataFrame) -> dict:
    rep = {}
    for nm, x in cells(t).items():
        lv = {}
        for r in RATIOS:
            v = x["lv"].map(lambda d: d.get(str(r)))
            v = v[v.notna()]
            if len(v) < 20:
                continue
            lv[f"{'★' if r in FIB else ''}{r * 100:g}%"] = {"n": int(len(v)), "막힘%": round(float((v == "rej").mean() * 100), 1),
                                                          "돌파%": round(float((v == "brk").mean() * 100), 1)}
        pk = x["peak"].dropna()
        bins = np.arange(0, 1.05, 0.05)
        hist = np.histogram(pk.clip(upper=1.0), bins=bins)[0]
        tr = x[x["tr"].notna()] if "tr" in x else x.iloc[0:0]
        trd = {}
        for r in TARGETS:
            v = tr["tr"].map(lambda d: d.get(str(r))).dropna()
            if len(v) < 20:
                continue
            trd[f"{'★' if r in (0.236,) + FIB else ''}{r * 100:g}%"] = {
                "n": int(len(v)), "평균R": round(float(v.mean()), 3), "승률%": round(float((v > 0).mean() * 100), 1),
                "중앙R": round(float(v.median()), 2)}
        rep[nm] = {"사건": int(len(x)), "레벨 반응": lv,
                   "반등 고점 분포(하락폭 %, 5칸)": {f"{int(b * 100)}": int(k) for b, k in zip(bins[:-1], hist)},
                   "단타 목표별": trd,
                   "손절폭 중앙%": round(float(tr["risk%"].median()), 1) if len(tr) else None}
    return rep


def run(bars: int) -> dict:
    index = {m: data.ohlcv(m, bars) for m in ("KOSPI", "KOSDAQ")}
    above = {m: (d["close"] > sma(d["close"], 200)) for m, d in index.items()}
    meta = {r.code: r.market for r in data.universe().itertuples()}

    def job(code):
        try:
            df = data.ohlcv(code, bars)
            if df is None or len(df) < 300:
                return []
            m = meta[code]
            rows = events(df, C.LIQ_KOSPI if m == "KOSPI" else C.LIQ_KOSDAQ)
        except Exception as e:  # noqa: BLE001
            print(f"[fib] {code} {e}")
            return []
        ab = above[meta[code]]
        for r in rows:
            r["idx_above200"] = bool(ab.asof(pd.Timestamp(r["date"])))
        return rows
    rows = []
    with ThreadPoolExecutor(C.WORKERS) as ex:
        for res in ex.map(job, list(meta)):
            rows += res
    t = pd.DataFrame(rows)
    if "tr" not in t:
        t["tr"] = None
    return {"n": int(len(t)), "study": summarize(t)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", type=int, default=1650)
    ap.add_argument("--out", default="fibdown.json")
    a = ap.parse_args()
    rep = run(a.bars)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False))
    for k, v in rep.items():
        print(f"## {k}: {json.dumps(v, ensure_ascii=False)}")
