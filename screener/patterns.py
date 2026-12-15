"""세 대가의 셋업 판정. 패턴은 '어제까지' 봉으로 만들고 오늘 종가로 돌파를 본다."""
from __future__ import annotations

import pandas as pd

from . import config as C
from .indicators import adr_pct, atr, clv, sma, vcp


def _trigger(today: pd.Series, pivot: float, vol50: float, vol_mult: float = C.BREAKOUT_VOL) -> str | None:
    """오늘 종가가 피벗을 거래량과 함께 넘었으면 '돌파', 피벗 -5%~0% 이면 '대기'."""
    th = pivot * (1 + C.BREAKOUT_BUFFER)
    if today["close"] > th:
        if today["volume"] >= vol50 * vol_mult and clv(today) >= C.BREAKOUT_CLV and today["close"] <= pivot * 1.05:
            return "돌파"
        return None  # 거래량 없는 돌파이거나 이미 5% 넘게 달아난 자리
    dist = (today["close"] / pivot - 1) * 100
    if C.PRE_BREAKOUT_MIN <= dist <= 0:
        return "대기"
    return None


# ---------------- 미너비니 ----------------
def trend_template(df: pd.DataFrame, rs: float | None) -> list[bool]:
    """미너비니 트렌드 템플릿 8조건 (프로토콜 4번)."""
    c = df["close"]
    ma50, ma150, ma200 = sma(c, 50), sma(c, 150), sma(c, 200)
    last = c.iloc[-1]
    hi52, lo52 = df["high"].iloc[-252:].max(), df["low"].iloc[-252:].min()
    return [bool(x) for x in [
        last > ma150.iloc[-1] and last > ma200.iloc[-1],
        ma150.iloc[-1] > ma200.iloc[-1],
        ma200.iloc[-1] > ma200.iloc[-22],                 # 200일선 1개월 이상 상승
        ma50.iloc[-1] > ma150.iloc[-1] and ma50.iloc[-1] > ma200.iloc[-1],
        last > ma50.iloc[-1],
        last >= lo52 * 1.30,
        last >= hi52 * 0.75,
        rs is not None and rs >= 70,
    ]]


def stage(df: pd.DataFrame) -> int:
    """와인스타인/미너비니 Stage 1~4 단순 판정 (150일선 기준)."""
    c = df["close"]; ma150 = sma(c, 150)
    up = ma150.iloc[-1] > ma150.iloc[-22]
    above = c.iloc[-1] > ma150.iloc[-1]
    if above and up:
        return 2
    if not above and not up:
        return 4
    return 3 if above else 1


def minervini_vcp(df: pd.DataFrame, vol50: float) -> dict | None:
    v = vcp(df.iloc[:-1])
    if not v["valid"]:
        return None
    if df["volume"].iloc[-6:-1].mean() >= vol50 * C.VCP_DRYUP:   # 마지막 수축에서 거래량이 말라야 함
        return None
    kind = _trigger(df.iloc[-1], v["pivot"], vol50)
    if not kind:
        return None
    return {"method": "미너비니", "setup": f"VCP {kind}", "kind": kind, "pivot": v["pivot"],
            "stop": v["last_low"], "detail": {"수축": v["contractions"], "베이스일수": v["base_days"],
                       "베이스시작": df.index[-1 - v["base_days"]].strftime("%Y-%m-%d")}}


# ---------------- 오닐 ----------------
def cup_with_handle(df: pd.DataFrame, vol50: float) -> dict | None:
    h = df.iloc[:-1]
    n = len(h)
    lo_bound = max(0, n - 260)
    left = h["high"].iloc[lo_bound:n - C.CUP_MIN_DAYS]
    if left.empty:
        return None
    li = h.index.get_loc(left.idxmax()); lip = float(left.max())
    after = h.iloc[li:]
    bottom_i = li + int(after["low"].to_numpy().argmin()); bottom = float(after["low"].min())
    depth = (1 - bottom / lip) * 100
    if not (C.CUP_DEPTH[0] <= depth <= C.CUP_DEPTH[1]):
        return None
    right = h.iloc[bottom_i:]
    ri = bottom_i + int(right["high"].to_numpy().argmax()); rlip = float(right["high"].max())
    handle_days = n - 1 - ri
    if rlip < lip * 0.90 or not (C.HANDLE_DAYS[0] <= handle_days <= C.HANDLE_DAYS[1]):
        return None
    if (ri - li) < C.CUP_MIN_DAYS:
        return None
    pre = h["close"].iloc[max(0, li - 130):li]          # 컵 전 선행 상승 30% 이상 (오닐)
    if len(pre) < 40 or (lip / float(pre.min()) - 1) * 100 < C.CUP_PRIOR_RUN:
        return None
    handle = h.iloc[ri + 1:]
    hlow = float(handle["low"].min())
    hdepth = (1 - hlow / rlip) * 100
    if hdepth > C.HANDLE_MAX_DEPTH or hlow < (lip + bottom) / 2:   # 손잡이는 컵 위쪽 절반
        return None
    if hlow < float(sma(h["close"], 50).iloc[-1]):                 # 손잡이는 10주(50일)선 위
        return None
    kind = _trigger(df.iloc[-1], rlip, vol50)
    if not kind:
        return None
    return {"method": "오닐", "setup": f"컵핸들 {kind}", "kind": kind, "pivot": rlip, "stop": hlow,
            "detail": {"컵깊이": round(depth, 1), "손잡이깊이": round(hdepth, 1), "컵일수": ri - li}}


def flat_base(df: pd.DataFrame, vol50: float) -> dict | None:
    h = df.iloc[:-1]
    best = None
    for days in range(C.FLAT_MIN_DAYS, 66):
        base = h.iloc[-days:]
        depth = (1 - base["low"].min() / base["high"].max()) * 100
        if depth > C.FLAT_MAX_DEPTH:
            break
        best = (days, base, depth)
    if not best:
        return None
    days, base, depth = best
    pre = h["close"].iloc[-days - 60:-days]
    if len(pre) < 20 or (base["high"].max() / pre.min() - 1) * 100 < C.PRIOR_RUN_MIN:
        return None
    pivot = float(base["high"].max())
    kind = _trigger(df.iloc[-1], pivot, vol50)
    if not kind:
        return None
    return {"method": "오닐", "setup": f"플랫베이스 {kind}", "kind": kind, "pivot": pivot,
            "stop": float(base["low"].iloc[-10:].min()),  # 베이스 최근 2주 저점
            "detail": {"베이스일수": days, "깊이": round(depth, 1)}}


# ---------------- 쿨라메기 ----------------
def episodic_pivot(df: pd.DataFrame, vol50s: pd.Series) -> int | None:
    """최근 EP_LOOKBACK 봉 안에서 가장 최근 EP 위치(뒤에서 몇 번째). 없으면 None."""
    chg = df["close"].pct_change() * 100
    for back in range(0, C.EP_LOOKBACK):
        i = len(df) - 1 - back
        row = df.iloc[i]
        if chg.iloc[i] >= C.EP_GAIN and row["volume"] >= vol50s.iloc[i - 1] * C.EP_VOL and clv(row) >= 0.6:
            return back
    return None


def kullamagi(df: pd.DataFrame, vol50s: pd.Series, leader: bool) -> list[dict]:
    out = []
    ep = episodic_pivot(df, vol50s)
    today = df.iloc[-1]
    if ep == 0:   # 오늘 EP: 다음 날 진입, 손절 = EP 당일 저점
        out.append({"method": "쿨라메기", "setup": "EP 당일", "kind": "돌파", "pivot": float(today["close"]),
                    "stop": float(today["low"]), "cap_stop": True, "detail": {"상승률": round((today["close"] / df["close"].iloc[-2] - 1) * 100, 1),
                               "거래량배수": round(float(today["volume"] / vol50s.iloc[-2]), 1)}})
    if not (leader or ep is not None):
        return out
    c = df["close"]; ma10, ma20 = sma(c, 10), sma(c, 20)
    # 10·20일선 눌림: 정배열 상승 중 이평선 근처에서 반등
    if ma10.iloc[-1] > ma20.iloc[-1] and ma20.iloc[-1] > ma20.iloc[-6]:
        for n, ma in (("10일선", ma10.iloc[-1]), ("20일선", ma20.iloc[-1])):
            gap = (today["close"] / ma - 1) * 100
            touched = df["low"].iloc[-3:].min() <= ma * 1.01
            if 0 <= gap <= C.PULLBACK_MAX_ABOVE_MA and touched and clv(today) >= 0.5:
                detail = {"이평선": n, "이평선 값": round(float(ma)), "이평선 이격": round(gap, 1)}
                if ep:
                    i = len(df) - 1 - ep
                    detail |= {"EP 날짜": df.index[i].strftime("%Y-%m-%d"),
                               "EP 상승률": round(float(df["close"].iloc[i] / df["close"].iloc[i - 1] - 1) * 100, 1),
                               "EP 거래량배수": round(float(df["volume"].iloc[i] / vol50s.iloc[i - 1]), 1)}
                out.append({"method": "쿨라메기", "setup": f"{n} 눌림" + (" (EP 후)" if ep else ""), "kind": "눌림",
                            "pivot": float(today["close"]), "stop": float(min(df["low"].iloc[-3:].min(), ma * 0.98)),
                            "detail": detail})
                break
    # 하이타이트 플래그: 강한 상승 후 얕은 깃발
    h = df.iloc[:-1]
    for fd in range(C.HTF_FLAG_DAYS[0], C.HTF_FLAG_DAYS[1] + 1):
        flag = h.iloc[-fd:]; pole = h.iloc[-fd - C.HTF_RUN[1]:-fd]
        if len(pole) < 10:
            break
        run = (pole["high"].max() / pole["low"].min() - 1) * 100
        fdepth = (1 - flag["low"].min() / flag["high"].max()) * 100
        if run >= C.HTF_RUN[0] and fdepth <= C.HTF_FLAG_MAX_DEPTH and flag["high"].max() <= pole["high"].max() * 1.02 \
                and adr_pct(flag, min(5, fd)) < adr_pct(pole, 10):
            pivot = float(flag["high"].max())
            kind = _trigger(today, pivot, vol50s.iloc[-2])
            if kind:
                out.append({"method": "쿨라메기", "setup": f"플래그 {kind}", "kind": kind, "pivot": pivot,
                            "stop": float(flag["low"].iloc[-5:].min()),
                            "detail": {"선행상승": round(run, 1), "깃발깊이": round(fdepth, 1), "깃발일수": fd}})
            break
    return out


# ---------------- 와인스타인 ----------------
def weinstein(df: pd.DataFrame, vol20: float, mrs: float | None, mrs_prev: float | None) -> dict | None:
    """스테이지 2 돌파: 횡보(1단계) 베이스 상단을 30주선 위에서, 직전 한 달 평균의 2배 거래량으로 넘는 자리.

    30주선 = 150일선. 30주선이 내려가는 중이면 제외. 맨스필드 RS(지수 대비 52주 평균)가 0 위이거나 0 위로 올라서는 중.
    """
    c = df["close"]; ma150 = sma(c, 150)
    if pd.isna(ma150.iloc[-22]) or ma150.iloc[-1] < ma150.iloc[-22] * 0.995:
        return None
    if mrs is None or not (mrs > 0 or (mrs_prev is not None and mrs > mrs_prev and mrs > -0.05)):
        return None
    h = df.iloc[:-1]
    base = h.iloc[-C.WS_BASE_DAYS:]
    res = float(base["high"].max()); blo = float(base["low"].min())
    depth = (1 - blo / res) * 100
    if depth > C.WS_BASE_MAX_DEPTH or blo > float(ma150.iloc[-2]) * C.WS_NEAR_MA:
        return None
    today = df.iloc[-1]
    if today["close"] <= ma150.iloc[-1]:
        return None
    kind = _trigger(today, res, vol20, C.WS_VOL)
    if not kind:
        return None
    return {"method": "와인스타인", "setup": f"2단계 돌파{'' if kind == '돌파' else ' 대기'}", "kind": kind,
            "pivot": res, "stop": float(base["low"].iloc[-15:].min()),
            "detail": {"베이스일수": C.WS_BASE_DAYS, "깊이": round(depth, 1), "30주선": round(float(ma150.iloc[-1])),
                       "30주선 기울기": round(float(ma150.iloc[-1] / ma150.iloc[-22] - 1) * 100, 1),
                       "맨스필드 RS": round(mrs * 100, 1)}}


# ---------------- 터틀 ----------------
def turtle(df: pd.DataFrame) -> dict | None:
    """시스템 2: 종가가 직전 55일 최고가를 넘으면 진입, 손절은 진입가 - 2N (N = 20일 ATR). 거래량 조건 없음."""
    h = df.iloc[:-1]
    hi = float(h["high"].iloc[-C.TURTLE_DAYS:].max())
    today = df.iloc[-1]
    if today["close"] <= hi:
        return None
    n = float(atr(df, C.TURTLE_ATR).iloc[-1])
    return {"method": "터틀", "setup": f"{C.TURTLE_DAYS}일 신고가 돌파", "kind": "돌파", "pivot": hi,
            "stop": float(today["close"] - C.TURTLE_STOP_N * n), "detail": {"55일 고가": round(hi), "N": round(n)}}
