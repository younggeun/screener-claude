"""흐름 (사이트 이름): 한번 크게 올랐고 아직 버티고 있는 종목 전부. 오늘 픽·관심·점수와 무관하고, 매수 신호가 아니다.

테마·업종이 유망한지는 사용자가 보고 고른다. 여기서는 빠뜨리지 않게 뽑고, 뚫을 자리와 지지 자리만 표시한다.
강한 종목: 다음 순위(RS·추세 템플릿)인데 흐름에는 안 걸린 종목. 둘을 합쳐 크게 간 종목의 약 47% 를 가기 전에 올린다 (research/list-catch-2026-12).
목록에 있다고 더 잘 오르는 것은 거의 아니다.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as sw

from . import config as C

RUN_UP, RUN_DAYS, RUN_VOL = .30, 40, 0.        # 40일 안에 30% 넘게 오름. 거래량 배수(앞 50일 대비)는 안 봄: 조용히 오르는 종목이 빠져서 1.5배 조건을 없앰
BACK, FAR, LOOK = .60, .15, 60                 # 오른 폭의 60% 넘게 토하면 뺌 · 60일 고점에서 15% 안
NEAR, SUP_FAR = .05, .15                       # 뚫기 직전 · 이보다 먼 지지는 '가까운 지지 없음'
THIN = 15e8                                    # 거래 적은 종목: 흐름 모양은 맞는데 20일 평균 거래대금이 기준에 모자란 것, 이 값까지
YEAR, SAME = 250, .02                          # 1년 최고가 표시. 뚫을 자리와 2% 안이면 같은 자리로 봄
SW, BARS, MIN = 5, 90, 260
YOUNG = 5                                      # 260봉이 안 되는 종목(새로 상장 등)도 같은 규칙으로, 있는 날만큼만 본다. 이보다 짧으면 안 봄
ST = ("오늘 돌파", "뚫기 직전", "지지 중", "뚫었다 밀림")


def flags(h: np.ndarray, lo: np.ndarray, c: np.ndarray, v: np.ndarray, last: int | None = None) -> pd.DataFrame:
    """날마다: on(목록에 오름), p(최근 60일 고점 위치), a(오르기 시작한 저점 위치). 그날까지의 값만 씀. last: 마지막 며칠만."""
    n = len(c)
    r = pd.DataFrame({"on": False, "p": -1, "a": -1}, index=range(n))
    if n < YOUNG:
        return r
    if n < MIN:                                    # 앞에 빈 날을 채워 같은 식으로 계산: 빈 날은 고점·저점이 될 수 없음
        k = LOOK + RUN_DAYS + 50
        x = _flags(*(np.r_[np.full(k, z), q] for q, z in ((h, -np.inf), (lo, np.inf), (c, np.inf), (v, 0.))),
                   np.arange(k + max(YOUNG - 1, n - (last or n)), k + n), pd.Series(c).rolling(50, min_periods=1).mean().to_numpy(), k)
        x.index -= k
        r.loc[x.index, ["on", "p", "a"]] = x
        return r
    i = np.arange(max(LOOK + RUN_DAYS + 50, n - (last or n)), n)
    x = _flags(h, lo, c, v, i, pd.Series(c).rolling(50).mean().to_numpy())
    r.loc[i, "on"], r.loc[i, "p"], r.loc[i, "a"] = x["on"], x["p"], x["a"]
    return r


def _flags(h, lo, c, v, i, m50, k=0) -> pd.DataFrame:
    """i 날들의 판정. k: 앞에 채운 빈 날 수 (p·a 는 뺀 자리로 돌려줌)."""
    p = i - LOOK + 1 + sw(h, LOOK)[i - LOOK + 1].argmax(1)
    a = p - RUN_DAYS + sw(lo, RUN_DAYS)[p - RUN_DAYS].argmin(1)
    cs = np.r_[0, np.cumsum(v)]
    run_v, old_v = (cs[p + 1] - cs[a]) / (p + 1 - a), (cs[a] - cs[a - 50]) / 50
    low = np.where(np.arange(LOOK) >= (p - (i - LOOK + 1))[:, None], sw(c, LOOK)[i - LOOK + 1], np.inf).min(1)   # 고점 뒤 가장 낮은 종가
    on = ((h[p] / lo[a] - 1 >= RUN_UP) & (run_v >= RUN_VOL * old_v) & (h[p] - low <= BACK * (h[p] - lo[a]))
          & (c[i] >= h[p] * (1 - FAR)) & (c[i] > m50[i - k]))
    return pd.DataFrame({"on": on, "p": p - k, "a": a - k}, index=i)


def swings(h: np.ndarray) -> np.ndarray:
    """앞뒤 5일보다 높은 고점의 위치."""
    return np.flatnonzero(sw(h, 2 * SW + 1).argmax(1) == SW) + SW


def shelf(tp: np.ndarray, v: np.ndarray, lo: float, hi: float) -> float | None:
    """lo~hi 사이에서 거래가 가장 많이 쌓인 가격 (2% 칸)."""
    m = (tp >= lo) & (tp <= hi)
    if m.sum() < 10:
        return None
    s = np.bincount(np.floor(np.log(tp[m] / lo) / .02).astype(int), v[m])
    return float(lo * np.exp((s.argmax() + .5) * .02)) if s.max() >= 2 * s[s > 0].mean() else None


def support(h: np.ndarray, lo: np.ndarray, c: np.ndarray, v: np.ndarray, p: int, a: int) -> tuple[float, str] | None:
    """지금 값 아래에서 가장 가까운 이전 고점·매물대 (고점 뒤 종가로 깨지지 않은 것만), 없으면 50일선. 15% 넘게 멀면 없음."""
    n = len(c)
    lo_, hi_ = lo[a] * 1.03, h[p] * .97
    x = [(float(h[k]), "이전 고점") for k in (swings(h) if n > 2 * SW else ()) if n - 250 <= k <= p - 10 and lo_ <= h[k] <= hi_]
    y = max(n - 250, 0)
    z = shelf((h + lo + c)[y:p] / 3, v[y:p], lo_, hi_)
    x += [(z, "매물대")] if z else []
    x = [q for q in x if q[0] <= c[-1] and c[p:].min() >= q[0] * .98] or [(float(c[-50:].mean()), "50일선" if n >= 50 else "평균 종가")]
    s = max(x)
    return s if c[-1] / s[0] - 1 <= SUP_FAR else None


def wall(h: np.ndarray, top: float, close: float) -> float | None:
    """뚫을 자리(60일 고점)보다 위에 남은 1년 최고가. 거의 같은 자리거나 이미 종가로 넘었으면 없음."""
    y = float(h[-YEAR:-1].max())
    return y if y > top * (1 + SAME) and y > close else None


def build(live: dict, meta: dict, date: str, gname: dict, near: list[str] = (), ipo: set[str] = frozenset()) -> tuple[list[dict], list[dict], list[dict], dict]:
    """(흐름, 강한 종목 = near 중 흐름에 없는 것을 받은 순서대로, 거래 적은 종목 = 대금 큰 순, 작은 차트용 90일 봉)."""
    rows, more, thin, bars = [], {}, [], {}
    for k, d in live.items():
        d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)]
        if len(d) < YOUNG or d.index[-1] != pd.Timestamp(date):
            continue
        h, lo, c, v = (d[z].to_numpy(float) for z in ("high", "low", "close", "volume"))
        val, floor = c * v, C.LIQ_KOSPI if meta[k]["market"] == "KOSPI" else C.LIQ_KOSDAQ
        vm = val[-20:].mean()
        if vm < min(THIN, floor) and k not in near:
            continue
        r = flags(h, lo, c, v, 2)
        on = r["on"].to_numpy(bool)
        flow = bool(on[-1]) and vm >= floor
        if not on[-1] and k not in near:
            continue
        top = float(h[-LOOK - 1:-1].max())                      # 어제까지의 고점
        st = ST[0] if c[-1] > top else ST[3] if h[-1] > top else ST[1] if c[-1] >= top * (1 - NEAR) else ST[2]
        s = None if st == ST[0] else support(h, lo, c, v, int(r["p"].iloc[-1]), int(r["a"].iloc[-1]))
        w = wall(h, top, c[-1])
        s = s if s and s[0] <= c[-1] else None                  # 강한 종목은 50일선 아래일 수도 있음
        x = {"code": k, "name": meta[k]["name"], "market": meta[k]["market"], "st": st, "top": round(top), "wall": round(w) if w else None,
                     "sup": round(s[0]) if s else None, "why": s[1] if s else "", "close": round(float(c[-1])),
                     "change_pct": round((c[-1] / c[-2] - 1) * 100, 1), "value_eok": round(vm / 1e8), "mcap_eok": meta[k].get("mcap_eok"),
                     "group": gname.get(k, ""), "new": bool(not on[-2] or val[-21:-1].mean() < floor)}
        if len(d) < MIN and k in ipo:
            x["ipo"] = True                                    # 사이트의 신규상장 표시
        if flow:
            rows.append(x)
        elif k in near:
            more[k] = x | {"new": False}
        else:
            thin.append(x | {"new": False})
        bars[k] = d[["open", "high", "low", "close"]].iloc[-BARS:].round().astype(int).to_numpy().tolist()
    return sorted(rows, key=lambda x: (ST.index(x["st"]), -x["value_eok"])), [more[k] for k in near if k in more], sorted(thin, key=lambda x: -x["value_eok"]), bars


def write(out: Path, date: str, bars: dict) -> None:
    """가장 최근 하루치만 덮어씀."""
    (out / "snap").mkdir(parents=True, exist_ok=True)
    (out / "snap" / "wide.json").write_text(json.dumps({"date": date, "b": bars}, separators=(",", ":")))
