"""시장 국면 = 오닐의 M. 지수 이평선 + 분포일 + 팔로스루데이(FTD) + 시장 폭(50일선 위 종목 비율)."""
from __future__ import annotations

import pandas as pd

from . import config as C
from .indicators import sma


def distribution_days(idx: pd.DataFrame) -> list[str]:
    chg = idx["close"].pct_change() * 100
    vol_up = idx["volume"] > idx["volume"].shift()
    d = idx[(chg <= C.DIST_DROP_PCT) & vol_up].index
    d = d[d >= idx.index[-C.DIST_WINDOW]]
    return [x.strftime("%Y-%m-%d") for x in d]


def follow_through(idx: pd.DataFrame) -> str | None:
    """최근 20봉 저점 이후 4~10번째 날 +1.7% 이상, 거래량 증가. 저점이 갱신되면 무효."""
    w = idx.iloc[-30:]
    low_i = int(w["low"].to_numpy().argmin())
    chg = w["close"].pct_change() * 100
    for k in range(4, 11):
        i = low_i + k
        if i >= len(w):
            break
        if chg.iloc[i] >= 1.7 and w["volume"].iloc[i] > w["volume"].iloc[i - 1]:
            return w.index[i].strftime("%Y-%m-%d")
    return None


def regime(idx: pd.DataFrame, breadth: float | None) -> dict:
    c = idx["close"]; ma20, ma50, ma200 = sma(c, 20), sma(c, 50), sma(c, 200)
    last = float(c.iloc[-1])
    dist = distribution_days(idx)
    ftd = follow_through(idx)
    ma50_up = ma50.iloc[-1] > ma50.iloc[-21]
    reasons = []
    if last > ma50.iloc[-1] and ma50_up and len(dist) <= 4 and (breadth is None or breadth >= 50):
        state = "공격"
        reasons.append("지수가 상승하는 50일선 위")
    elif (last < ma50.iloc[-1] and not ma50_up) or len(dist) >= 6 or (breadth is not None and breadth < 25):
        state = "방어"
        if last < ma50.iloc[-1] and not ma50_up:
            reasons.append("지수가 하락하는 50일선 아래")
        if len(dist) >= 6:
            reasons.append(f"분포일 {len(dist)}일")
        if breadth is not None and breadth < 25:
            reasons.append(f"50일선 위 종목 {breadth:.0f}%")
        if ftd and last > ma20.iloc[-1]:   # FTD가 나왔고 20일선을 되찾았으면 한 단계 완화
            state = "주의"
            reasons.append(f"{ftd} 팔로스루데이 후 20일선 회복")
    else:
        state = "주의"
        reasons.append("추세 혼조")
    size = C.REGIME_SIZE[state]
    below200 = bool(last < ma200.iloc[-1])
    if below200 and size > 0:
        size *= C.BEAR_SIZE_MULT
        reasons.append(f"지수 200일선 아래 → 신규 비중 ×{C.BEAR_SIZE_MULT:g} (현금 비중 확대)")
    return {"state": state, "size": size, "below200": below200, "close": round(last, 2),
            "ma20": round(float(ma20.iloc[-1]), 2), "ma50": round(float(ma50.iloc[-1]), 2),
            "ma200": round(float(ma200.iloc[-1]), 2), "ma50_rising": bool(ma50_up),
            "distribution_days": dist, "ftd": ftd, "breadth_pct": breadth, "reasons": reasons}
