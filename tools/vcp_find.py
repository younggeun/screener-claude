"""미너비니 정석(수축 → 마름 → 돌파 → 조정 → 다시 수축 → 돌파) 찾기 (연구용).  python -m tools.vcp_find --bars bars11/bars11y.pkl.gz

수익은 재지 않는다. 찾은 차트를 돌파한 날까지만 잘라 무작위로 내보내 사람이 먼저 본다 (research/vcp-2026-12).
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
from collections import Counter

import numpy as np
import pandas as pd

from screener import config as C

WIN, BASE_MIN = 130, 15          # 베이스를 찾는 기간, 가장 짧은 베이스 (거래일)
FIRST = (10., 35.)               # 첫 수축 깊이 %
LAST_MAX, LAST_RATIO = 10., .5   # 마지막 수축: 10% 이하이면서 첫 수축의 절반 이하
SHRINK = .8                      # 다음 수축이 앞 수축의 80% 이하일 때만 새 수축으로 센다
LAST_DAYS = 4                    # 마지막 수축은 돌파 전날까지 4일 이상
PIVOT_MIN = .85                  # 피벗이 베이스 꼭대기의 85% 이상
DRY5, DRY1 = .7, .5              # 돌파 전 5일 평균 ≤ 50일 평균 × 0.7, 마지막 수축에 × 0.5 이하인 날이 하루 이상
BO_VOL, BO_CLV = 1.5, .5         # 돌파일 거래량, 종가 위치
RUN = 30.                        # 베이스 전 오른 폭 %
NEXT_UP = 1.05                   # 다음 자리의 꼭대기는 앞 피벗보다 5% 이상 위


def contractions(h: np.ndarray, lo: np.ndarray, floor: float) -> list[tuple[int, int, float]]:
    """(고점 위치, 저점 위치, 깊이%). 꼭대기 → 그 뒤 최저 → 그 뒤 최고 → ... 로 큰 출렁임만 따라간다."""
    n, a, out = len(h), int(np.argmax(h >= h.max() * .97)), []
    while n - 1 - a >= 1:
        b = a + 1 + int(np.argmin(lo[a + 1:]))
        d = (1 - lo[b] / h[a]) * 100
        if d < floor:
            break
        if not out or d <= out[-1][2] * SHRINK:
            out.append((a, b, round(float(d), 1)))
        if b + 1 >= n:
            break
        a = b + 1 + int(np.argmax(h[b + 1:]))
    return out


def find(df: pd.DataFrame, floor_val: float) -> list[dict]:
    df = df[(df["high"] > 0) & (df["low"] > 0) & (df["volume"] > 0)]
    if len(df) < 260:
        return []
    c, h, lo, v = (df[k].astype(float) for k in ("close", "high", "low", "volume"))
    m50, m150, m200 = (c.rolling(k).mean() for k in (50, 150, 200))
    v50 = v.rolling(50).mean().shift(1)                                              # 전날까지
    tt = (c > m50) & (m50 > m150) & (m150 > m200) & (m200 > m200.shift(20)) & (c >= lo.rolling(250).min() * 1.3) & (c >= h.rolling(250).max() * .75)
    pos = ((c - lo) / (h - lo).replace(0, np.nan)).fillna(1.)
    dry = v.rolling(5).mean().shift(1) / v50
    pre = tt.shift(1, fill_value=False) & (v >= v50 * BO_VOL) & (pos >= BO_CLV) & (c > c.shift(1)) & (dry <= DRY5) & ((c * v).rolling(20).mean() >= floor_val)
    adr = ((h / lo - 1) * 100).rolling(20).mean()
    C_, H, L, V = c.to_numpy(), h.to_numpy(), lo.to_numpy(), v.to_numpy()
    out, prev = [], None
    for i in np.flatnonzero(pre.to_numpy()):
        if prev and (C_[prev["i"] + 1:i] < prev["stop"]).any():                       # 추세가 깨지면 처음부터
            prev = None
        s = max(0, i - WIN)
        cs = contractions(H[s:i], L[s:i], max(3., float(adr.iat[i - 1])))
        if len(cs) < 2:
            continue
        a, b, last = cs[-1]
        top, pivot, first, start = H[s:i].max(), H[s + a], cs[0][2], s + cs[0][0]
        if not (FIRST[0] <= first <= FIRST[1] and last <= min(LAST_MAX, first * LAST_RATIO) and i - start >= BASE_MIN and i - 1 - (s + a) >= LAST_DAYS):
            continue
        if pivot < top * PIVOT_MIN or not (C_[i] > pivot >= C_[i - 1]) or V[s + a:i].min() > v50.iat[i] * DRY1:
            continue
        if (H[start] / L[max(0, start - WIN):start + 1].min() - 1) * 100 < RUN:
            continue
        if prev and start <= prev["i"]:
            continue                                                                  # 같은 베이스를 다시 넘은 것
        seat = prev["seat"] + 1 if prev and top >= prev["pivot"] * NEXT_UP else 1
        x = {"i": int(i), "seat": seat, "pivot": float(pivot), "stop": float(L[s + b]), "start": int(start), "cs": [(int(s + p), int(s + q), d) for p, q, d in cs],
             "dry": round(float(dry.iat[i]), 2), "vol": round(float(V[i] / v50.iat[i]), 1), "over": round(float(C_[i] / pivot - 1) * 100, 1),
             "prev": prev and {k: prev[k] for k in ("i", "pivot")} if seat > 1 else None, "date": str(df.index[i].date())}
        out.append(x)
        prev = x
    return out


def main() -> None:
    from screener import data
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", default="bars11/bars11y.pkl.gz")
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    raw = pickle.load(gzip.open(a.bars, "rb"))
    u = data.universe().set_index("code")
    allx = []
    for k, df in raw.items():
        if k in u.index:
            allx += [x | {"code": k} for x in find(df, C.LIQ_KOSPI if u.at[k, "market"] == "KOSPI" else C.LIQ_KOSDAQ)]
    print("INFO|종목", len(raw), "찾은 자리", len(allx), "첫", sum(x["seat"] == 1 for x in allx), "두 번째", sum(x["seat"] == 2 for x in allx), "세 번째 이상", sum(x["seat"] > 2 for x in allx))
    print("INFO|해마다 [첫, 두 번째 이상]", json.dumps({y: [sum(x["date"][:4] == y and x["seat"] == 1 for x in allx), sum(x["date"][:4] == y and x["seat"] > 1 for x in allx)]
                                                  for y in sorted({x["date"][:4] for x in allx})}))
    print("INFO|수축 횟수", dict(Counter(len(x["cs"]) for x in allx)), "베이스 일수 중앙", np.median([x["i"] - x["start"] for x in allx]),
          "피벗 위 종가 % 25·50·75·90", np.percentile([x["over"] for x in allx], [25, 50, 75, 90]).round(1).tolist())
    rng = np.random.default_rng(a.seed)
    for g in ([x for x in allx if x["seat"] == 1], [x for x in allx if x["seat"] > 1]):
        for q in rng.permutation(len(g))[:a.n]:
            x = g[q]
            df = raw[x["code"]]
            df = df[(df["high"] > 0) & (df["low"] > 0) & (df["volume"] > 0)]
            s = max(0, min(x["start"] - 45, x["i"] - 100, (x["prev"]["i"] - 45) if x["prev"] else 10 ** 9))
            d = df.iloc[s:x["i"] + 1]                                                 # 돌파한 날까지만. 그 뒤는 내보내지 않는다
            m = df["close"].rolling(50).mean().iloc[s:x["i"] + 1]
            print("CHART|" + json.dumps(x | {"name": u.at[x["code"], "name"], "s": int(s), "days": [str(t.date())[2:] for t in d.index],
                                            "bars": d[["open", "high", "low", "close", "volume"]].astype(int).to_numpy().tolist(), "m50": m.round().fillna(0).astype(int).tolist()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
