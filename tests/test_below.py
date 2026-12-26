"""1.3 기준 미달 목록: 셋업은 있었지만 걸러진 종목을 이유와 함께 남긴다 (매수 대상 아님)."""
import numpy as np
import pandas as pd

from screener import patterns, scan


def _df(n=300, last=80.0):
    idx = pd.bdate_range("2025-10-01", periods=n)
    c = np.linspace(100, last, n)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)


def _ctx(df):
    return {"rs": {"000001": 90}, "leaders": {"000001"}, "regimes": {"KOSPI": {"size": 0.5}},
            "index": {"KOSPI": df}}


def _patch(monkeypatch, setups):
    monkeypatch.setattr(patterns, "kullamagi", lambda *a, **k: list(setups))
    monkeypatch.setattr(patterns, "minervini_vcp", lambda *a, **k: None)
    monkeypatch.setattr(patterns, "cup_with_handle", lambda *a, **k: None)
    monkeypatch.setattr(patterns, "flat_base", lambda *a, **k: None)
    monkeypatch.setattr(patterns, "weinstein", lambda *a, **k: None)
    monkeypatch.setattr(patterns, "turtle", lambda *a, **k: None)


META = {"name": "테스트", "market": "KOSPI", "mcap_eok": 1000}


def test_dropped_setup_goes_to_below(monkeypatch):
    df = _df()
    _patch(monkeypatch, [{"method": "쿨라메기", "setup": "20일선 눌림 (EP 후)", "kind": "눌림", "pivot": 80.0, "stop": 77.0}])
    ctx = _ctx(df)
    assert scan.analyse("000001", META, df, ctx) is None
    b = ctx["below"]["000001"]
    assert b["setups"] == ["20일선 눌림 (EP 후)"] and b["reasons"] == ["20일선 눌림 제외"]
    assert b["methods"] == ["쿨라메기"] and "score" not in b and "risk" not in b


def test_far_from_high_goes_to_below(monkeypatch):
    df = _df(last=60.0)   # 52주 고점에서 40% 아래
    _patch(monkeypatch, [{"method": "쿨라메기", "setup": "플래그 돌파", "kind": "돌파", "pivot": 60.0, "stop": 57.0}])
    ctx = _ctx(df)
    assert scan.analyse("000001", META, df, ctx) is None
    assert ctx["below"]["000001"]["reasons"][0].startswith("52주 고점 대비 -3")


def test_no_setup_is_not_below(monkeypatch):
    df = _df()
    _patch(monkeypatch, [])
    ctx = _ctx(df)
    assert scan.analyse("000001", META, df, ctx) is None
    assert "below" not in ctx and ctx["why"]["000001"] == "오늘 셋업 없음"


def test_exit_rule_and_bear_warning_reach_telegram_and_mcp():
    from kis.brief import telegram_text
    from kis_mcp import screener as ms
    p = {"code": "000001", "name": "테스트", "market": "KOSPI", "main_setup": "플래그 돌파", "setups": [{"kind": "돌파"}],
         "score": {"total": 80, "grade": "A"}, "exit_ma10": 10000, "bear_market": True,
         "risk": {"entry": 11000, "stop": 10400, "stop_pct": 5.4, "target_2r": 12200, "target_3r": 12800, "position_pct": 5}}
    t = telegram_text({"date": "2026-12-17", "picks": [p], "watch": [], "regime": {}}, None, "")
    assert "진입 11,000 · 손절 10,400" in t and "하락장" in t and "2R 12,200" not in t
    r = ms._risk(p)
    assert "10일선(10,000)" in r["exit"] and "200일선 아래" in r["warning"] and r["target_2r"] == 12200


def test_track_exit10_scores_r():
    from screener import track
    idx = pd.bdate_range("2026-11-02", periods=40)
    up = np.r_[np.linspace(100, 130, 30), np.linspace(128, 110, 10)]
    df = pd.DataFrame({"open": up, "high": up * 1.01, "low": up * 0.995, "close": up, "volume": 1e6}, index=idx)
    res = track.follow(df, idx[25].strftime("%Y-%m-%d"), "돌파", 0, 110.0)
    assert "r10" in res and res["exit10_why"] == "10일선 이탈" and -1 < res["r10"] < 0 and res["status"] == "패"   # 10일선에서 먼저 나와 손절(−1R)보다 덜 잃음
    st = track.stats([res | {"status": res["status"]}])
    assert st["n10"] == 1 and st["sum_r10"] == res["r10"]


def test_regime_halves_size_below_200ma():
    from screener.regime import regime
    idx = pd.bdate_range("2025-01-01", periods=300)
    c = np.r_[np.linspace(100, 160, 200), np.linspace(160, 110, 80), np.linspace(110, 125, 20)]
    df = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)
    g = regime(df, 50.0)
    assert g["below200"] and g["size"] in (0.0, 0.25, 0.5 * 0.5) and any("200일선 아래" in r for r in g["reasons"]) == (g["size"] > 0)
