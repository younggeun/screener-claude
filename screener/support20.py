"""'20주선은 강한 지지선' 검증. 페이지에 올리지 않는다. 한투 키 안 씀 (네이버 일봉 → 주봉).

python -m screener.support20 --bars 1650 --out support20.json

같은 조건으로 여러 주봉 이평(10·13·15·20·25·30·40주)을 비교한다. 20주선만 유독 잘 버티면 '특별한 지지',
다른 선도 비슷하면 '상승 추세 종목이 이평 근처에서 쉬는 일반 현상'.
사건: 직전 8주 연속 주 종가 > MA, 이번 주 저가가 MA +1% 안까지 내려옴 (첫 터치, 이후 4주 쉼).
결과 (그다음 주부터 8주 안):
  지지  : 주 종가가 MA −3% 아래로 한 번도 안 닫히고, 터치 주 종가 대비 +10% 도달
  붕괴  : 주 종가가 MA −3% 아래로 닫힘
  수익률: 터치 주 종가 → 4주·8주 뒤 종가 %
비교 기준: 같은 종목·같은 시기 아무 주(8주 연속 MA 위인 주)의 4주·8주 수익률 (터치 아닌 주).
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
from .weekly20 import weekly

TEST0 = "2021-07-01"
LENS = (10, 13, 15, 20, 25, 30, 40)


def events(df: pd.DataFrame, liq_min: float) -> list[dict]:
    if len(df) < 300:
        return []
    w = weekly(df)
    c, lo = w["close"].to_numpy(float), w["low"].to_numpy(float)
    liq = (df["close"] * df["volume"]).rolling(20).mean().reindex(w.index).to_numpy(float)
    dates = w.index
    out = []
    for L in LENS:
        ma = sma(w["close"], L).to_numpy(float)
        rising = np.r_[np.full(4, False), ma[4:] > ma[:-4]]
        above = c > ma
        run = np.zeros(len(c), int)
        for i in range(1, len(c)):
            run[i] = run[i - 1] + 1 if above[i] else 0
        nxt = -1
        for i in range(9, len(c) - 8):
            if dates[i] < pd.Timestamp(TEST0) or np.isnan(ma[i]) or liq[i] < liq_min:
                continue
            if run[i - 1] < 8:
                continue
            base = {"L": L, "date": dates[i].strftime("%Y-%m-%d"), "rising": bool(rising[i]),
                    "r4": round((c[i + 4] / c[i] - 1) * 100, 2), "r8": round((c[i + 8] / c[i] - 1) * 100, 2)}
            touch = lo[i] <= ma[i] * 1.01 and i > nxt
            if touch:
                fut_c, fut_ma = c[i + 1:i + 9], ma[i + 1:i + 9]
                brk = fut_c < fut_ma * 0.97
                k = int(np.argmax(brk)) if brk.any() else 99
                up = np.flatnonzero(fut_c >= c[i] * 1.10)
                hold = bool(up.size and up[0] < k)
                out.append(base | {"touch": True, "closed_above": bool(c[i] >= ma[i]), "broke": bool(brk.any()),
                                   "held_up10": hold})
                nxt = i + 4
            elif above[i] and lo[i] > ma[i] * 1.05:     # 비교 기준: MA에서 떨어진 평범한 상승 주
                out.append(base | {"touch": False})
    return out


def summarize(t: pd.DataFrame) -> dict:
    res = {}
    for L in LENS:
        a = t[t["L"] == L]
        tch, ctl = a[a["touch"]], a[~a["touch"]]
        if not len(tch):
            continue

        def one(x, y):
            return {"n": int(len(x)), "지지(+10% 먼저)%": round(float(x["held_up10"].mean() * 100), 1),
                    "붕괴(−3% 이탈)%": round(float(x["broke"].mean() * 100), 1),
                    "4주 수익%": round(float(x["r4"].mean()), 2), "8주 수익%": round(float(x["r8"].mean()), 2),
                    "8주 중앙%": round(float(x["r8"].median()), 2),
                    "평소 8주 수익%": round(float(y["r8"].mean()), 2) if len(y) else None}
        row = {"전체": one(tch, ctl), "MA 상승 중": one(tch[tch["rising"]], ctl[ctl["rising"]]),
               "터치 주 종가 MA 위": one(tch[tch["closed_above"]], ctl)}
        for nm, m in {"2021~22": tch["date"] <= "2022-12-31", "2023~24": (tch["date"] >= "2023") & (tch["date"] <= "2024-12-31"),
                      "2025~": tch["date"] >= "2025"}.items():
            cm = {"2021~22": ctl["date"] <= "2022-12-31", "2023~24": (ctl["date"] >= "2023") & (ctl["date"] <= "2024-12-31"),
                  "2025~": ctl["date"] >= "2025"}[nm]
            row[nm] = one(tch[m], ctl[cm])
        for nm, m in {"지수 위": tch["idx_above200"], "지수 아래": ~tch["idx_above200"]}.items():
            row[nm] = one(tch[m], ctl[ctl["idx_above200"] == (nm == "지수 위")])
        res[f"{L}주선"] = row
    return res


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
            print(f"[s20] {code} {e}")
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
    return {"n": int(t["touch"].sum()), "study": summarize(t)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", type=int, default=1650)
    ap.add_argument("--out", default="support20.json")
    a = ap.parse_args()
    rep = run(a.bars)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False))
    for k, v in rep.items():
        print(f"## {k}: {json.dumps(v, ensure_ascii=False)}")
