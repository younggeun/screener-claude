"""야간 스캔 진입점.  python -m screener.scan --out site --cache cache/ohlcv-krx.pkl.gz

결과는 작게 만든다 (하루 JSON 수십 KB). 전 종목 원본은 저장하지 않는다.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from . import config as C
from . import breakouts, closecheck, data, day, evidence, fundamentals, health, patterns, regular
from .indicators import atr, choch_level, adr_pct, safe, sma, weighted_return
from .regime import regime

try:                                   # 한투 업종 강도 (키가 없으면 None → 업종 점수 0)
    from kis import sectors
except ImportError:  # pragma: no cover
    sectors = None


def sector_context(codes: list[str], cache: Path) -> dict | None:
    if sectors is None:
        return None
    try:
        return sectors.scan_context(codes, cache)
    except Exception as e:  # noqa: BLE001  업종 실패가 스캔을 막지 않게
        print(f"[sectors] 실패 → 업종 점수 생략 ({type(e).__name__}: {e})")
        return None

KST = timezone(timedelta(hours=9))


def pct_rank(s: pd.Series) -> pd.Series:
    """1~99 백분위 (IBD RS Rating 방식)."""
    return (s.rank(pct=True) * 98 + 1).round().astype(int)


def stop_math(setup: dict, close: float) -> tuple[float, float, float]:
    """(진입가, 손절가, 손절폭 %). 대기는 피벗 +0.5%에서 사는 것으로 보므로 손절폭도 그 진입가 기준이다.
    걸러진 이유에 적는 손절폭도 이 값을 쓴다 (예전엔 종가 기준으로 따로 계산해 '4.0% (3~8% 밖)'처럼 어긋나 보였음)."""
    entry = setup["pivot"] * (1 + C.BREAKOUT_BUFFER) if setup["kind"] == "대기" else close
    stop = setup["stop"] * 0.995            # 구조적 손절 살짝 아래
    if setup.get("cap_stop"):               # EP처럼 구조 손절이 원래 넓은 셋업은 기본 손절 -8% 적용
        stop = max(stop, entry * (1 - C.MAX_STOP_PCT / 100))
    return entry, stop, (1 - stop / entry) * 100


def stop_reason(setups: list[dict], close: float) -> str:
    """손절폭으로 걸렸을 때 이유 한 줄: 셋업별로 실제 검사에 쓴 손절폭 (범위에 가장 가까운 것), 대기면 진입가 기준이라고 밝힌다."""
    xs = [(stop_math(x, close)[2], x) for x in setups if x.get("stop") and x.get("pivot") is not None]
    if not xs:
        return f"손절폭 ({C.MIN_STOP_PCT:g}~{C.MAX_STOP_PCT:g}% 밖)"
    gap = lambda q: C.MIN_STOP_PCT - q if q < C.MIN_STOP_PCT else q - C.MAX_STOP_PCT  # noqa: E731
    sp, x = min(xs, key=lambda t: gap(t[0]))
    base = f" · 진입가 {stop_math(x, close)[0]:,.0f} 기준" if x["kind"] == "대기" else ""
    return f"손절폭 {sp:.1f}% ({C.MIN_STOP_PCT:g}~{C.MAX_STOP_PCT:g}% 밖{base})"


def risk_plan(setup: dict, close: float, size: float, min_stop: float = C.MIN_STOP_PCT) -> dict | None:
    entry, stop, stop_pct = stop_math(setup, close)
    if stop_pct < min_stop or stop_pct > C.MAX_STOP_PCT:
        return None                         # 손절폭 3% 미만(흔들림에 잘림)·8% 초과(손익비 불리)는 뺀다
    r = entry - stop
    return {"entry": round(entry), "stop": round(stop), "stop_pct": round(stop_pct, 2),
            "target_2r": round(entry + 2 * r), "target_3r": round(entry + 3 * r),
            "position_pct": round(C.ALLOCATION * size * 100, 1),
            "account_risk_pct": round(C.ALLOCATION * size * stop_pct, 2), "stop_basis": "구조"}


def atr_eligible(rs: int | None, tt: list[bool], leader: bool) -> bool:
    """주도주 ATR 손절 대상: 주도주 + RS ≥ 90 + 트렌드 템플릿 8/8."""
    return bool(leader and rs is not None and rs >= C.ATR_STOP_RS and sum(tt) >= C.ATR_STOP_TT)


def atr_plan(setup: dict, df: pd.DataFrame, size: float) -> dict | None:
    """돌파 당일, 구조 손절이 8%를 넘을 때 1.5 ATR 손절로 다시 계산 (1.3.2). 3~8% 안이면 계획, 아니면 None."""
    if setup["kind"] != "돌파" or setup.get("cap_stop") or not setup.get("stop"):
        return None
    close = float(df["close"].iloc[-1])
    entry, _, struct_pct = stop_math(setup, close)
    if struct_pct <= C.MAX_STOP_PCT:
        return None
    n = safe(atr(df, C.ATR_STOP_DAYS).iloc[-1])
    if not n:
        return None
    stop = entry - C.ATR_STOP_N * n
    stop_pct = (1 - stop / entry) * 100
    if not C.MIN_STOP_PCT <= stop_pct <= C.MAX_STOP_PCT:
        return None
    r = entry - stop
    return {"entry": round(entry), "stop": round(stop), "stop_pct": round(stop_pct, 2),
            "target_2r": round(entry + 2 * r), "target_3r": round(entry + 3 * r),
            "position_pct": round(C.ALLOCATION * size * 100, 1),
            "account_risk_pct": round(C.ALLOCATION * size * stop_pct, 2),
            "stop_basis": f"{C.ATR_STOP_N:g} ATR", "atr": round(n), "struct_stop": round(setup["stop"] * 0.995),
            "struct_stop_pct": round(struct_pct, 2)}


WAIT_KIND = "눌림 대기"


def pullback_plan(setup: dict, close: float, size: float) -> dict | None:
    """손절폭만 8%를 넘은 돌파·눌림 셋업의 눌림 진입 구간 (1.3.1).

    손절가(구조 손절 살짝 아래)는 그대로 두고, 손절폭이 3~8% 안에 드는 진입가 범위를 구한다.
    위쪽 끝 = 손절폭 8%가 되는 가격, 아래쪽 끝 = 돌파 셋업은 돌파 기준선 −PULLBACK_PIVOT_TOL%(되시험 허용,
    그 아래 종가는 돌파 실패), 그 밖은 손절폭 3%.
    구간이 없거나 위쪽 끝이 종가에서 PULLBACK_ZONE_MAX% 넘게 아래면 None. 8% 상한 자체는 바꾸지 않는다."""
    if setup["kind"] not in ("돌파", "눌림") or setup.get("cap_stop") or not setup.get("stop"):
        return None
    _, stop, now = stop_math(setup, close)
    if now <= C.MAX_STOP_PCT:
        return None
    hi = math.floor(stop / (1 - C.MAX_STOP_PCT / 100))
    lo, floor = stop / (1 - C.MIN_STOP_PCT / 100), f"손절폭 {C.MIN_STOP_PCT:g}%"
    level = setup.get("floor_level") or (setup.get("pivot") if setup["kind"] == "돌파" else None)
    if level and level * (1 - C.PULLBACK_PIVOT_TOL / 100) > lo:
        lo, floor = level * (1 - C.PULLBACK_PIVOT_TOL / 100), f"돌파 기준선 {level:,.0f} −{C.PULLBACK_PIVOT_TOL:g}%"
    lo = math.ceil(lo)
    dist = (1 - hi / close) * 100
    if lo >= hi or dist > C.PULLBACK_ZONE_MAX:
        return None
    stop_pct = (1 - stop / hi) * 100
    r = hi - stop
    risk = {"entry": hi, "stop": round(stop), "stop_pct": round(stop_pct, 2),
            "target_2r": round(hi + 2 * r), "target_3r": round(hi + 3 * r),
            "position_pct": round(C.ALLOCATION * size * 100, 1),
            "account_risk_pct": round(C.ALLOCATION * size * stop_pct, 2), "stop_basis": "구조"}
    zone = {"low": lo, "high": hi, "floor": floor, "stop": round(stop), "stop_pct_now": round(now, 2),
            "dist_pct": round(-dist, 2), "setup": setup.get("origin", setup["setup"]), "method": setup["method"],
            "trigger": setup.get("trigger", setup["kind"]), "stop_struct": setup["stop"],
            "level": round(level) if level else None, "since": setup.get("since")}
    return {"risk": risk, "zone": zone}


def carry_setup(z: dict, df: pd.DataFrame) -> dict | None:
    """직전 스캔의 눌림 대기를 오늘 다시 본다 (PULLBACK_WAIT_DAYS 거래일까지).

    원래 셋업·구조 손절은 그대로, 진입은 오늘 종가(눌림). 종가가 구간 안이면 손절폭 3~8%라 보통 셋업처럼 점수를 받아
    픽·관심 후보가 되고, 아직 구간 위면 다시 눌림 대기. 그 사이 저가가 손절가에 닿았거나 종가가 구간 아래(돌파 실패)면 끝."""
    since = pd.Timestamp(z["since"])
    after = df[df.index > since]
    if after.empty or len(after) > C.PULLBACK_WAIT_DAYS:
        return None
    close = float(df["close"].iloc[-1])
    if float(after["low"].min()) <= z["stop_struct"] * 0.995 or close < z["low"]:
        return None
    inside = close <= z["high"]
    checks = [patterns.ck("눌림 대기 시작", f"{z['since']} · {z['setup']}", True),
              patterns.ck(f"종가가 눌림 구간 {z['low']:,}~{z['high']:,} 안", f"종가 {close:,.0f}", inside),
              patterns.ck("그 사이 손절가에 안 닿음", f"최저 {float(after['low'].min()):,.0f} / 손절 {z['stop']:,}", True)]
    return {"method": z["method"], "setup": f"눌림 진입 ({z['setup']})", "kind": "눌림", "pivot": close,
            "stop": z["stop_struct"], "floor_level": z.get("level"), "since": z["since"], "origin": z["setup"],
            "trigger": z.get("trigger"), "checks": checks, "detail": {"눌림 대기 시작": z["since"]}}


def score(s: dict) -> dict:
    """100점 (프로토콜 14번 중 데이터로 계산 가능한 부분). 미확인 항목은 중립값."""
    parts = {}
    parts["추세(트렌드 템플릿)"] = round(sum(s["tt"]) * 2.5, 1)                       # 20
    parts["RS"] = round(max(0, (s["rs"] - 50)) / 49 * 17 + (3 if s["rs_line_lead"] else 0), 1)  # 20
    parts["셋업"] = min(20, 12 + 4 * (len({x["method"] for x in s["setups"]}) - 1)
                       + (4 if any(x["kind"] == "돌파" for x in s["setups"]) else 0))       # 20
    vol = 0
    vol += 6 if s["adr_contracting"] else 0
    vol += 5 if s["vdu"] <= C.VDU_MAX else (2 if s["vdu"] <= 1 else 0)
    vol += 4 if s["updown_vol"] >= 1.2 else (2 if s["updown_vol"] >= 1 else 0)
    parts["거래량·변동성 수축"] = vol                                                     # 15
    f = s.get("fund", {})
    if f.get("eps_q_yoy") is None and f.get("eps_a_yoy") is None:
        parts["실적(C·A)"] = 5.0
    else:
        parts["실적(C·A)"] = (4 if (f.get("eps_q_yoy") or 0) >= C.CANSLIM_EPS_MIN else 0) \
            + (3 if (f.get("sales_q_yoy") or 0) >= C.CANSLIM_SALES_MIN else 0) \
            + (3 if (f.get("eps_a_yoy") or 0) >= C.CANSLIM_EPS_MIN else 0)                # 10
    inst = s.get("inst", {})
    if inst.get("inst_20d") is None:
        parts["수급(I)"] = 2.5
    else:
        parts["수급(I)"] = (3 if inst["inst_20d"] > 0 else 0) + (2 if inst["foreign_20d"] > 0 else 0)  # 5
    rp = s["risk"]
    parts["타점·손익비"] = round(max(0, 10 - rp["stop_pct"] * 1.0), 1)                    # 10 (손절폭 좁을수록)
    tier = (s.get("sector") or {}).get("tier")
    parts["업종(L)"] = C.SECTOR_PTS if tier == "주도" else -C.SECTOR_PTS if tier == "약세" else 0.0   # ±5
    total = round(min(100.0, max(0.0, sum(parts.values()))), 1)
    grade = next((g for th, g in C.GRADES if total >= th), "D")
    return {"total": total, "grade": grade, "parts": parts}


def analyse(code: str, meta: dict, df: pd.DataFrame, ctx: dict, strict: bool = True,
            pullback: bool = False) -> dict | None:
    """strict=False: 1.3 거르기(셋업 제외·52주 고점·과열·손절 3% 하한)를 끄고 1.1처럼 (연구 비교용).
    pullback=True (야간 스캔만): 손절폭만 8%를 넘어 걸린 종목을 '눌림 대기'로 돌려준다 (s['pullback'] 있음, 픽 아님).
    백테스트·연구는 기본값 False 라 예전과 같다."""
    c = df["close"]; v = df["volume"]
    vol50s = v.rolling(50).mean()
    vol50 = float(vol50s.iloc[-2])
    rs = ctx["rs"].get(code)
    tt = patterns.trend_template(df, rs)
    leader = code in ctx["leaders"]
    setups: list[dict] = []
    if sum(tt) >= 7:                                   # 미너비니: 트렌드 템플릿 7/8 이상
        x = patterns.minervini_vcp(df, vol50)
        if x: setups.append(x)
    if rs is not None and rs >= C.RS_MIN and c.iloc[-1] > sma(c, 50).iloc[-1]:   # 오닐: L + 상승 추세
        fns = (patterns.cup_with_handle, patterns.flat_base)
        if C.RESEARCH_SETUPS:                          # 연구용 (과거 측정할 때만)
            fns += (patterns.three_weeks_tight, patterns.double_bottom)
        for fn in fns:
            x = fn(df, vol50)
            if x: setups.append(x)
    setups += patterns.kullamagi(df, vol50s, leader)   # 쿨라메기: 주도 모멘텀주·EP
    idx_c = ctx["index"][meta["market"]]["close"].reindex(c.index).ffill()
    rl = c / idx_c; mrs = rl / sma(rl, 250) - 1          # 맨스필드 RS (52주 평균 대비)
    x = patterns.weinstein(df, float(v.iloc[-21:-1].mean()), safe(mrs.iloc[-1]), safe(mrs.iloc[-6]))
    if x: setups.append(x)
    x = patterns.turtle(df)
    if x: setups.append(x)
    z = (ctx.get("carry") or {}).get(code) if pullback else None
    if z and not any(x["method"] == z["method"] and x["kind"] != "대기" for x in setups):   # 오늘 같은 기법 새 신호가 있으면 그걸 씀
        x = carry_setup(z, df)
        if x: setups.append(x)
    # 1.3: 과거 검증에서 성적이 나빴던 셋업 제외
    base = lambda x: x["setup"].replace(" (EP 후)", "")  # noqa: E731
    raw, reasons = list(setups), []
    bos = breakouts.capture(raw)                        # 돌파 장부: 거르기 전 돌파 전부 (픽 여부와 무관)
    if bos:
        ctx.setdefault("bo", {})[code] = bos
    for x in raw:
        if base(x) in C.DROP_SETUPS:
            reasons.append(f"{base(x)} 제외")
        elif base(x) == "10일선 눌림" and sum(tt) < C.PULLBACK_TT_MIN:
            reasons.append(f"10일선 눌림: 추세 템플릿 {sum(tt)}/8 < {C.PULLBACK_TT_MIN}")
    if not strict:
        reasons = []
    else:
        setups = [x for x in setups if base(x) not in C.DROP_SETUPS
                  and not (base(x) == "10일선 눌림" and sum(tt) < C.PULLBACK_TT_MIN)]
    hi252 = float(df["high"].iloc[-252:].max())
    from_high = (c.iloc[-1] / hi252 - 1) * 100

    def below(why: str) -> None:
        """1.3 기준 미달: 셋업 모양은 있지만 걸러진 종목 (매수 대상 아님, 점수·주수 없음)."""
        ctx.setdefault("why", {})[code] = why
        if raw:
            lv = [(stop_math(x, float(c.iloc[-1])), x) for x in raw if x.get("stop") and x.get("pivot") is not None]
            if lv:     # 레벨 파일용 피벗·손절 (리포트에는 안 넣음): 손절폭이 3~8%에 가장 가까운 셋업
                gap = lambda q: max(C.MIN_STOP_PCT - q, q - C.MAX_STOP_PCT, 0)  # noqa: E731
                (_, stp, sp), x = min(lv, key=lambda t: gap(t[0][2]))
                ctx.setdefault("below_lv", {})[code] = {"pivot": float(x["pivot"]), "stop": float(stp),
                                                        "stop_pct": round(sp, 2), "kind": x["kind"], "setup": x["setup"]}
            ctx.setdefault("below", {})[code] = {
                "code": code, "name": meta["name"], "market": meta["market"], "close": float(c.iloc[-1]),
                "change_pct": safe((c.iloc[-1] / c.iloc[-2] - 1) * 100), "rs": rs, "tt": int(sum(tt)),
                "leader": leader, "from_high_pct": safe(from_high),
                "setups": [x["setup"] for x in raw], "methods": sorted({x["method"] for x in raw}),
                "reasons": reasons + ([why] if why != "오늘 셋업 없음" else []),
                "value_eok": round(float(c.iloc[-1] * v.iloc[-1]) / 1e8, 1), "mcap_eok": meta.get("mcap_eok")}

    if strict and setups and from_high < C.NEAR_HIGH_MIN:
        below(f"52주 고점 대비 {from_high:.0f}% (기준 {C.NEAR_HIGH_MIN:g}% 안)")
        return None
    if strict and setups and vol50 and float(v.iloc[-1]) > vol50 * C.CLIMAX_VOL:
        below(f"거래량 {float(v.iloc[-1]) / vol50:.1f}배 (과열, 기준 {C.CLIMAX_VOL:g}배 이하)")
        return None
    if not setups:
        below("오늘 셋업 없음")
        return None
    size = ctx["regimes"][meta["market"]]["size"]
    # 여러 셋업이면 손절폭이 가장 좁은(유효한) 것으로 리스크를 잡는다
    plans = [(risk_plan(x, float(c.iloc[-1]), size, C.MIN_STOP_PCT if strict else 0.0), x) for x in setups]
    plans = [p for p in plans if p[0]]
    wait = None
    if not plans and strict and pullback and atr_eligible(rs, tt, leader):   # 주도주: 1.5 ATR 손절로 돌파 당일 픽 후보
        plans = [(a, x) for a, x in ((atr_plan(x, df, size), x) for x in setups) if a]
    if not plans:
        if strict and pullback:     # 다른 조건은 다 통과, 손절폭만 8% 초과 → 눌림 대기 (가장 얕은 눌림 구간)
            ws = [(pullback_plan(x, float(c.iloc[-1]), size), x) for x in setups]
            ws = [w for w in ws if w[0]]
            wait = max(ws, key=lambda w: w[0]["zone"]["high"]) if ws else None
        if not wait:
            below(stop_reason(setups, float(c.iloc[-1])))
            return None
    if wait:
        risk, main = wait[0]["risk"], wait[1]
    else:
        risk, main = min(plans, key=lambda p: p[0]["stop_pct"])
    idx = ctx["index"][meta["market"]]["close"].reindex(c.index).ffill()
    rs_line = c / idx
    up = c.diff() > 0
    s = {
        "code": code, "name": meta["name"], "market": meta["market"],
        "close": float(c.iloc[-1]), "change_pct": safe((c.iloc[-1] / c.iloc[-2] - 1) * 100),
        "turnover_eok": round(float((c * v).iloc[-20:].mean()) / 1e8, 1),
        "value_eok": round(float(c.iloc[-1] * v.iloc[-1]) / 1e8, 1), "mcap_eok": meta.get("mcap_eok"),
        "rs": rs, "rs_line_lead": bool(rs_line.iloc[-5:].max() >= rs_line.iloc[-252:].max() * 0.999
                                       and c.iloc[-1] < df["high"].iloc[-252:].max() * 0.98),
        "tt": tt, "stage": patterns.stage(df), "leader": leader,
        "adr": {n: round(adr_pct(df, n), 2) for n in (5, 10, 20)},
        "vdu": round(float(v.iloc[-10:].mean() / vol50), 2) if vol50 else 9,
        "updown_vol": round(float(v[-50:][up[-50:]].mean() / max(v[-50:][~up[-50:]].mean(), 1)), 2),
        "setups": setups, "main_setup": main["setup"], "methods": sorted({x["method"] for x in setups}),
        "action": WAIT_KIND if wait else main["kind"], "risk": risk,
        "from_high_pct": safe((c.iloc[-1] / df["high"].iloc[-252:].max() - 1) * 100),
    }
    s["adr_contracting"] = s["adr"][5] < s["adr"][10] < s["adr"][20]
    if wait:
        s["pullback"] = wait[0]["zone"] | {"since": wait[0]["zone"]["since"] or df.index[-1].strftime("%Y-%m-%d")}
    # 청산: 종가가 10일선 아래면 다음 날 시가 (2R·3R은 참고 눈금). 지수가 200일선 아래면 하락장 경고
    s["exit_ma10"] = round(float(sma(c, 10).iloc[-1]))
    s["bear_market"] = bool(ctx["regimes"][meta["market"]].get("below200"))
    s["squeeze"] = squeeze(df)
    # 비교용 두 번째 청산: CHoCH 5봉 = 마지막 확정 스윙 저점. 종가가 이 아래면 다음 날 시가 (새 스윙 저점이 생기면 올림)
    lo = df["low"].iloc[-130:].to_numpy(float)
    ch = choch_level(lo, len(lo) - 1, 5)
    s["exit_choch"] = round(ch) if ch is not None else None
    return s


def squeeze(df: pd.DataFrame) -> dict | None:
    """이평 수렴: 5·10·20·50일선 폭이 종가 대비 SQ_MAX% 이하. 어제 수렴 + 오늘 20일 고가 돌파면 '수렴 후 돌파'.
    연구(2021-07~): 20일 돌파 중 수렴 ≤2%는 승률 38~45% (전체 31~35%), 손절폭 5~7% (전체 8%).
    다만 2022 하락장 구간에선 여전히 손실 → 표시만, 픽 조건은 아님."""
    c = df["close"]
    if len(c) < 52:
        return None
    mas = pd.concat([sma(c, n) for n in (5, 10, 20, 50)], axis=1)
    sp = (mas.max(axis=1) - mas.min(axis=1)) / c * 100
    now, prev = float(sp.iloc[-1]), float(sp.iloc[-2])
    if pd.isna(prev) or min(now, prev) > C.SQ_MAX:
        return None
    brk = bool(prev <= C.SQ_MAX and c.iloc[-1] > df["high"].iloc[-21:-1].max())
    return {"spread": round(prev if brk else now, 2), "breakout": brk, "strong": (prev if brk else now) <= 2}


def near(code: str, meta: dict, df: pd.DataFrame, ctx: dict, why: str) -> dict | None:
    """픽·관심 다음 순위: 셋업은 없지만 추세·RS가 강한 종목 (점수 계산 없이 가볍게)."""
    rs = ctx["rs"].get(code)
    if rs is None or rs < C.RS_MIN:
        return None
    tt = patterns.trend_template(df, rs)
    if sum(tt) < C.NEAR_TT_MIN:
        return None
    c = df["close"]
    return {"code": code, "name": meta["name"], "market": meta["market"], "close": float(c.iloc[-1]),
            "change_pct": safe((c.iloc[-1] / c.iloc[-2] - 1) * 100), "rs": rs, "tt": int(sum(tt)),
            "leader": code in ctx["leaders"], "stage": patterns.stage(df),
            "from_high_pct": safe((c.iloc[-1] / df["high"].iloc[-252:].max() - 1) * 100),
            "ma50_pct": safe((c.iloc[-1] / sma(c, 50).iloc[-1] - 1) * 100), "why": why,
            "value_eok": round(float(c.iloc[-1] * df["volume"].iloc[-1]) / 1e8, 1), "mcap_eok": meta.get("mcap_eok"),
            "squeeze": squeeze(df)}


REGULAR = Path(os.environ.get("SCREENER_REGULAR") or "regular/bars.json")   # 15:40~15:59 에 저장한 정규장 봉 (close-snap.yml)


class Holiday(Exception):
    pass


class Laps:
    """단계별 걸린 시간. 매 단계 끝에 한 줄씩 바로 출력하고 리포트 seconds.stages 에도 남긴다."""

    def __init__(self):
        self.t = self.t0 = time.time()
        self.stages: dict[str, float] = {}

    def __call__(self, name: str, note: str = "") -> None:
        now = time.time()
        self.stages[name] = round(now - self.t, 1)
        print(f"[시간] {name} {now - self.t:.1f}s (누적 {now - self.t0:.0f}s){' · ' + note if note else ''}", flush=True)
        self.t = now


def _kis_calls() -> str:
    try:
        import kis
        if not kis.available():
            return "0"
        c = kis.get_client()
        return f"{c.calls} (초당 한도 거절 {c.rate_hits})"
    except Exception:  # noqa: BLE001
        return "0"


def run(out: Path, cache: Path, force: bool = False) -> dict:
    t0 = time.time()
    lap = Laps()
    data.SERVED.clear()
    index = {m: data.ohlcv(m, C.CANDLES) for m in ("KOSPI", "KOSDAQ")}
    lap("지수 일봉", f"한투 호출 누적 {_kis_calls()}")
    session = index["KOSPI"].index[-1]
    if not force:
        want = day.scan_day()
        if want is None:
            raise Holiday("장중이라 오늘 봉이 아직 안 끝났어요 (15:40 이후나 다음 날 09:00 전에 스캔) — 건너뜀")
        if session.date() != want:
            raise Holiday(f"{want} 봉 없음 (마지막 {session.date()}) — 휴장일로 보고 건너뜀")
    client, close_check, unsure = None, None, False     # 오늘 종가가 15:30 종가인지 (애프터마켓 가격이면 아래에서 고침)
    if data._kis_ready() and os.environ.get("SCREENER_SOURCE", "").lower() != "naver":
        import kis
        client = kis.get_client()
        n, bad = closecheck.compare(client, session)
        # 다르거나, 장 끝난 날 저녁인데 15:30 분봉이 아직 없어 확인할 수 없음 → 애프터마켓 가격일 수 있다
        unsure = bool(bad) or (n < closecheck.NEED and session.date() == datetime.now(KST).date())
        close_check = {"ok": n >= closecheck.NEED and not bad, "n": n, "fixed": None}
        lap("종가 확인", str(close_check))
    uni = data.universe()
    lap("종목 목록", f"{len(uni)}종목")
    from . import heat
    etf_raw = heat.etf_raw                              # 네이버 ETF 자료(40초쯤)는 한투 일봉을 받는 동안 옆에서
    if f"{session:%Y-%m-%d}" == f"{datetime.now(KST):%Y-%m-%d}":
        ex = ThreadPoolExecutor(1)
        etf_raw = ex.submit(heat.etf_raw).result
        ex.shutdown(wait=False)
    meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": _mcap(getattr(r, "mcap_eok", None))}
            for r in uni.itertuples()}
    prices, failed = data.load_all(list(meta), cache, index["KOSPI"].index, moving=unsure)
    again = [c for c in failed if c not in data.NO_BARS]  # 한 번 더 시도. 일봉이 아예 없는 종목은 빼고
    if again:
        retry, bad2 = data.load_all(again, cache)
        prices.update(retry)
        failed = [c for c in failed if c in data.NO_BARS or c in bad2]
    data.krx_close_fix(prices, session)                 # 네이버로 채운 종목도 오늘 봉은 KRX 15:30 종가로
    if unsure:                                          # 오늘 봉에 애프터마켓 가격이 섞임 → 정규장 값으로 바꾸고 다시 확인
        got = regular.fix(prices, session, client, regular.trusted(client, regular.load(REGULAR, session), session))
        n, bad = closecheck.against(client, session.date(), {c: d["close"].iloc[-1] for c, d in prices.items()
                                                            if c in closecheck.CODES and d.index[-1] == session})
        if bad:
            raise closecheck.NotFinal(f"고친 뒤에도 15:30 종가와 달라요: {', '.join(bad[:3])}")
        saved_most = got["saved"] >= 0.9 * len(prices)
        if n < closecheck.NEED and not saved_most:       # 저장분도 15:30 분봉도 없음 → 15:19 가격이 종가가 된다
            raise closecheck.NotFinal(f"15:30 종가를 확인할 수 없어요 (비교 {n}종목 · 저장분 {got['saved']}종목)")
        failed += got["failed"]
        close_check = {"ok": n >= closecheck.NEED or saved_most, "n": n, "fixed": {k: got[k] for k in ("saved", "minutes", "no_trade", "changed")}}
        lap("정규장 봉", str(close_check))
    lap("종목 일봉", f"{len(prices)}종목 · 실패 {len(failed)} · 출처 {dict(data.SERVED)} · 한투 호출 누적 {_kis_calls()}")
    data.save_cache(prices, cache)
    lap("캐시 저장")
    t_fetch = time.time() - t0

    live = {k: d for k, d in prices.items() if len(d) >= C.MIN_CANDLES and d.index[-1] == session}
    wr = pd.Series({k: weighted_return(d["close"]) for k, d in live.items()}).dropna()
    rs = pct_rank(wr).to_dict()
    rets = pd.DataFrame({k: {n: d["close"].iloc[-1] / d["close"].iloc[-1 - n] - 1 for n in (21, 63, 126)}
                         for k, d in live.items()}).T
    top = set()
    for n in rets.columns:
        top |= set(rets[n][rets[n] >= rets[n].quantile(1 - C.LEADER_TOP_PCT / 100)].index)
    leaders = {k for k in top if adr_pct(live[k], 20) >= C.LEADER_ADR_MIN}
    regimes = {}
    for m in ("KOSPI", "KOSDAQ"):
        ks = [k for k in live if meta[k]["market"] == m]
        above = [live[k]["close"].iloc[-1] > sma(live[k]["close"], 50).iloc[-1] for k in ks]
        regimes[m] = regime(index[m], round(100 * sum(above) / max(len(above), 1), 1))
    ctx = {"rs": rs, "leaders": leaders, "regimes": regimes, "index": index}
    prev = previous(out, session.strftime("%Y-%m-%d"))
    ctx["carry"] = carry_from(prev)
    lap("RS·주도주·국면")
    market_health = health.compute(live, meta, index, regimes)
    lap("시장 체력")

    cands, nears, liquid = [], [], set()
    for k, d in live.items():
        liq = float((d["close"] * d["volume"]).iloc[-20:].mean())
        if liq < (C.LIQ_KOSPI if meta[k]["market"] == "KOSPI" else C.LIQ_KOSDAQ):
            continue
        liquid.add(k)
        try:
            s = analyse(k, meta[k], d, ctx, pullback=True)
        except Exception as e:  # noqa: BLE001
            print(f"[analyse] {k} {e}")
            continue
        if s:
            cands.append(s)
        else:
            try:
                n = near(k, meta[k], d, ctx, ctx.get("why", {}).get(k, "오늘 셋업 없음"))
            except Exception as e:  # noqa: BLE001
                print(f"[near] {k} {e}")
                n = None
            if n:
                nears.append(n)

    lap("셋업 분석", f"후보 {len(cands)} · 다음 순위 {len(nears)}")

    def enrich(s):
        s["fund"] = fundamentals.earnings(s["code"])
        s["inst"] = fundamentals.institutions(s["code"])
        return s
    with ThreadPoolExecutor(4) as ex:
        cands = list(ex.map(enrich, cands))
    lap("실적·수급", f"{len(cands)}종목")
    sec = sector_context([s["code"] for s in cands], cache.parent / "sector_map.json")
    lap("업종 강도", f"한투 호출 누적 {_kis_calls()}")
    for s in cands:
        s["sector"] = sectors.lookup(sec, s["code"], s["market"])
    for s in cands:
        s["score"] = score(s)
        s["evidence"] = evidence.build(live[s["code"]], s, regimes[s["market"]])
        try:  # 체크표·돌파 기준선은 보조 정보라 실패해도 스캔은 계속
            s["checklist"] = evidence.checklist(live[s["code"]], s, regimes[s["market"]])
            s["breakout"] = evidence.breakout_level(s)
        except Exception as e:  # noqa: BLE001
            print(f"[checklist] {s['code']} 건너뜀: {e!r}")
            s["checklist"], s["breakout"] = None, None
    cands.sort(key=lambda s: s["score"]["total"], reverse=True)
    waits = [s for s in cands if s.get("pullback")]      # 눌림 대기: 픽·세 판 비교에 안 넣고 관심에만
    cands = [s for s in cands if not s.get("pullback")]
    lap("점수·근거", f"눌림 대기 {len(waits)}")
    charts = {s["code"]: evidence.chart(live[s["code"]], s) for s in cands[:C.TOP_N]}

    arena = [s for s in cands if s["action"] in ("돌파", "눌림") and regimes[s["market"]]["size"] > 0][:C.ARENA_TOP]
    date = session.strftime("%Y-%m-%d")
    report = {
        "date": date, "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "strategy_version": C.STRATEGY_VERSION, "source": data.source_note() + " · 실적 네이버 · 수급·업종 한투",
        "price_source": dict(data.SERVED), "close_check": close_check,
        "sector_ok": sec is not None,
        "universe": len(meta), "scanned": len(live), "failed": len(failed),
        "seconds": {"fetch": round(t_fetch), "total": round(time.time() - t0), "stages": lap.stages},
        "regime": regimes, "health": market_health, "leaders": len(leaders),
        "counts": {m: sum(m in s["methods"] for s in cands) for m in C.METHODS},
        "picks": cands[:C.TOP_N], "watch": watch_list(cands, waits),
        "near": next_rank(cands[C.WATCH_END:], nears),
        "below": sorted((ctx.get("below") or {}).values(),
                        key=lambda b: -(b["from_high_pct"] if b["from_high_pct"] is not None else -999))[:C.BELOW_N],
        "arena": [{"code": s["code"], "name": s["name"], "entry_rule": "다음날 시가", "stop": s["risk"]["stop"],
                   "methods": s["methods"], "score": s["score"]["total"]} for s in arena],
        "notes": ["수급(I)·실적(C·A)은 후보 종목만 조회, 실패 시 미확인(중립 점수)",
                  "거래대금은 종가×거래량 추정치",
                  "차트 데이터는 reports/DATE.charts.json (상위 종목만, 30일 보관)"],
    }
    try:
        report["breakout_check"] = evidence.breakout_followup(prev, live)
    except Exception as e:  # noqa: BLE001
        print(f"[breakout_check] 건너뜀: {e!r}")
        report["breakout_check"] = None
    failed = {x["code"] for x in ((report["breakout_check"] or {}).get("items") or []) if x["status"] == "실패"}
    report["diff"] = compare(prev, report, live, liquid, ctx.get("why", {}), failed)
    try:  # 지난 픽: 앞선 날 픽이 손절 자리를 지키는 동안 (사이트·텔레그램·레벨 파일이 같은 값을 씀)
        from . import track
        report["past"] = track.past(out, prices, report["date"])
        print(f"[past] 지난 픽 {len(report['past'])}종목 · 깨짐 {sum(x['state'] == track.BROKE for x in report['past'])}")
    except Exception as e:  # noqa: BLE001
        print(f"[past] 건너뜀: {e!r}")
        report["past"] = []
    try:  # 이어지는 추세 (지켜보는 목록, 픽·점수와 무관)
        from . import going
        report["going"] = going.going(out, prices, report["date"])
        report["started"] = going.today(ctx.get("bo", {}), live, meta, report, ctx.get("why", {}),
                                        {g["code"] for g in report["going"] if g["state"] in going.LIVE})
        print(f"[going] 이어지는 추세 {len(report['going'])}종목 · 오늘 시작 {len(report['started'])}")
    except Exception as e:  # noqa: BLE001
        print(f"[going] 건너뜀: {e!r}")
        report.setdefault("going", [])
        report["started"] = []
    ipo = data.newly_listed(session)
    more = live | young(prices, live, session)          # 흐름·급등주는 새로 상장한 종목까지. 픽·RS·시장 체력은 live 만
    try:  # 흐름 (사용자가 보고 고르는 목록, 픽·점수와 무관)
        from . import groups as G0, wide
        gm = G0.load_map(cache.parent / "group_map.json") or {"groups": {}, "stocks": {}}
        report["wide"], report["strong"], report["thin"], wbars = wide.build(
            more, meta, report["date"], {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()}, [x["code"] for x in report["near"]], ipo)
        try:  # Re-birth (참고용, 시험 36 에서 떨어짐)
            from . import rebirth
            report["alive"], abars = rebirth.build(more, meta, report["date"], {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()})
            wbars = abars | wbars
            print(f"[rebirth] Re-birth {len(report['alive'])}")
        except Exception as e:  # noqa: BLE001
            print(f"[rebirth] 건너뜀: {e!r}")
            report["alive"] = []
        wide.write(out, report["date"], wbars)
        print(f"[wide] 흐름 {len(report['wide'])}종목 · 강한 종목 {len(report['strong'])} · 거래 적은 종목 {len(report['thin'])}")
    except Exception as e:  # noqa: BLE001
        print(f"[wide] 건너뜀: {e!r}")
        report["wide"], report["strong"], report["thin"] = [], [], []
    try:  # 시장 탭 순위 (급등주·거래대금 급증·신고가·신저가, 픽·흐름과 무관)
        from . import groups as G1, movers
        gm = G1.load_map(cache.parent / "group_map.json") or {"groups": {}, "stocks": {}}
        mv = movers.build(more, meta, report["date"], {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()})
        movers.write(out, mv)
        print(f"[movers] {mv['n']}")
    except Exception as e:  # noqa: BLE001
        print(f"[movers] 건너뜀: {e!r}")
    try:  # 시장 탭 신규상장 (픽·흐름과 무관)
        from . import groups as G3, ipo as I
        gm = G3.load_map(cache.parent / "group_map.json") or {"groups": {}, "stocks": {}}
        if ipo:                                         # 상장일을 못 받은 날은 빈 목록을 남기지 않는다
            rows, ibars = I.build(more, meta, report["date"], {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()}, ipo)
            I.write(out, report["date"], rows, ibars)
            print(f"[ipo] 신규상장 {len(rows)}종목 {dict(Counter(x['st'] for x in rows))}")
    except Exception as e:  # noqa: BLE001
        print(f"[ipo] 건너뜀: {e!r}")
    try:  # 업종 탭: 히트맵·테마·ETF (픽·흐름과 무관)
        from . import groups as G2
        gm = G2.load_map(cache.parent / "group_map.json") or {"groups": {}, "stocks": {}}
        heat.run(out, cache.parent, report["date"], live, meta, {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()}, f"{datetime.now(KST):%Y-%m-%d}", etf_raw)
    except Exception as e:  # noqa: BLE001
        print(f"[heat] 건너뜀: {e!r}")
    write(out, report, charts)
    try:  # 내 관종용 전 종목 종가·상태 (보조 정보라 실패해도 스캔은 계속)
        snap = snapshot(report, live, meta, liquid, ctx.get("why", {}))
        snap["y"] = outside(live, prices, meta, data.LEFT_OUT, session, ipo)   # c 와 따로: 히트맵·순위는 c 만 본다
        write_snap(out, snap)
        write_hist(out, more, report["date"])
        print(f"[snap] {len(snap['c'])}종목 · 스캔 밖 {len(snap['y'])}종목 {dict(Counter(x[4] for x in snap['y'].values()))}")
    except Exception as e:  # noqa: BLE001
        print(f"[snap] 건너뜀: {e!r}")
        snap = None
    try:  # 전 종목 근거 숫자 (사이트 종목 근거 창). 실패해도 스캔은 계속
        from . import groups
        groups.write_detail(out, live, rs, report["date"])
        n = groups.write_charts(out.parent / "cfonly" / "charts", more)
        print(f"[detail] {len(live)}종목 저장 · 차트 파일 {n}개 (Cloudflare 전용)")
    except Exception as e:  # noqa: BLE001
        print(f"[detail] 건너뜀: {e!r}")
    try:  # 종목별 가격 레벨 (차트 페이지용, Cloudflare 전용). 실패해도 스캔은 계속
        lv = write_levels(out.parent / "cfonly", cache.parent / "levels-long.pkl.gz", report, more,
                          ctx.get("below_lv", {}), known_holidays(out))
        print(f"[levels] {lv}")
    except Exception as e:  # noqa: BLE001
        print(f"[levels] 건너뜀: {e!r}")
    try:  # 주도 그룹 (네이버 업종). 실패해도 스캔은 계속
        from . import groups
        st = {k: r[3] for k, r in (snap or {}).get("c", {}).items() if r[3] in ("P", "W", "N", "B")}
        groups.run(out, cache.parent, report["date"], live, meta, rs, st, ctx.get("why", {}))
    except Exception as e:  # noqa: BLE001
        print(f"[groups] 건너뜀: {e!r}")
    try:  # 신호 기록 (전략 검증용: 전 종목 재료 + 20거래일 뒤 결과). 실패해도 스캔은 계속
        from . import groups as G, ledger
        gm = G.load_map(cache.parent / "group_map.json") or {"groups": {}, "stocks": {}}
        gname = {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()}
        rsf = lambda fr: pct_rank(pd.Series({k: weighted_return(d["close"]) for k, d in fr.items()  # noqa: E731
                                             if len(d) >= C.MIN_CANDLES}).dropna()).to_dict()
        lg = ledger.run(out, live, rs, report, meta, ctx.get("why", {}), gname, liquid, rsf)
        print(f"[ledger] 재료 {lg['f']} · 채운 지난 날 {lg['back']} · 결과 {lg['o']}")
    except Exception as e:  # noqa: BLE001
        print(f"[ledger] 건너뜀: {e!r}")
    try:  # 돌파 장부 (돌파가 나온 모든 종목 + 20거래일 뒤 결과). 실패해도 스캔은 계속
        gt, gn2 = {}, {}
        try:
            for g in json.loads((out / "groups" / f"{report['date']}.json").read_text())["groups"]:
                for x in g.get("stocks") or []:
                    gt[x["code"]], gn2[x["code"]] = g.get("tier", ""), g.get("name", "")
        except Exception:  # noqa: BLE001
            pass
        bk = breakouts.live_run(out, live, report["date"], ctx.get("bo", {}), meta, rs, leaders, regimes, report,
                                ctx.get("why", {}), gn2, gt)
        print(f"[breakouts] 돌파 {bk['rows']}줄 · 결과 {bk['outcomes']} · 청산 비교 {bk['exits']}")
    except Exception as e:  # noqa: BLE001
        print(f"[breakouts] 건너뜀: {e!r}")
    lap("비교·저장·그룹")
    report["seconds"]["total"] = round(time.time() - t0)
    return report


def known_holidays(out: Path) -> list[str]:
    """평일 휴장일: 앞선 스캔 때 kis/calsnap.py 가 석 달 뒤까지 받아 둔 한투 달력 (여기서 새로 부르지 않는다)."""
    try:
        return json.loads((out / "cal" / "latest.json").read_text())["hol"]
    except (OSError, ValueError, KeyError):
        print("[levels] 휴장일 달력 없음 → 주말만 건너뜀")
        return []


def write_levels(out: Path, long_path: Path, report: dict, live: dict, below_lv: dict, hol=()) -> dict:
    """levels/latest.json (docs/specs/levels.md). 5년치 일봉은 처음만 네이버(실패 시 한투)로 받고 다음 날부터 붙인다."""
    from . import levels
    t = time.time()
    calls = {"naver": 0, "kis": 0}

    def fetch(code: str, n: int) -> pd.DataFrame:
        df, src = data.ohlcv_long(code, n)
        for s in src:
            calls[s] += 1
        return df

    codes = [x["code"] for _, _, x in levels.targets(report)]
    frames, st = levels.long_bars(long_path, codes, live, report["date"], fetch)
    doc = levels.build(report, frames, below_lv, datetime.now(KST).isoformat(timespec="seconds"),
                       levels.next_open(report["date"], hol))
    p = levels.write(out, doc)
    return {"stocks": len(doc["stocks"]), "of": len(codes), "kb": round(p.stat().st_size / 1024, 1),
            "seconds": round(time.time() - t, 1), "naver_calls": calls["naver"], "kis_calls": calls["kis"]} | st


# ---------------- 어제(직전 스캔) 대비 ----------------
def previous(out: Path, date: str) -> dict | None:
    """오늘보다 앞선 가장 최근 스캔 결과."""
    p = out / "dates.json"
    dates = json.loads(p.read_text()) if p.exists() else []
    for d in sorted((d for d in dates if d < date), reverse=True):
        f = out / "reports" / f"{d}.json"
        if f.exists():
            return json.loads(f.read_text())
    return None


def carry_from(prev: dict | None) -> dict:
    """직전 스캔 관심의 눌림 대기 → {code: 구간}. 구조 손절 원값이 없는 옛 리포트는 건너뜀."""
    return {s["code"]: s["pullback"] for s in (prev or {}).get("watch") or []
            if (s.get("pullback") or {}).get("stop_struct") and s["pullback"].get("since")}


def _tiers(r: dict) -> dict:
    t = {}
    for i, s in enumerate(r.get("picks", [])):
        t[s["code"]] = {"tier": "픽", "rank": i + 1, "kinds": kinds(s), "stop": s["risk"]["stop"], "name": s["name"]}
    for i, s in enumerate(r.get("watch", [])):
        t[s["code"]] = {"tier": "관심", "rank": i + 1, "kinds": s.get("kinds"), "stop": s["risk"]["stop"], "name": s["name"]}
    for i, s in enumerate(r.get("near", [])):
        t.setdefault(s["code"], {"tier": "다음 순위", "rank": i + 1, "kinds": s.get("kinds"), "name": s["name"]})
    return t


def compare(prev: dict | None, rep: dict, live: dict, liquid: set, why: dict, failed: set | None = None) -> dict:
    """픽·관심 카드마다 직전 스캔과 무엇이 달라졌는지, 그리고 직전 픽에서 빠진 종목과 이유."""
    if not prev:
        return {"prev_date": None}
    old, now = _tiers(prev), _tiers(rep)
    marks = {}
    for code, n in now.items():
        if n["tier"] == "다음 순위":
            continue
        o = old.get(code)
        m = {"status": "신규"} if not o else {"status": "유지"} if o["tier"] == n["tier"] else \
            {"status": "상향" if o["tier"] != "픽" else "하향", "from": o["tier"]}
        if o and o["tier"] == n["tier"]:
            m["rank_change"] = o["rank"] - n["rank"]         # +면 순위 오름
        if o and o.get("kinds") and n.get("kinds") and o["kinds"] != n["kinds"]:
            m["kinds_from"] = o["kinds"]
        marks[code] = m
    dropped = []
    for code, o in old.items():
        if o["tier"] != "픽" or now.get(code, {}).get("tier") == "픽":
            continue
        d = live.get(code)
        if d is not None and o.get("stop") and float(d["low"].iloc[-1]) <= o["stop"]:
            reason = "손절선 이탈"
        elif code in now:
            n = now[code]
            reason = f"{n['tier']} {n['rank']}위로 내려감"
        elif code in why:
            reason = why[code]
        elif d is None:
            reason = "오늘 시세 없음"
        elif code not in liquid:
            reason = "거래대금 기준 미달"
        else:
            reason = "점수 순위 밖"
        if failed and code in failed:
            reason = f"돌파 실패 (종가가 기준선 아래) · {reason}"
        dropped.append({"code": code, "name": o["name"], "prev_rank": o["rank"], "reason": reason,
                        "now": now.get(code, {}).get("tier")})
    return {"prev_date": prev["date"], "marks": marks, "dropped": dropped}


def watch_list(cands: list[dict], waits: list[dict]) -> list[dict]:
    """관심 = 픽 다음 점수 순위(11~40위) + 눌림 대기(손절폭만 8% 초과). 점수 순으로 합친다."""
    rows = cands[C.TOP_N:C.WATCH_END] + waits
    rows = sorted(rows, key=lambda s: s["score"]["total"], reverse=True)
    return [_slim(s) for s in rows]


def kinds(s: dict) -> list[str]:
    """셋업들의 진입 종류 (대기·돌파·눌림), 이 순서로. 눌림 대기 종목은 ['눌림 대기']."""
    if s.get("pullback"):
        return [WAIT_KIND]
    ks = {x["kind"] for x in s["setups"]}
    return [k for k in ("돌파", "눌림", "대기") if k in ks]


def _mcap(x) -> float | None:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if x != x or x <= 0 else x


def _slim(s: dict) -> dict:
    return {k: s[k] for k in ("code", "name", "market", "close", "main_setup", "methods", "action", "rs", "risk")} | \
        {k: s.get(k) for k in ("change_pct", "value_eok", "mcap_eok", "from_high_pct")} | \
        {"sector": s.get("sector"), "inst": s.get("inst"), "squeeze": s.get("squeeze"), "pullback": s.get("pullback")} | \
        {"score": s["score"]["total"], "grade": s["score"]["grade"], "stop_pct": s["risk"]["stop_pct"],
         "kinds": kinds(s),
         "summary": s["evidence"]["summary"], "breakout": s.get("breakout"),
         "check_counts": (s.get("checklist") or {}).get("counts")}


def next_rank(rest: list[dict], nears: list[dict]) -> list[dict]:
    """관심 다음 순위: 관심 밖으로 밀린 셋업 종목(점수 순) → 셋업 없는 강세 종목(템플릿·RS 순)."""
    out = [{"code": s["code"], "name": s["name"], "market": s["market"], "close": s["close"],
            "change_pct": s["change_pct"], "rs": s["rs"], "tt": int(sum(s["tt"])), "leader": s["leader"],
            "stage": s["stage"], "from_high_pct": s["from_high_pct"], "why": "관심 밖 순위",
            "setup": s["main_setup"], "methods": s["methods"], "kinds": kinds(s), "score": s["score"]["total"],
            "grade": s["score"]["grade"], "value_eok": s.get("value_eok"), "mcap_eok": s.get("mcap_eok"),
            "squeeze": s.get("squeeze")} for s in rest]
    nears.sort(key=lambda x: (x["tt"], x["leader"], x["rs"]), reverse=True)
    return (out + nears)[:C.NEAR_N]


SNAP_KEEP = 250


def young(prices: dict, live: dict, session: pd.Timestamp) -> dict:
    """스캔에는 못 들지만 오늘 봉은 있는 종목 (새로 상장했거나 거래가 오래 멈췄던 종목). 검색·차트에만 쓴다."""
    return {k: d for k, d in prices.items() if k not in live and len(d) and d.index[-1] == session}


def outside(live: dict, prices: dict, meta: dict, left: dict, session: pd.Timestamp, ipo: set = frozenset()) -> dict:
    """스캔 밖 종목도 검색에는 다 나오게: code → [이름, 종가, 등락률, '', 왜 스캔에 없나]. 가격이 없으면 None."""
    out = {}
    for k, m in meta.items():
        if k in live:
            continue
        d = prices.get(k)
        if d is None or not len(d):
            out[k] = [m["name"], None, None, "", "거래 정지 등으로 일봉 없음"]
            continue
        c, now = d["close"], d.index[-1] == session
        why = "오늘 거래 없음" if not now else "신규상장" if k in ipo else "거래 기록 1년 미만"
        out[k] = [m["name"], round(float(c.iloc[-1]), 2), round(float((c.iloc[-1] / c.iloc[-2] - 1) * 100), 2) if now and len(c) > 1 else None, "", why]
    return out | {k: [n, None, None, "", why] for k, (n, why) in left.items() if k not in live}


def snapshot(report: dict, live: dict, meta: dict, liquid: set, why: dict) -> dict:
    """전 종목 한 줄씩: code → [이름, 종가, 등락률, 상태, 이유].
    상태: P 픽 · W 관심 · B 1.3 기준 미달 · N 다음 순위 · '' 그 밖 · L 거래대금 부족. 사이트 '내 관종'이 쓴다."""
    st = {}
    for k, key in (("N", "near"), ("B", "below"), ("W", "watch"), ("P", "picks")):   # 뒤가 우선
        for s in report.get(key) or []:
            st[s["code"]] = k
    rows = {}
    tr = {g["code"]: [g["state"], g["days"], g["gain"]] for g in report.get("going") or [] if g["state"] != "끝남"}
    tr |= {g["code"]: ["오늘 시작", 0, 0] for g in report.get("started") or []}
    for code, d in live.items():
        c = d["close"]
        chg = round(float((c.iloc[-1] / c.iloc[-2] - 1) * 100), 2) if len(c) > 1 else None
        s = st.get(code, "" if code in liquid else "L")
        rows[code] = [meta[code]["name"], round(float(c.iloc[-1]), 2), chg, s, why.get(code, "") if s == "" else ""]
        if code in tr:
            rows[code].append(tr[code])                 # 6번째 칸: 이어지는 추세 [상태, 며칠째, 시작 대비 %] (없으면 칸 없음)
    return {"date": report["date"], "c": rows}


def write_snap(out: Path, snap: dict) -> None:
    d = out / "snap"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{snap['date']}.json").write_text(json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
    for f in sorted(d.glob("20*.json"))[:-SNAP_KEEP]:
        f.unlink()


HIST_BARS = 60


def write_hist(out: Path, live: dict, date: str) -> None:
    """전 종목 최근 60거래일 종가 (최신 하루치만 덮어씀). '담은 종목' 작은 차트가 담기 전 흐름까지 그리는 데 쓴다."""
    days = sorted({x for d in live.values() for x in d.index[-HIST_BARS:]})[-HIST_BARS:]
    c = {}
    for code, d in live.items():
        s = d["close"].reindex(days)
        c[code] = [None if v != v else (round(float(v)) if v >= 100 else round(float(v), 2)) for v in s]
    (out / "snap").mkdir(parents=True, exist_ok=True)
    (out / "snap" / "hist.json").write_text(json.dumps({"date": date, "d": [x.strftime("%Y-%m-%d") for x in days], "c": c},
                                                      separators=(",", ":")))


def write(out: Path, report: dict, charts: dict | None = None) -> None:
    rep = out / "reports"
    rep.mkdir(parents=True, exist_ok=True)
    (rep / f"{report['date']}.json").write_text(json.dumps(report, ensure_ascii=False, default=str))
    if charts is not None:
        (rep / f"{report['date']}.charts.json").write_text(json.dumps(charts, separators=(",", ":")))
        keep = sorted(rep.glob("*.charts.json"))[-30:]       # 차트는 최근 30일치만 (저장 용량)
        for f in rep.glob("*.charts.json"):
            if f not in keep:
                f.unlink()
    dates_p = out / "dates.json"
    dates = json.loads(dates_p.read_text()) if dates_p.exists() else []
    dates = sorted(set(dates) | {report["date"]}, reverse=True)
    dates_p.write_text(json.dumps(dates))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--cache", default="cache/ohlcv-krx.pkl.gz")
    ap.add_argument("--force", action="store_true", help="휴장일 확인 생략")
    a = ap.parse_args()
    try:
        r = run(Path(a.out), Path(a.cache), a.force)
    except Holiday as e:
        print(e)
        raise SystemExit(0)
    from . import arena, track
    lap = Laps()
    px = data.load_cache(Path(a.cache))
    arena.update(Path(a.out), Path(a.cache), r, px)
    lap("세 판 비교")
    t = track.update(Path(a.out), Path(a.cache), r["date"], px)["groups"]["픽"]["all"]
    lap("실제 승률 채점")
    print(f"[track] 픽 채점 {t['n']}건 · 승 {t['wins']} · 진행 {t['open']} · 대기 {t['waiting']} · 미진입 {t['skipped']}")
    print(json.dumps({k: r[k] for k in ("date", "scanned", "failed", "seconds", "counts")}, ensure_ascii=False))
