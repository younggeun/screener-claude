"""왜 정석이 아무 종목과 같은지 들여다보기 (연구용, 참고. 합격 여부를 정하지 않는다).  python -m tools.vcp_after

1) 사용자가 결과를 모른 채 정석인지 봐 준 무작위 12종목의 그 뒤 일봉  2) +20/30/50/100% 에 −10% 보다 먼저 닿을 확률: 정석 / 같은 날 모든 종목
"""
from __future__ import annotations

import gzip
import json
import pickle

import numpy as np
import pandas as pd

from screener import config as C, data
from screener.exits import Prep

from .account_lab import clean
from .vcp_find import find_user
from .vcp_prob_lab import PERIODS, stairs, touch

SEEN = (("007770", "2022-07-08"), ("068270", "2024-07-25"), ("179900", "2019-03-19"), ("023410", "2018-05-14"), ("045660", "2018-01-29"), ("462860", "2026-09-01"),
        ("064480", "2023-02-24"), ("042600", "2021-09-24"), ("195870", "2022-04-12"), ("005070", "2021-07-01"), ("207940", "2022-07-28"), ("054180", "2020-10-06"))


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    u = data.universe().set_index("code")
    for no, (k, day) in enumerate(SEEN, 1):
        d = clean(raw[k])
        i = d.index.get_loc(pd.Timestamp(day))
        ret, end, live, ups = stairs(Prep(d), i)
        t = [float(touch(d["open"].to_numpy()[:, None], d["high"].to_numpy()[:, None], d["low"].to_numpy()[:, None], i, .1)[0])]
        z = d.iloc[max(0, i - 40):max(i + 61, end + 6)]
        print("AFTER|" + json.dumps({"no": no, "code": k, "name": u.at[k, "name"], "date": day, "b": min(i, 40), "end": int(end - i + min(i, 40)), "ret": ret, "live": live, "ups": ups, "first": t[0],
                                     "days": [str(x.date())[2:] for x in z.index], "bars": z.astype(int).to_numpy().tolist()}, ensure_ascii=False))
    codes = [k for k in raw if k in u.index]
    days = data.ohlcv("KOSPI", 3000).index
    f = {x: pd.DataFrame({k: raw[k][x].astype(float) for k in codes}).reindex(days) for x in ("open", "high", "low", "close", "volume")}
    O, H, L = (f[x].where(f[x] > 0).to_numpy() for x in ("open", "high", "low"))
    floor = pd.Series({k: C.LIQ_KOSPI if u.at[k, "market"] == "KOSPI" else C.LIQ_KOSDAQ for k in codes})
    liq = ((f["close"] * f["volume"]).rolling(20, min_periods=20).mean().ge(floor, axis=1) & (f["close"].notna().cumsum() >= C.MIN_CANDLES) & f["close"].notna()).to_numpy()
    adr = ((f["high"] / f["low"].where(f["low"] > 0) - 1).rolling(20, min_periods=15).mean() * 100).to_numpy()
    sig: dict[int, list[int]] = {}
    for j, k in enumerate(codes):
        for x in find_user(raw[k], float(floor[k])):
            i = days.get_indexer([pd.Timestamp(x["date"])])[0]
            if 0 <= i < len(days) - 1 and PERIODS[0][1] <= x["date"] <= PERIODS[1][2]:
                sig.setdefault(i, []).append(j)
    for tag, a, b in PERIODS:
        for up in (.1, .2, .3, .5, 1.):
            A, B, S, n = [], [], [], 0
            for i, js in sig.items():
                if not a <= str(days[i].date()) <= b:
                    continue
                t = touch(O, H, L, i, .1, up)
                x = t[js]
                ok = liq[i] & ~np.isnan(t)
                ok[js] = False
                for j, v in zip(js, x):
                    if np.isnan(v):
                        continue
                    near = ok & (np.abs(adr[i] - adr[i, j]) <= 1)          # 하루에 비슷하게 출렁이는 종목끼리
                    A.append(v)
                    B.append(t[ok].mean())
                    S.append(t[near].mean() if near.sum() >= 5 else np.nan)
                    n += 1
            print("TAIL|" + json.dumps({"기간": tag, "+%": round(up * 100), "n": n, "정석": round(np.mean(A) * 100, 1), "같은날모두": round(np.nanmean(B) * 100, 1),
                                        "비슷하게출렁이는종목": round(np.nanmean(S) * 100, 1), "비교못함": int(np.isnan(S).sum())}, ensure_ascii=False))
        ii = [(i, j) for i, js in sig.items() if a <= str(days[i].date()) <= b for j in js]
        print("INFO|" + tag, "신호 있는 날", len({i for i, _ in ii}), "하루 신호 평균", round(len(ii) / max(1, len({i for i, _ in ii})), 1),
              "하루 출렁임 가운데 정석", round(float(np.nanmedian([adr[i, j] for i, j in ii])), 1), "모두", round(float(np.nanmedian([np.nanmedian(adr[i][liq[i]]) for i in {i for i, _ in ii}])), 1))


if __name__ == "__main__":
    main()
