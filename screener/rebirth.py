"""Re-birth (흐름 탭의 참고 칸): 크게 무너졌던 종목이 거래가 터지며 살아나, 안 무너지고 버티다 다시 넘은 것.

**시험 36 에서 떨어졌다** (research/rebirth-2027-01: 두 달 반 뒤 평균이 지수보다 낮고 절반 가까이가 크게 빠짐). 사용자가 보고 고르는 재료일 뿐이고
오늘 픽·흐름·승률과 무관하다. 모양의 정의는 시험과 같은 코드(events)를 쓴다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .wide import BARS

YEAR, SKIP, DROP, FLOOR, WORSE = 250, 20, .50, 60, .15      # 1년 고점(최근 20일 뺌) · 반토막 · 최근 60일에 그 전 저점보다 15% 넘게 더 안 빠짐
JUMP, VOLX, AVG, DAY = .05, 2., 5e8, 50e8                   # 터진 날: +5%, 거래량 2배, 앞 20일 평균 거래대금 5억, 그날 50억
LIFE, HELD, REST = 60, 10, 5                                # 한 번 터진 것을 60일까지 봄 · 버팀 = 10일째 · 다시 감 = 5일 넘게 쉰 뒤
STAGE = ("터짐", "버팀", "다시 감")
SHOW, OLD, NEAR = 20, 160, 5                                # 다시 넘은 지 20거래일까지 보여 줌 · 봉이 이보다 적으면 안 봄 · 같은 업종은 5거래일 안에 터진 것


def fell(h, lo, i: int) -> tuple[float, float]:
    """i 날까지 본 (1년 고점, 그 뒤 저점)."""
    s = max(i - YEAR + 1, 0)
    p = s + int(h[s:i + 1 - SKIP].argmax())
    return float(h[p]), float(lo[p:i + 1].min())


def events(h, lo, c, v, on, start: int = YEAR + FLOOR) -> list[tuple[int, str, float, float, float]]:
    """(신호 날, 단계, 빠졌던 폭, 저점에서 오른 폭, 1년 고점). start: 터진 날을 찾기 시작할 위치. 그날까지의 값만 쓴다. on: 흐름 규칙에 맞은 날."""
    n, out, tv = len(c), [], c * v
    av, at = (pd.Series(x).rolling(20).mean().shift(1).to_numpy() for x in (v, tv))
    burst = np.r_[False, c[1:] >= c[:-1] * (1 + JUMP)] & (v >= VOLX * av) & (at >= AVG) & (tv >= DAY)
    t = None
    for i in range(start, n):
        if t is not None and (c[i] < lo[t] or i - t > LIFE):
            t = None
        w = fell(h, lo, i)
        rec = lambda g: out.append((i, g, 1 - w[1] / w[0], c[i] / w[1] - 1, w[0]))  # noqa: E731, B023
        if t is None:
            if not burst[i] or 1 - w[1] / w[0] < DROP:
                continue
            old = lo[max(i - YEAR + 1, 0):i - FLOOR + 1].min()
            if lo[i - FLOOR + 1:i + 1].min() < old * (1 - WORSE):
                continue
            t, top, at_, again, flow = i, c[i], i, False, False
            rec(STAGE[0])
        else:
            if i - t == HELD:
                rec(STAGE[1])
            if c[i] > top:
                if i - at_ >= REST and not again:
                    again = True
                    rec(STAGE[2])
                top, at_ = c[i], i
        if on[i] and not flow:
            flow = True
            rec("흐름")
    return out


def build(live: dict, meta: dict, date: str, gname: dict) -> tuple[list[dict], dict]:
    """(다시 넘은 지 20거래일 안이고 아직 안 깨진 종목 = 새것부터, 작은 차트용 봉)."""
    rows, bars, bursts = [], {}, {}
    days = pd.Index(sorted({t for d in live.values() for t in d.index[-SHOW - NEAR - 5:]}))
    for k, d in live.items():
        d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)]
        if len(d) < OLD or d.index[-1] != pd.Timestamp(date):
            continue
        h, lo, c, v = (d[z].to_numpy(float) for z in ("high", "low", "close", "volume"))
        n = len(c)
        ev = events(h, lo, c, v, np.zeros(n, bool), max(n - SHOW - LIFE, FLOOR + SKIP))
        for e in ev:
            if e[1] == STAGE[0]:
                bursts.setdefault(gname.get(k, ""), []).append((d.index[e[0]], k))
        t = max((e[0] for e in ev if e[1] == STAGE[0]), default=None)
        again = [e for e in ev if e[1] == STAGE[2] and t is not None and e[0] > t]
        if not again or again[-1][0] < n - SHOW or again[-1][3] < .2 or n - 1 - t > LIFE or c[t:].min() < lo[t]:
            continue
        i, peak = again[-1][0], again[-1][4]
        low = float(lo[n - 1 - int((h[::-1] == peak).argmax()):].min())
        rows.append({"code": k, "name": meta[k]["name"], "market": meta[k]["market"], "close": round(float(c[-1])), "change_pct": round((c[-1] / c[-2] - 1) * 100, 1),
                     "value_eok": round((c * v)[-20:].mean() / 1e8), "mcap_eok": meta[k].get("mcap_eok"), "group": gname.get(k, ""),
                     "burst": f"{d.index[t]:%Y-%m-%d}", "again": f"{d.index[i]:%Y-%m-%d}", "new": i == n - 1, "peak": round(peak), "low": round(low), "cut": round(float(lo[t])),
                     "top": round(float(h[t:].max()))})
        bars[k] = d[["open", "high", "low", "close"]].iloc[-BARS:].round().astype(int).to_numpy().tolist()
    for x in rows:                                             # 다시 넘은 날까지 5거래일 안에 같은 업종에서 터진 다른 종목
        a = days.searchsorted(pd.Timestamp(x["again"]))
        since = days[max(a - NEAR + 1, 0)]
        x["mates"] = len({q for t, q in bursts.get(x["group"], []) if since <= t <= pd.Timestamp(x["again"]) and q != x["code"]}) if x["group"] else 0
    return sorted(sorted(rows, key=lambda x: -x["value_eok"]), key=lambda x: x["again"], reverse=True), bars
