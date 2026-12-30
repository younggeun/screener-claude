"""돌파 청산 규칙 비교. 같은 진입(다음 날 시가)·같은 처음 손절로 파는 방법만 바꿔 잰다.

본 규칙 main (2026-12-22 사용자와 확정, 숫자는 측정 전에 고정)
  1. 진입: 신호 다음 거래일 시가. 시가가 손절가 이하면 진입 취소.
  2. 처음 손절: 구조 손절 × 0.995, 진입가 대비 최대 −8%. 1R = 진입가 − 손절가.
     장중 저가가 닿으면 손절. 손절가 아래로 갭하락하면 그날 시가.
  3. +1.5R 에 처음 닿으면 절반을 +1.5R 에 (그 위로 갭상승이면 시가) 팔고, 나머지 손절을 본전으로.
  4. 나머지 절반: 매일 마지막으로 확정된 스윙 저점(좌우 5봉)을 기준선으로 (본전 아래로는 안 내림).
     종가가 기준선 아래면 다음 날 시가.
  5. 최대 60거래일: 60일째 종가에 남은 것 전부.
  같은 날: 손절 터치 → +1.5R 터치 → (절반 판 날 저가가 본전 이하면 나머지도 본전) → 종가 조건.
  비용: 왕복 0.20%, 세금만 (나눠 팔아도 같은 비율).

비교용 (참고): ma = 4번을 종가 10일선(ADR20 ≥ 5%)/20일선 이탈로 · choch = 절반 익절 없이 손절 또는 스윙 저점 이탈
· card = 손절 또는 종가 10일선 이탈 (지금 카드) · fix2r = 손절 또는 +2R, 20일째 종가 · time = main + 10거래일 안에 +1R 못 가면 정리
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from . import config as C
from .costfix import COST
from .indicators import sma, swing_lows

MAX_HOLD = 60
HALF_R = 1.5
SWING_K = 5
RULES = ("main", "ma", "choch", "card", "fix2r", "time")
COLS = ["date", "code", "setup", "entry", "risk_pct"] + [f"{r}_{x}" for r in RULES for x in ("pnl", "R", "hold", "why")]


class Prep:
    """종목 하나의 배열 (한 번만 계산)."""

    def __init__(self, df: pd.DataFrame):
        self.idx = df.index
        self.o = df["open"].to_numpy(float); self.h = df["high"].to_numpy(float)
        self.l = df["low"].to_numpy(float); self.c = df["close"].to_numpy(float)
        self.ma10 = sma(df["close"], 10).to_numpy(float); self.ma20 = sma(df["close"], 20).to_numpy(float)
        self.adr20 = ((df["high"] / df["low"] - 1) * 100).rolling(20).mean().to_numpy(float)
        sw = np.full(len(df), np.nan)
        cur = np.nan
        conf = {cf: v for _, v, cf in swing_lows(self.l, SWING_K)}   # 확정된 날 → 저점 값
        for k in range(len(df)):
            if k in conf:
                cur = conf[k]
            sw[k] = cur
        self.sw = sw                                                    # k일까지 확정된 마지막 스윙 저점


def _sim(P: Prep, i: int, stop0: float, rule: str) -> tuple[float, int, str] | None:
    """반환: (진입가 대비 수익률 % 비용 전, 보유일, 이유). 아직 결과가 안 났으면 None."""
    n = len(P.c)
    e = P.o[i + 1]
    risk = e - stop0
    stop = stop0
    half, parts = False, []                 # parts: (비중, 가격)
    tgt_half, tgt2 = e + HALF_R * risk, e + 2 * risk
    reached1r = False
    pending = None                          # 다음 날 시가에 팔 이유
    last = i + MAX_HOLD if rule != "fix2r" else i + 20
    for k in range(i + 1, min(last, n - 1) + 1):
        o, h, lo, c = P.o[k], P.h[k], P.l[k], P.c[k]
        rest = 0.5 if half else 1.0
        if pending:
            parts.append((rest, o))
            return _done(parts, e, k - i, pending)
        if lo <= stop:
            parts.append((rest, min(stop, o) if k > i + 1 else stop))
            return _done(parts, e, k - i, "본전" if half and stop >= e else "손절")
        if h >= e + risk:
            reached1r = True
        if rule == "fix2r" and h >= tgt2:
            parts.append((1.0, max(tgt2, o)))
            return _done(parts, e, k - i, "2R")
        if rule in ("main", "ma", "time") and not half and h >= tgt_half:
            parts.append((0.5, max(tgt_half, o)))
            half, stop = True, max(stop, e)
            if lo <= stop:                                     # 같은 날 본전까지 밀림 (보수적으로)
                parts.append((0.5, stop))
                return _done(parts, e, k - i, "본전")
        # 종가 조건 → 다음 날 시가
        if rule in ("main", "time") and half:
            lvl = max(e, P.sw[k]) if not np.isnan(P.sw[k]) else e
            if c < lvl:
                pending = "저점 이탈"
        elif rule == "ma" and half:
            m = P.ma10[k] if (P.adr20[i] or 0) >= 5 else P.ma20[k]
            if c < m:
                pending = "추세선 이탈"
        elif rule == "choch" and not np.isnan(P.sw[k]) and c < P.sw[k]:
            pending = "저점 이탈"
        elif rule == "card" and c < P.ma10[k]:
            pending = "10일선 이탈"
        if rule == "time" and not half and not reached1r and k - i >= 10:
            pending = pending or "시간"
        if k == last:
            parts.append((0.5 if half else 1.0, c))
            return _done(parts, e, k - i, "기간")
        if pending and k + 1 > n - 1:
            return None
    return None                                                 # 데이터가 아직 모자람


def _done(parts, e, hold, why):
    ret = sum(w * (p / e - 1) * 100 for w, p in parts)
    return ret, hold, why


def simulate(P: Prep, i: int, struct: float) -> dict | None:
    """i: 신호일 위치. struct: 구조 손절. 모든 규칙 결과가 다 나왔을 때만 dict."""
    if i + 1 >= len(P.c):
        return None
    e = P.o[i + 1]
    stop0 = max(struct * 0.995, e * (1 - C.MAX_STOP_PCT / 100))
    if e <= stop0:
        return {"cancel": True, "entry": e}
    rp = (e - stop0) / e * 100
    out = {"cancel": False, "entry": e, "risk_pct": rp}
    for r in RULES:
        x = _sim(P, i, stop0, r)
        if x is None:
            return None
        ret, hold, why = x
        pnl = ret - COST
        out[r] = (pnl, pnl / rp, hold, why)
    return out


def row(date: str, code: str, setup: str, res: dict) -> list:
    if res.get("cancel"):
        return [date, code, setup, round(res["entry"]), ""] + [""] * (len(COLS) - 5)
    r = [date, code, setup, round(res["entry"]), round(res["risk_pct"], 2)]
    for k in RULES:
        pnl, R, hold, why = res[k]
        r += [round(pnl, 2), round(R, 3), hold, why]
    return r


def pending_exits(base: Path):
    """날짜별 기존 결과와 아직 결과가 없는 신호를 돌려준다."""
    from .breakouts import read

    for fp in sorted((base / "bf").glob("*.csv.gz")):
        op = base / "bx" / fp.name
        saved = read(op) if op.exists() else []
        completed = {(r["code"], r["setup"]) for r in saved}
        pending = [r for r in read(fp) if r["stop"] and (r["code"], r["setup"]) not in completed]
        if pending:
            yield fp.name[:10], [[r[c] for c in COLS] for r in saved], pending


def write_exits(base: Path, date: str, rows: list) -> None:
    from .breakouts import write

    dest = base / "bx" / f"{date}.csv.gz"
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as temp:
        staged = Path(temp) / dest.name
        write(staged, COLS, sorted(rows, key=lambda r: (r[1], r[2])))
        staged.replace(dest)


def exits_for(base: Path, live: dict) -> list[str]:
    """누락된 신호까지 모두 계산된 날짜의 청산 장부를 저장한다."""
    done = []
    preps: dict = {}
    for d, rows, pending in pending_exits(base):
        ts = pd.Timestamp(d)
        for r in pending:
            df = live.get(r["code"])
            if df is None or ts not in df.index:
                break
            P = preps.get(r["code"]) or preps.setdefault(r["code"], Prep(df))
            res = simulate(P, df.index.get_loc(ts), float(r["stop"]))
            if res is None:
                break
            rows.append(row(d, r["code"], r["setup"], res))
        else:
            write_exits(base, d, rows)
            done.append(d)
    return done
