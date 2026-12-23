"""세 대가의 셋업 판정. 패턴은 '어제까지' 봉으로 만들고 오늘 종가로 돌파를 본다."""
from __future__ import annotations

import pandas as pd

from . import config as C
from .indicators import adr_pct, atr, clv, sma, vcp, zigzag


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


def ck(label: str, value: str, ok: bool | None) -> dict:
    """조건 한 줄. status: pass(통과) / fail(실패) / unknown(모름, 통과로 치지 않음)."""
    return {"label": label, "value": value, "status": "unknown" if ok is None else "pass" if ok else "fail"}


def _w(x: float) -> str:
    return f"{x:,.0f}"


def trigger_checks(today: pd.Series, pivot: float, vol_base: float, kind: str,
                   vol_mult: float = C.BREAKOUT_VOL, vol_name: str = "50일 평균") -> list[dict]:
    """_trigger가 본 조건을 실제 숫자로. 기준선은 오늘 봉을 뺀 직전 봉까지의 고가."""
    close = float(today["close"])
    if kind == "대기":
        dist = (close / pivot - 1) * 100
        return [ck("기준선 = 오늘 봉 뺀 직전 봉까지 고가", _w(pivot), True),
                ck(f"종가가 기준선 {C.PRE_BREAKOUT_MIN:g}~0% 안", f"기준선 대비 {dist:+.1f}%",
                   C.PRE_BREAKOUT_MIN <= dist <= 0)]
    th = pivot * (1 + C.BREAKOUT_BUFFER)
    vr = float(today["volume"] / vol_base) if vol_base else None
    cl = clv(today)
    return [ck("기준선 = 오늘 봉 뺀 직전 봉까지 고가", _w(pivot), True),
            ck(f"확정 종가 > 기준선 +{C.BREAKOUT_BUFFER * 100:g}%", f"종가 {_w(close)} vs {_w(th)}", close > th),
            ck(f"거래량 ≥ {vol_name} × {vol_mult:g}", f"{vr:.1f}배" if vr else "미확인", None if vr is None else vr >= vol_mult),
            ck(f"종가가 당일 범위 위쪽 (CLV ≥ {C.BREAKOUT_CLV:g})", f"CLV {cl:.2f}", cl >= C.BREAKOUT_CLV),
            ck("기준선 +5% 이내 (추격 아님)", f"기준선 대비 {(close / pivot - 1) * 100:+.1f}%", close <= pivot * 1.05)]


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
    cs = v["contractions"]
    dry = float(df["volume"].iloc[-6:-1].mean() / vol50) if vol50 else None
    checks = [ck(f"수축 2회 이상, 갈수록 얕게 (첫 ≤{C.MAX_FIRST_DEPTH:g}%, 마지막 ≤{C.MAX_LAST_DEPTH:g}%)",
                 " → ".join(f"{x:.1f}%" for x in cs), True),
              ck(f"마지막 5일 거래량 < 50일 평균 × {C.VCP_DRYUP:g}", f"{dry:.2f}배" if dry else "미확인",
                 None if dry is None else dry < C.VCP_DRYUP)] + trigger_checks(df.iloc[-1], v["pivot"], vol50, kind)
    return {"method": "미너비니", "setup": f"VCP {kind}", "kind": kind, "pivot": v["pivot"],
            "stop": v["last_low"], "checks": checks, "detail": {"수축": v["contractions"], "베이스일수": v["base_days"],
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
    prior = (lip / float(pre.min()) - 1) * 100
    checks = [ck(f"컵 전 선행 상승 ≥ {C.CUP_PRIOR_RUN:g}%", f"+{prior:.0f}%", True),
              ck(f"컵 깊이 {C.CUP_DEPTH[0]:g}~{C.CUP_DEPTH[1]:g}%", f"{depth:.1f}%", True),
              ck(f"컵 기간 ≥ {C.CUP_MIN_DAYS}일", f"{ri - li}일", True),
              ck(f"손잡이 깊이 ≤ {C.HANDLE_MAX_DEPTH:g}%, 컵 위쪽 절반", f"{hdepth:.1f}%", True),
              ck("손잡이 저점이 50일선 위", f"저점 {_w(hlow)} vs 50일선 {_w(float(sma(h['close'], 50).iloc[-1]))}", True)] \
        + trigger_checks(df.iloc[-1], rlip, vol50, kind)
    return {"method": "오닐", "setup": f"컵핸들 {kind}", "kind": kind, "pivot": rlip, "stop": hlow, "checks": checks,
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
    checks = [ck(f"베이스 전 선행 상승 ≥ {C.PRIOR_RUN_MIN:g}%", f"+{(pivot / pre.min() - 1) * 100:.0f}%", True),
              ck(f"횡보 ≥ {C.FLAT_MIN_DAYS}일, 고저폭 ≤ {C.FLAT_MAX_DEPTH:g}%", f"{days}일 · {depth:.1f}%", True)] \
        + trigger_checks(df.iloc[-1], pivot, vol50, kind)
    return {"method": "오닐", "setup": f"플랫베이스 {kind}", "kind": kind, "pivot": pivot, "checks": checks,
            "stop": float(base["low"].iloc[-10:].min()),  # 베이스 최근 2주 저점
            "detail": {"베이스일수": days, "깊이": round(depth, 1)}}


# ---------------- 오닐 연구용 (C.RESEARCH_SETUPS) ----------------
def three_weeks_tight(df: pd.DataFrame, vol50: float) -> dict | None:
    """3주 타이트: 끝난 주봉 종가 3개가 1.5% 안에 모임 (그 전에 +20% 이상 상승). 피벗 = 3주 고가, 손절 = 3주 저가."""
    h = df.iloc[:-1]
    if len(h) < 90:
        return None
    wk = h["close"].resample("W-FRI")
    w = pd.DataFrame({"close": wk.last(), "high": h["high"].resample("W-FRI").max(),
                      "low": h["low"].resample("W-FRI").min()}).dropna()
    this_week = df.index[-1].to_period("W-FRI").end_time.normalize()
    w = w[w.index < this_week]                          # 오늘이 든 주(덜 끝남)는 빼고
    if len(w) < C.TWT_WEEKS + 1:
        return None
    t3 = w.iloc[-C.TWT_WEEKS:]
    rng = (t3["close"].max() / t3["close"].min() - 1) * 100
    if rng > C.TWT_RANGE:
        return None
    start = h.index.searchsorted(t3.index[0] - pd.Timedelta(days=6))
    pre = h["close"].iloc[max(0, start - 60):start]
    if len(pre) < 30:
        return None
    run = (float(t3["close"].iloc[0]) / float(pre.min()) - 1) * 100
    if run < C.TWT_PRIOR_RUN:
        return None
    pivot, stop = float(t3["high"].max()), float(t3["low"].min())
    kind = _trigger(df.iloc[-1], pivot, vol50)
    if not kind:
        return None
    checks = [ck(f"주봉 종가 {C.TWT_WEEKS}개가 {C.TWT_RANGE:g}% 안", f"{rng:.2f}%", True),
              ck(f"그 전 60일 저점 대비 +{C.TWT_PRIOR_RUN:g}% 이상", f"+{run:.0f}%", True)] \
        + trigger_checks(df.iloc[-1], pivot, vol50, kind)
    return {"method": "오닐", "setup": f"3주 타이트 {kind}", "kind": kind, "pivot": pivot, "stop": stop,
            "checks": checks, "detail": {"폭": round(rng, 2), "선행상승": round(run, 1)}}


def double_bottom(df: pd.DataFrame, vol50: float) -> dict | None:
    """쌍바닥(W): 고점A → 저점B → 고점C → 저점D(B를 살짝 깨거나 비슷) → 반등. 피벗 = 가운데 고점 C,
    손절 = 최근 10일 저점 (D까지는 보통 8%를 넘어서). 그 전에 +20% 이상 상승."""
    h = df.iloc[:-1]
    win = h.iloc[-140:]
    pts = zigzag(win, C.DB_ZIGZAG)
    if len(pts) < 5 or pts[-1][1] != "H":
        return None
    (ai, at, a), (bi, bt, b), (ci, ct, cc), (di, dt, d) = pts[-5:-1]
    if (at, bt, ct, dt) != ("H", "L", "H", "L"):
        return None
    depth = (1 - b / a) * 100
    if not (C.DB_DEPTH[0] <= depth <= C.DB_DEPTH[1]) or cc > a:
        return None
    if not (b * (1 - C.DB_UNDERCUT / 100) <= d <= b * 1.01):
        return None
    if di - ai < C.DB_MIN_DAYS or len(win) - 1 - di < 3:
        return None
    a_pos = len(h) - len(win) + ai
    pre = h["close"].iloc[max(0, a_pos - 60):a_pos]
    if len(pre) < 30 or (a / float(pre.min()) - 1) * 100 < C.PRIOR_RUN_MIN:
        return None
    pivot = float(cc)
    stop = float(h["low"].iloc[-10:].min())
    kind = _trigger(df.iloc[-1], pivot, vol50)
    if not kind:
        return None
    checks = [ck(f"첫 바닥 깊이 {C.DB_DEPTH[0]:g}~{C.DB_DEPTH[1]:g}%", f"{depth:.1f}%", True),
              ck("둘째 바닥이 첫 바닥 근처·살짝 아래", f"{(d / b - 1) * 100:+.1f}%", True),
              ck(f"W 기간 ≥ {C.DB_MIN_DAYS}일", f"{di - ai}일", True)] + trigger_checks(df.iloc[-1], pivot, vol50, kind)
    return {"method": "오닐", "setup": f"쌍바닥 {kind}", "kind": kind, "pivot": pivot, "stop": stop, "checks": checks,
            "detail": {"깊이": round(depth, 1), "언더컷": round((d / b - 1) * 100, 1), "기간": di - ai}}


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
                    "stop": float(today["low"]), "cap_stop": True,
                    "checks": [ck(f"전일 대비 +{C.EP_GAIN:g}% 이상", f"{(today['close'] / df['close'].iloc[-2] - 1) * 100:+.1f}%", True),
                               ck(f"거래량 ≥ 50일 평균 × {C.EP_VOL:g}", f"{float(today['volume'] / vol50s.iloc[-2]):.1f}배", True)],
                    "detail": {"상승률": round((today["close"] / df["close"].iloc[-2] - 1) * 100, 1),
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
                checks = [ck("주도 모멘텀주 또는 최근 EP", "주도주" if leader else f"EP {ep}봉 전", True),
                          ck("정배열 (10일선 > 20일선)", f"{_w(ma10.iloc[-1])} > {_w(ma20.iloc[-1])}", True),
                          ck("20일선 5일 전보다 위", f"{_w(ma20.iloc[-6])} → {_w(ma20.iloc[-1])}", True),
                          ck(f"최근 3일 저가가 {n} +1% 안까지 내려옴", f"3일 최저 {_w(df['low'].iloc[-3:].min())} · {n} {_w(ma)}", True),
                          ck(f"종가가 {n} 위 0~{C.PULLBACK_MAX_ABOVE_MA:g}%", f"{gap:+.1f}%", True),
                          ck("종가가 당일 범위 절반 위 (CLV ≥ 0.5)", f"CLV {clv(today):.2f}", True)]
                out.append({"method": "쿨라메기", "setup": f"{n} 눌림" + (" (EP 후)" if ep else ""), "kind": "눌림", "checks": checks,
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
                checks = [ck(f"깃대: {C.HTF_RUN[1]}봉 안 +{C.HTF_RUN[0]:g}% 이상", f"+{run:.0f}%", True),
                          ck(f"깃발 깊이 ≤ {C.HTF_FLAG_MAX_DEPTH:g}% ({fd}일)", f"{fdepth:.1f}%", True),
                          ck("깃발 변동폭 < 깃대 변동폭", f"ADR {adr_pct(flag, min(5, fd)):.1f}% < {adr_pct(pole, 10):.1f}%", True)] \
                    + trigger_checks(today, pivot, float(vol50s.iloc[-2]), kind)
                out.append({"method": "쿨라메기", "setup": f"플래그 {kind}", "kind": kind, "pivot": pivot, "checks": checks,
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
    checks = [ck("30주선(150일) 한 달 전보다 꺾이지 않음", f"{(ma150.iloc[-1] / ma150.iloc[-22] - 1) * 100:+.1f}%", True),
              ck("맨스필드 RS 0 위이거나 오르는 중", f"{mrs * 100:+.1f}%", True),
              ck(f"베이스 {C.WS_BASE_DAYS}일 고저폭 ≤ {C.WS_BASE_MAX_DEPTH:g}%", f"{depth:.1f}%", True),
              ck("베이스 저점이 30주선 +10% 안 (1단계 횡보)", f"저점 {_w(blo)}", True),
              ck("종가가 30주선 위", f"{_w(float(today['close']))} > {_w(float(ma150.iloc[-1]))}", True)] \
        + trigger_checks(today, res, vol20, kind, C.WS_VOL, "직전 20일 평균")
    return {"method": "와인스타인", "setup": f"2단계 돌파{'' if kind == '돌파' else ' 대기'}", "kind": kind,
            "pivot": res, "stop": float(base["low"].iloc[-15:].min()), "checks": checks,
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
    checks = [ck(f"기준선 = 오늘 봉 뺀 직전 {C.TURTLE_DAYS}일 최고가", _w(hi), True),
              ck("확정 종가 > 기준선 (거래량은 안 봄)", f"종가 {_w(float(today['close']))}", True)]
    return {"method": "터틀", "setup": f"{C.TURTLE_DAYS}일 신고가 돌파", "kind": "돌파", "pivot": hi, "checks": checks,
            "stop": float(today["close"] - C.TURTLE_STOP_N * n), "detail": {"55일 고가": round(hi), "N": round(n)}}
