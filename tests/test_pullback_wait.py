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
    assert z["high"] == int(stop / 0.92) and z["low"] == 95 and z["floor"].startswith("돌파 기준선 96")   # 위 끝 = 손절폭 8%, 아래 끝 = 기준선 −2%
    assert z["since"] == df.index[-1].strftime("%Y-%m-%d") and z["stop_struct"] == 90.0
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


def _carry_df(closes):
    """_df() 뒤에 며칠 이어 붙임 (종가 = 지정값, 고저 ±0.3%)."""
    df = _df()
    idx = pd.bdate_range(df.index[-1] + pd.Timedelta(days=1), periods=len(closes))
    c = np.array(closes, float)
    add = pd.DataFrame({"open": c, "high": c * 1.003, "low": c * 0.997, "close": c, "volume": 1e6}, index=idx)
    return df, pd.concat([df, add])


def _zone(monkeypatch, df):
    _patch(monkeypatch, [_brk(stop=90.0, pivot=96.0)])
    return scan.analyse("000001", META, df, _ctx(df), pullback=True)["pullback"]


def test_wait_becomes_pick_candidate_when_price_enters_zone(monkeypatch):
    df0, df = _carry_df([98.5, 96.5])                     # 다음 날 98.5(아직 위), 그다음 96.5 (구간 95~97 안)
    z = _zone(monkeypatch, df0)
    _patch(monkeypatch, [])                               # 오늘은 새 신호 없음
    ctx = _ctx(df) | {"carry": {"000001": z}}
    s = scan.analyse("000001", META, df, ctx, pullback=True)
    assert s is not None and not s.get("pullback") and s["action"] == "눌림"     # 픽 후보 (보통 셋업처럼 점수)
    assert s["main_setup"] == "눌림 진입 (55일 신고가 돌파)" and s["methods"] == ["터틀"]
    assert C.MIN_STOP_PCT <= s["risk"]["stop_pct"] <= C.MAX_STOP_PCT and s["risk"]["stop"] == z["stop"]
    s["score"] = scan.score(s | {"fund": {}, "inst": {}})
    rep = {"date": "x", "picks": [s], "watch": []}
    assert [c["kind"] for c in track._cands(rep)] == ["눌림"]                    # 픽이 되면 승률에 들어감


def test_wait_carries_while_above_zone_and_ends_on_stop_or_failure(monkeypatch):
    df0, df = _carry_df([98.5])
    z = _zone(monkeypatch, df0)
    _patch(monkeypatch, [])
    s = scan.analyse("000001", META, df, _ctx(df) | {"carry": {"000001": z}}, pullback=True)
    assert s["pullback"]["since"] == z["since"] and s["pullback"]["low"] == z["low"] and s["pullback"]["high"] == z["high"]
    assert s["pullback"]["setup"] == "55일 신고가 돌파"                         # 원래 셋업 이름 유지
    _, df_fail = _carry_df([93.0])                        # 구간 아래 = 돌파 실패
    assert scan.analyse("000001", META, df_fail, _ctx(df_fail) | {"carry": {"000001": z}}, pullback=True) is None
    _, df_stop = _carry_df([88.0, 96.0])                  # 손절가에 닿은 뒤 구간 복귀 → 끝
    assert scan.analyse("000001", META, df_stop, _ctx(df_stop) | {"carry": {"000001": z}}, pullback=True) is None
    _, df_old = _carry_df([98.5] * (C.PULLBACK_WAIT_DAYS + 1))
    assert scan.analyse("000001", META, df_old, _ctx(df_old) | {"carry": {"000001": z}}, pullback=True) is None


def test_carry_from_previous_report():
    z = dict(ZONE, stop_struct=88.4, since="2026-12-18")
    prev = {"watch": [_slim("900001", 80, z), _slim("900002", 80, ZONE), _slim("000001", 80)]}
    assert scan.carry_from(prev) == {"900001": z} and scan.carry_from(None) == {}
