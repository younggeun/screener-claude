"""지표 계산. 모두 일봉 DataFrame(open, high, low, close, volume) 하나를 받는다."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n).mean()


def swing_lows(low, k: int = 5) -> list[tuple[int, float, int]]:
    """스윙 저점: 좌우 k봉 중 가장 낮은 저점. (위치, 값, 확정 위치 = 위치 + k). 확정 전에는 쓰지 않는다."""
    a = np.asarray(low, float)
    out = []
    for j in range(k, len(a) - k):
        if a[j] == a[j - k:j + k + 1].min():
            out.append((j, float(a[j]), j + k))
    return out


def choch_level(low, upto: int, k: int = 5) -> float | None:
    """upto 위치까지 확정된 마지막 스윙 저점 (CHoCH 기준선: 종가가 이 아래면 상승 구조가 깨짐)."""
    ref = None
    for _, v, cf in swing_lows(low, k):
        if cf <= upto:
            ref = v
    return ref


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n).mean()


def adr_pct(df: pd.DataFrame, n: int) -> float:
    """평균 일중 변동폭 % (프로토콜 3번)."""
    return float(((df["high"] / df["low"] - 1) * 100).iloc[-n:].mean())


def weighted_return(close: pd.Series) -> float | None:
    """IBD식 가중 수익률: 최근 3개월 40% + 6·9·12개월 각 20%."""
    total = 0.0
    for n, w in config.RS_WEIGHTS:
        if len(close) <= n:
            return None
        total += w * (close.iloc[-1] / close.iloc[-1 - n] - 1)
    return total


def zigzag(df: pd.DataFrame, pct: float) -> list[tuple[int, str, float]]:
    """(위치, 'H'|'L', 가격) 스윙 목록. 반전폭이 pct% 이상일 때만 새 스윙으로 인정.

    마지막 항목은 아직 진행 중인 극점이다 (확정 전).
    """
    hi, lo = df["high"].to_numpy(), df["low"].to_numpy()
    if len(hi) < 2:
        return []
    up, dn = 1 + pct / 100, 1 - pct / 100
    pts: list[tuple[int, str, float]] = []
    trend = None
    hi_i, hi_p, lo_i, lo_p = 0, hi[0], 0, lo[0]
    ext_i, ext_p = 0, hi[0]
    for i in range(1, len(hi)):
        if trend is None:
            if hi[i] > hi_p:
                hi_i, hi_p = i, hi[i]
            if lo[i] < lo_p:
                lo_i, lo_p = i, lo[i]
            if hi_p >= lo_p * up and hi_i > lo_i:
                pts.append((lo_i, "L", lo_p)); trend, ext_i, ext_p = "up", hi_i, hi_p
            elif lo_p <= hi_p * dn and lo_i > hi_i:
                pts.append((hi_i, "H", hi_p)); trend, ext_i, ext_p = "down", lo_i, lo_p
        elif trend == "up":
            if hi[i] >= ext_p:
                ext_i, ext_p = i, hi[i]
            elif lo[i] <= ext_p * dn:
                pts.append((ext_i, "H", ext_p)); trend, ext_i, ext_p = "down", i, lo[i]
        else:
            if lo[i] <= ext_p:
                ext_i, ext_p = i, lo[i]
            elif hi[i] >= ext_p * up:
                pts.append((ext_i, "L", ext_p)); trend, ext_i, ext_p = "up", i, hi[i]
    if trend:
        pts.append((ext_i, "H" if trend == "up" else "L", float(ext_p)))
    return pts


def vcp(df: pd.DataFrame) -> dict:
    """베이스 안의 수축(스윙 고점 → 다음 스윙 저점) 깊이를 순서대로 잰다.

    df는 '어제까지' 일봉을 넘긴다. 오늘 종가가 이 피벗을 넘는지로 돌파를 판정하기 위해서다.
    베이스 시작 = 최근 BASE_LOOKBACK 봉에서 최고 스윙 고점의 97% 이상인 첫 고점.
    피벗 = 마지막 수축의 고점, 구조적 손절 기준 = 마지막 수축의 저점.
    """
    win = df.iloc[-config.BASE_LOOKBACK:]
    pts = zigzag(win, config.ZIGZAG_PCT)
    res = {"valid": False, "contractions": [], "pivot": None, "last_low": None, "base_days": 0}
    highs = [p for p in pts if p[1] == "H"]
    if not highs:
        return res
    # 베이스 시작 = 최고 스윙 고점의 97% 이상인 첫 고점 (고점이 비슷하게 반복되는 VCP를 한 베이스로 묶기)
    top = max(p[2] for p in highs)
    start = next(p for p in highs if p[2] >= top * 0.97)
    seq = [p for p in pts if p[0] >= start[0]]
    depths, pivot, last_low = [], None, None
    for a, b in zip(seq, seq[1:]):
        if a[1] == "H" and b[1] == "L":
            depths.append(round((1 - b[2] / a[2]) * 100, 2))
            pivot, last_low = float(a[2]), float(b[2])
    res.update(contractions=depths, pivot=pivot, last_low=last_low, base_days=len(win) - start[0])
    if len(depths) >= 2 and depths[0] <= config.MAX_FIRST_DEPTH and depths[-1] <= config.MAX_LAST_DEPTH:
        res["valid"] = all(d2 <= d1 * config.CONTRACTION_TOL for d1, d2 in zip(depths, depths[1:]))
    return res


def clv(row: pd.Series) -> float:
    rng = row["high"] - row["low"]
    return float((row["close"] - row["low"]) / rng) if rng > 0 else 0.5


def safe(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if np.isnan(x) or np.isinf(x) else round(x, 4)
