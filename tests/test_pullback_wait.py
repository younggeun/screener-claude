"""1.3.1 눌림 대기: 다른 조건은 통과하고 손절폭만 8%를 넘은 돌파·눌림은 관심에 '눌림 대기'로 (픽 아님, 승률 제외).
그리고 걸러진 이유에 적는 손절폭이 실제 검사값과 같은지 (글로벌텍스프리 '4.0% (3~8% 밖)' 회귀)."""
import numpy as np
import pandas as pd

from screener import config as C
from screener import patterns, scan, track

META = {"name": "테스트", "market": "KOSPI", "mcap_eok": 1000}


def _df(n=300):
    idx = pd.bdate_range("2025-10-01", periods=n)
    c = np.linspace(60, 100, n)                   # 52주 고점 근처 상승 추세
    return pd.DataFrame({"open": c, "high": c * 1.005, "low": c * 0.995, "close": c, "volume": 1e6}, index=idx)


def _ctx(df):
    return {"rs": {"000001": 95}, "leaders": {"000001"}, "regimes": {"KOSPI": {"size": 0.5}},
            "index": {"KOSPI": df}}


def _patch(monkeypatch, setups):
    monkeypatch.setattr(patterns, "kullamagi", lambda *a, **k: list(setups))
    for f in ("minervini_vcp", "cup_with_handle", "flat_base", "weinstein", "turtle"):
        monkeypatch.setattr(patterns, f, lambda *a, **k: None)


def _brk(stop, pivot=99.0):
    return {"method": "터틀", "setup": "55일 신고가 돌파", "kind": "돌파", "pivot": pivot, "stop": stop}


def test_stop_only_breakout_becomes_pullback_wait(monkeypatch):
    df = _df()
    close = float(df["close"].iloc[-1])
    _patch(monkeypatch, [_brk(stop=90.0, pivot=96.0)])      # 손절폭 ≈ 10.5% (8% 초과), 다른 조건은 통과
    ctx = _ctx(df)
    s = scan.analyse("000001", META, df, ctx, pullback=True)
    assert s is not None and s["action"] == "눌림 대기" and scan.kinds(s) == ["눌림 대기"]
    z = s["pullback"]
    stop = 90.0 * 0.995
    assert z["stop_pct_now"] > C.MAX_STOP_PCT and z["stop"] == round(stop)
    assert z["high"] == int(stop / 0.92) and z["low"] == 96 and z["floor"] == "돌파 기준선"   # 위 끝 = 손절폭 8%, 아래 끝 = 기준선
    assert z["low"] < z["high"] < close
    assert C.MIN_STOP_PCT <= s["risk"]["stop_pct"] <= C.MAX_STOP_PCT and s["risk"]["entry"] == z["high"]
    assert "below" not in ctx                                # 기준 미달 목록엔 안 감
    # 기본값(백테스트·연구)은 예전처럼 걸러짐
    ctx2 = _ctx(df)
    assert scan.analyse("000001", META, df, ctx2) is None
    assert ctx2["below"]["000001"]["reasons"][0].startswith("손절폭 10.")


def test_too_deep_or_below_pivot_is_not_a_wait(monkeypatch):
    df = _df()
    _patch(monkeypatch, [_brk(stop=80.0)])                   # 손절폭 20%: 8%까지 오려면 기준선 아래로 빠져야 함
    ctx = _ctx(df)
    assert scan.analyse("000001", META, df, ctx, pullback=True) is None
    assert ctx["below"]["000001"]["reasons"][0].startswith("손절폭 20.")
    _patch(monkeypatch, [{"method": "쿨라메기", "setup": "10일선 눌림", "kind": "눌림", "pivot": 100.0, "stop": 82.0}])
    assert scan.analyse("000001", META, df, _ctx(df), pullback=True) is None   # 구간 위 끝이 종가에서 5% 넘게 아래


def test_waiting_setup_is_never_a_pullback_wait(monkeypatch):
    df = _df()
    _patch(monkeypatch, [{"method": "쿨라메기", "setup": "플래그 대기", "kind": "대기", "pivot": 104.0, "stop": 95.0}])
    ctx = _ctx(df)
    assert scan.analyse("000001", META, df, ctx, pullback=True) is None   # 아직 안 넘은 셋업은 눌림 자리가 없음


def test_stop_reason_uses_the_checked_value(monkeypatch):
    """대기 셋업: 종가 기준 손절폭은 4%라도 실제 검사는 피벗 +0.5% 진입가 기준. 이유에 검사값을 적는다."""
    df = _df()
    close = float(df["close"].iloc[-1])
    x = {"method": "쿨라메기", "setup": "플래그 대기", "kind": "대기", "pivot": 104.0, "stop": close * 0.96}
    _patch(monkeypatch, [x])
    ctx = _ctx(df)
    assert scan.analyse("000001", META, df, ctx) is None
    why = ctx["below"]["000001"]["reasons"][0]
    _, _, checked = scan.stop_math(x, close)
    assert checked > C.MAX_STOP_PCT
    assert why.startswith(f"손절폭 {checked:.1f}%") and "진입가 105 기준" in why and "4.0%" not in why


def test_reason_picks_the_setup_closest_to_range():
    close = 100.0
    xs = [_brk(stop=80.0), _brk(stop=91.0)]
    assert scan.stop_reason(xs, close).startswith("손절폭 9.5%")


def _slim(code, score, pullback=None):
    s = {"code": code, "name": code, "market": "KOSPI", "close": 100.0, "main_setup": "55일 신고가 돌파", "methods": ["터틀"],
         "action": "눌림 대기" if pullback else "돌파", "rs": 90, "setups": [{"kind": "돌파"}],
         "risk": {"entry": 96, "stop": 88, "stop_pct": 8.0}, "score": {"total": score, "grade": "B"},
         "evidence": {"summary": ""}}
    if pullback:
        s["pullback"] = pullback
    return s


ZONE = {"low": 94, "high": 96, "floor": "돌파 기준선", "stop": 88, "stop_pct_now": 11.6, "dist_pct": -4.0,
        "setup": "55일 신고가 돌파", "method": "터틀", "trigger": "돌파"}


def test_watch_merges_waits_by_score_and_track_skips_them():
    cands = [_slim(f"{i:06d}", 90 - i) for i in range(12)]   # 0~9 픽, 10·11 관심
    w = _slim("900001", 85.5, ZONE)
    watch = scan.watch_list(cands, [w])
    assert [x["code"] for x in watch] == ["900001", "000010", "000011"]
    assert watch[0]["kinds"] == ["눌림 대기"] and watch[0]["pullback"] == ZONE
    rep = {"date": "2026-12-18", "picks": cands[:10], "watch": watch}
    got = list(track._cands(rep))
    assert {c["tier"] for c in got if c["code"] == "900001"} == set()          # 승률 집계에 안 들어감
    assert sum(c["tier"] == "픽" for c in got) == 10 and sum(c["tier"] == "관심" for c in got) == 2


def test_telegram_and_mcp_show_the_zone():
    from kis.brief import breakouts, pullback_waits, telegram_text
    from kis_mcp import screener as ms
    w = _slim("028050", 80, ZONE) | {"name": "삼성E&A", "kinds": ["눌림 대기"]}
    rep = {"date": "2026-12-18", "picks": [], "watch": [w], "regime": {}}
    assert breakouts(rep) == [] and len(pullback_waits(rep)) == 1
    t = telegram_text(rep, None, "")
    assert "눌림 대기 1" in t and "눌림 진입 94~96" in t and "지금 손절 −11.6%" in t
    row = ms.pick_row(rep, w, 1)
    assert row["kinds"] == ["눌림 대기"] and "94~96 눌림 진입" in row["pullback_wait"]
