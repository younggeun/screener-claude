"""1.3.2 주도주 ATR 손절: 주도주 + RS 90 이상 + 트렌드 템플릿 8/8 의 돌파는 구조 손절이 8%를 넘으면 1.5 ATR 손절로.
3~8% 안이면 돌파 당일 픽 후보 (승률도 그 손절로), 아니면 눌림 대기."""
import numpy as np
import pandas as pd

from screener import config as C
from screener import patterns, scan, track
from screener.indicators import atr

META = {"name": "테스트", "market": "KOSPI", "mcap_eok": 1000}


def _df(spread=0.025, n=300):
    idx = pd.bdate_range("2025-10-01", periods=n)
    c = np.linspace(60, 100, n)
    return pd.DataFrame({"open": c, "high": c * (1 + spread), "low": c * (1 - spread), "close": c, "volume": 1e6}, index=idx)


def _ctx(df, rs=95, leader=True):
    return {"rs": {"000001": rs}, "leaders": {"000001"} if leader else set(), "regimes": {"KOSPI": {"size": 0.5}},
            "index": {"KOSPI": df}}


def _patch(monkeypatch, setups, tt=8):
    monkeypatch.setattr(patterns, "trend_template", lambda *a, **k: [True] * tt + [False] * (8 - tt))
    monkeypatch.setattr(patterns, "kullamagi", lambda *a, **k: list(setups))
    for f in ("minervini_vcp", "cup_with_handle", "flat_base", "weinstein", "turtle"):
        monkeypatch.setattr(patterns, f, lambda *a, **k: None)


BRK = {"method": "터틀", "setup": "55일 신고가 돌파", "kind": "돌파", "pivot": 96.0, "stop": 90.0}   # 구조 손절 ≈ 10.5%


def test_leader_breakout_uses_atr_stop_and_is_a_pick_candidate(monkeypatch):
    df = _df()
    _patch(monkeypatch, [BRK])
    s = scan.analyse("000001", META, df, _ctx(df), pullback=True)
    n = float(atr(df, C.ATR_STOP_DAYS).iloc[-1])
    r = s["risk"]
    assert not s.get("pullback") and s["action"] == "돌파"
    assert r["stop_basis"] == "1.5 ATR" and r["stop"] == round(100 - 1.5 * n) and C.MIN_STOP_PCT <= r["stop_pct"] <= C.MAX_STOP_PCT
    assert r["struct_stop_pct"] > C.MAX_STOP_PCT and r["struct_stop"] == round(90.0 * 0.995)
    s["score"] = scan.score(s | {"fund": {}, "inst": {}})
    from screener import evidence
    plan = {i["label"]: i["value"] for i in evidence.plan_items(s | {"exit_ma10": 95}, {"state": "공격", "size": 1.0})}
    assert "1.5 ATR 손절" in plan["손절"] and "구조 손절 90" in plan["손절"]
    assert "(1.5 ATR)" in evidence.summary(s, [{"ok": True}] * 8)
    got = list(track._cands({"date": "x", "picks": [s], "watch": []}))
    assert got[0]["stop"] == r["stop"] and got[0]["stop_basis"] == "1.5 ATR"     # 승률 R도 ATR 손절 기준


def test_not_eligible_falls_back_to_pullback_wait(monkeypatch):
    df = _df()
    for kw, tt in (({"rs": 85}, 8), ({"leader": False}, 8), ({}, 7)):
        _patch(monkeypatch, [BRK], tt=tt)
        s = scan.analyse("000001", META, df, _ctx(df, **kw), pullback=True)
        assert s is not None and s.get("pullback") and s["risk"]["stop_basis"] == "구조", (kw, tt)


def test_atr_stop_too_wide_or_tight_falls_back(monkeypatch):
    _patch(monkeypatch, [BRK])
    wide = _df(spread=0.04)                                 # 1.5 ATR ≈ 12% → 8% 초과
    s = scan.analyse("000001", META, wide, _ctx(wide), pullback=True)
    assert s is not None and s.get("pullback")
    tight = _df(spread=0.005)                               # 1.5 ATR ≈ 1.5% → 3% 미만
    s = scan.analyse("000001", META, tight, _ctx(tight), pullback=True)
    assert s is not None and s.get("pullback")


def test_only_breakouts_and_only_nightly_scan(monkeypatch):
    df = _df()
    _patch(monkeypatch, [{"method": "쿨라메기", "setup": "10일선 눌림", "kind": "눌림", "pivot": 100.0, "stop": 90.0}])
    s = scan.analyse("000001", META, df, _ctx(df), pullback=True)
    assert s is None or s.get("pullback")                  # 눌림 셋업엔 ATR 대체 없음
    _patch(monkeypatch, [BRK])
    assert scan.analyse("000001", META, df, _ctx(df)) is None   # 백테스트·연구(기본값)는 예전 그대로
