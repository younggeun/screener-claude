"""종목별 레벨 파일 (docs/specs/levels.md) — 테스트 먼저."""
import json

import numpy as np
import pandas as pd
import pytest

from screener import levels as L


def _zig(n=1300, seed=1, start=10000.0):
    """오르내리는 합성 일봉 (스윙이 생기도록 사인파 + 추세 + 잡음)."""
    rng = np.random.default_rng(seed)
    t = np.arange(n)
    c = start * (1 + 0.15 * np.sin(t / 9) + 0.25 * np.sin(t / 61) + 0.0002 * t) + rng.normal(0, start * 0.004, n)
    o = np.r_[c[0], c[:-1]]
    hi = np.maximum(o, c) * 1.01
    lo = np.minimum(o, c) * 0.99
    v = 1e5 + 5e4 * (1 + np.cos(t / 7))
    idx = pd.bdate_range("2021-12-01", periods=n)
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "volume": v}, index=idx)


def _sr(lines, tf, kind):
    return [x for x in lines if x["tf"] == tf and x["kind"] == kind]


# 1. 일봉 지지·저항: 현재가에서 가까운 순, 최대 3개, src
def test_daily_support_resistance_nearest_first():
    df = _zig()
    close = float(df["close"].iloc[-1])
    lines = L.sr_lines(df, close)
    sup, res = _sr(lines, "D", "support"), _sr(lines, "D", "resistance")
    assert 1 <= len(sup) <= 3 and 1 <= len(res) <= 3
    assert all(x["price"] < close for x in sup) and all(x["price"] > close for x in res)
    assert [x["price"] for x in sup] == sorted((x["price"] for x in sup), reverse=True)   # 가까운 순
    assert [x["price"] for x in res] == sorted(x["price"] for x in res)
    assert [x["label"] for x in sup] == [f"지지{i + 1}" for i in range(len(sup))]
    assert all(x["src"] in ("swing", "volume", "both") for x in sup + res)


def test_merge_close_candidates_and_mark_both():
    got = L.merge_candidates([(100.0, "swing"), (100.5, "volume"), (110.0, "swing")], pct=1.0)
    assert len(got) == 2
    assert got[0][1] == "both" and 99.9 < got[0][0] < 100.6
    assert got[1] == (110.0, "swing")


def test_swing_points_find_turns():
    df = _zig(300)
    pts = L.swing_points(df, k=5)
    assert pts and all(df["low"].min() <= p <= df["high"].max() for p in pts)


def test_volume_nodes_centre_of_heavy_zone():
    idx = pd.bdate_range("2025-01-01", periods=60)
    c = np.r_[np.full(40, 100.0), np.linspace(101, 130, 20)]          # 100 근처에 거래량이 몰림
    df = pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c, "volume": np.r_[np.full(40, 1e6), np.full(20, 1e4)]}, index=idx)
    nodes = L.volume_nodes(df)
    assert nodes and any(98 <= p <= 102 for p in nodes)


# 2. 주봉·월봉으로 묶어서도 최대 3개씩
def test_weekly_monthly_lines():
    df = _zig()
    close = float(df["close"].iloc[-1])
    lines = L.sr_lines(df, close)
    for tf, pre in (("W", "주봉 "), ("M", "월봉 ")):
        for kind, word in (("support", "지지"), ("resistance", "저항")):
            xs = _sr(lines, tf, kind)
            assert len(xs) <= 3
            assert all(x["label"].startswith(pre + word) for x in xs)
    assert _sr(lines, "W", "support") or _sr(lines, "W", "resistance")
    assert _sr(lines, "M", "support") or _sr(lines, "M", "resistance")


def test_resample_weekly_monthly():
    df = _zig(300)
    w, m = L.resample(df, "W"), L.resample(df, "M")
    assert len(w) < len(df) and len(m) < len(w)
    assert w["high"].max() == df["high"].max() and w["volume"].sum() == pytest.approx(df["volume"].sum())


# 3·4. 등급별 pivot·stop, 손절폭 초과
def _report():
    pick = {"code": "000001", "name": "픽주", "market": "KOSPI", "close": 10000.0, "main_setup": "10일선 눌림",
            "action": "눌림", "risk": {"entry": 10000, "stop": 9420, "stop_pct": 5.8}}
    wait = {"code": "000002", "name": "대기주", "market": "KOSDAQ", "close": 9800.0, "main_setup": "55일 신고가 돌파",
            "action": "대기", "risk": {"entry": 10050, "stop": 9500, "stop_pct": 5.47}}
    below = {"code": "000003", "name": "미달주", "market": "KOSPI", "close": 5000.0, "setups": ["VCP"],
             "reasons": ["손절폭 9.1% (3~8% 밖)"]}
    near = {"code": "000004", "name": "다음주", "market": "KOSDAQ", "close": 7000.0, "why": "오늘 셋업 없음"}
    return {"date": "2026-12-23", "picks": [pick], "watch": [wait], "below": [below], "near": [near]}


def _bars(close):
    df = _zig(400)
    return df * (close / float(df["close"].iloc[-1]))


def test_build_tiers_pivot_stop():
    rep = _report()
    frames = {x["code"]: _bars(x["close"]) for k in ("picks", "watch", "below", "near") for x in rep[k]}
    bl = {"000003": {"pivot": 5200.0, "stop": 4545.0, "stop_pct": 9.1, "kind": "대기", "setup": "VCP"}}
    doc = L.build(rep, frames, bl, generated_at="2026-12-23T17:10:54+09:00")
    s = doc["stocks"]
    assert s["000001"]["tier"] == "픽" and s["000002"]["tier"] == "관심"
    assert s["000003"]["tier"] == "기준미달" and s["000004"]["tier"] == "다음 순위"
    for code in ("000001", "000002", "000003"):
        kinds = [x["kind"] for x in s[code]["lines"]]
        assert kinds.count("pivot") == 1 and kinds.count("stop") == 1
    assert not [x for x in s["000004"]["lines"] if x["kind"] in ("pivot", "stop")]
    stop = lambda c: next(x for x in s[c]["lines"] if x["kind"] == "stop")  # noqa: E731
    assert stop("000001")["label"] == "손절 -5.8%"
    assert "손절폭 초과" in stop("000003")["label"]
    assert s["000001"]["setup"] == "눌림" and s["000002"]["setup"] == "돌파 대기"
    assert s["000004"]["setup"] == "셋업 없음" and s["000003"]["setup_name"] == "VCP"
    assert next(x for x in s["000002"]["lines"] if x["kind"] == "pivot")["price"] == 10000   # 진입가 = 피벗 +0.5%


def test_tier_priority_one_entry_per_code():
    rep = _report()
    rep["near"].append(dict(rep["picks"][0]) | {"why": "x"})       # 같은 종목이 다음 순위에도
    frames = {x["code"]: _bars(x["close"]) for k in ("picks", "watch", "below", "near") for x in rep[k]}
    doc = L.build(rep, frames, {}, generated_at="t")
    assert doc["stocks"]["000001"]["tier"] == "픽"


# 5. 형식
def test_format_contract():
    rep = _report()
    frames = {x["code"]: _bars(x["close"]) for k in ("picks", "watch", "below", "near") for x in rep[k]}
    doc = L.build(rep, frames, {}, generated_at="2026-12-23T17:10:54+09:00")
    assert doc["version"] == 1 and doc["date"] == "2026-12-23" and doc["generated_at"]
    for code, s in doc["stocks"].items():
        assert isinstance(code, str) and len(code) == 6
        assert {"name", "market", "tier", "rank", "setup", "setup_name", "close", "why", "lines"} <= set(s)
        assert "sector" not in s
        assert isinstance(s["close"], int)
        for x in s["lines"]:
            assert x["tf"] in ("D", "W", "M") and x["kind"] in ("pivot", "stop", "support", "resistance")
            assert isinstance(x["price"], int) and x["label"]
            if x["kind"] in ("pivot", "stop"):
                assert x["tf"] == "D"
            else:
                assert x["src"] in ("swing", "volume", "both")
    json.dumps(doc, ensure_ascii=False)


# 6. 한 종목 실패해도 나머지는
def test_one_stock_failure_does_not_stop_others(monkeypatch):
    rep = _report()
    frames = {x["code"]: _bars(x["close"]) for k in ("picks", "watch", "below", "near") for x in rep[k]}
    real = L.sr_lines

    def boom(df, close):
        if abs(close - 9800) < 1:
            raise ValueError("boom")
        return real(df, close)
    monkeypatch.setattr(L, "sr_lines", boom)
    doc = L.build(rep, frames, {}, generated_at="t")
    assert "000002" not in doc["stocks"] and len(doc["stocks"]) == 3


def test_missing_bars_skips_stock():
    rep = _report()
    doc = L.build(rep, {"000001": _bars(10000.0)}, {}, generated_at="t")
    assert list(doc["stocks"]) == ["000001"]


def test_write_size_and_path(tmp_path):
    rep = _report()
    frames = {x["code"]: _bars(x["close"]) for k in ("picks", "watch", "below", "near") for x in rep[k]}
    doc = L.build(rep, frames, {}, generated_at="t")
    p = L.write(tmp_path, doc)
    assert p == tmp_path / "levels" / "latest.json"
    assert json.loads(p.read_text())["stocks"]


# 7. 긴 일봉 캐시 (5년치)
def test_long_cache_first_fetch_then_append(tmp_path):
    full = _zig(1300)
    calls = []

    def fetch(code, n):
        calls.append(code)
        return full.iloc[:-1].copy()                                  # 어제까지 5년치
    live = {"000001": full.iloc[-300:]}                               # 오늘 스캔이 받은 300봉
    path = tmp_path / "long.pkl.gz"
    frames, st = L.long_bars(path, ["000001"], live, "2026-12-23", fetch)
    assert calls == ["000001"] and st["fetched"] == 1
    assert len(frames["000001"]) == 1300 and frames["000001"].index[-1] == full.index[-1]
    # 둘째 날: 새 봉만 붙이고 받지 않음
    nxt = pd.concat([full, full.iloc[[-1]].set_axis([full.index[-1] + pd.offsets.BDay()])])
    frames, st = L.long_bars(path, ["000001"], {"000001": nxt.iloc[-300:]}, "2026-12-24", fetch)
    assert calls == ["000001"] and st["fetched"] == 0
    assert len(frames["000001"]) == L.LONG_BARS and frames["000001"].index[-1] == nxt.index[-1]


def test_long_cache_refetch_on_price_mismatch(tmp_path):
    full = _zig(1300)
    calls = []

    def fetch(code, n):
        calls.append(code)
        return full.copy()
    path = tmp_path / "long.pkl.gz"
    L.long_bars(path, ["000001"], {"000001": full.iloc[-300:]}, "2026-12-23", fetch)
    split = full.iloc[-300:].copy()
    split[["open", "high", "low", "close"]] /= 2                       # 액면분할로 과거 가격이 바뀜
    fetch2 = lambda c, n: full.assign(**{k: full[k] / 2 for k in ("open", "high", "low", "close")})  # noqa: E731
    frames, st = L.long_bars(path, ["000001"], {"000001": split}, "2026-12-24", fetch2)
    assert st["refetched"] == 1
    assert frames["000001"]["close"].iloc[0] == pytest.approx(full["close"].iloc[0] / 2)


def test_long_cache_prunes_after_30_days(tmp_path):
    full = _zig(400)
    path = tmp_path / "long.pkl.gz"
    L.long_bars(path, ["000001", "000002"], {"000001": full, "000002": full}, "2026-11-01", lambda c, n: full)
    _, st = L.long_bars(path, ["000001"], {"000001": full}, "2026-12-23", lambda c, n: full)
    assert st["pruned"] == 1
    assert set(L.load_long(path)["bars"]) == {"000001"}


def test_long_cache_fetch_failure_falls_back_to_live(tmp_path):
    full = _zig(400)

    def fetch(code, n):
        raise RuntimeError("down")
    frames, st = L.long_bars(tmp_path / "x.pkl.gz", ["000001"], {"000001": full.iloc[-300:]}, "2026-12-23", fetch)
    assert len(frames["000001"]) == 300 and st["failed"] == 1


def test_flow_added_and_priority():
    """흐름 칸: 다른 등급에 있으면 등급은 그대로 두고 flow 만 붙고, 없으면 tier 가 흐름."""
    w = lambda c, **k: {"code": c, "name": c, "market": "KOSDAQ", "st": "지지 중", "top": 120, "sup": 95, "why": "이전 고점", "close": 100, "new": True} | k
    rep = {"date": "2026-12-24", "near": [{"code": "000001", "name": "가", "close": 100}],
           "wide": [w("000001"), w("000002", st="오늘 돌파", top=98, sup=None, why="")]}
    df = pd.DataFrame({k: [100.] * 60 for k in ("open", "high", "low", "close", "volume")}, index=pd.bdate_range(end="2026-12-24", periods=60))
    s = L.build(rep, {"000001": df, "000002": df}, {}, "x")["stocks"]
    assert s["000001"]["tier"] == "다음 순위" and s["000002"]["tier"] == "흐름"
    assert s["000001"]["flow"] == {"state": "지지 중", "top": 120, "new": True, "sup": 95, "sup_src": "이전 고점"}
    assert s["000002"]["flow"] == {"state": "오늘 돌파", "top": 98, "new": True}
    assert not any(x["kind"] in ("pivot", "stop") for x in s["000002"]["lines"])


def test_trend_only_stock_is_left_out():
    """추세만 있는 종목은 등급으로 넣지 않는다. 다른 등급에 있으면 trend 칸은 그대로 붙는다."""
    g = lambda c: {"code": c, "name": c, "market": "KOSDAQ", "close": 100, "state": "진행", "date": "2026-12-01", "days": 5, "setup": "EP 당일", "pivot": 90, "times": 1, "gain": 11.1, "base": 80}
    rep = {"date": "2026-12-24", "near": [{"code": "000001", "name": "가", "close": 100}], "going": [g("000001"), g("000002")]}
    assert [(t, x["code"]) for t, _, x in L.targets(rep)] == [("다음 순위", "000001")]
    df = pd.DataFrame({k: [100.] * 60 for k in ("open", "high", "low", "close", "volume")}, index=pd.bdate_range(end="2026-12-24", periods=60))
    s = L.build(rep, {"000001": df, "000002": df}, {}, "x")["stocks"]
    assert list(s) == ["000001"] and s["000001"]["trend"]["base"] == 80


def test_flow_year_and_strong():
    """1년 최고가(year)는 있을 때만, 강한 종목은 state 로 구분, 거래 적은 종목은 안 넘어감."""
    w = lambda c, **k: {"code": c, "name": c, "market": "KOSDAQ", "st": "지지 중", "top": 120, "sup": None, "why": "", "wall": None, "close": 100, "new": False} | k
    rep = {"date": "2026-12-24", "near": [{"code": "000002", "name": "나", "close": 100}], "wide": [w("000001", wall=150)], "strong": [w("000002")], "thin": [w("000003")]}
    df = pd.DataFrame({k: [100.] * 60 for k in ("open", "high", "low", "close", "volume")}, index=pd.bdate_range(end="2026-12-24", periods=60))
    s = L.build(rep, {c: df for c in ("000001", "000002", "000003")}, {}, "x")["stocks"]
    assert set(s) == {"000001", "000002"} and s["000002"]["tier"] == "다음 순위"
    assert s["000001"]["flow"] == {"state": "지지 중", "top": 120, "new": False, "year": 150}
    assert s["000002"]["flow"] == {"state": "강한 종목", "top": 120, "new": False}


# 8. 폰 알림용 칸 (docs/specs/alerts.md 6번)
def _pick(action, setups, close=10000.0, **k):
    return {"code": "000001", "name": "가", "market": "KOSPI", "close": close, "action": action, "main_setup": setups[0]["setup"], "setups": setups,
            "risk": {"entry": round(close), "stop": round(close * .95), "stop_pct": 5.0}} | k


def test_alert_wait_breakout_pullback():
    x = lambda name, kind, pivot, **d: {"setup": name, "kind": kind, "pivot": pivot, "stop": 1.0, "detail": d}
    a = L.alert_of
    assert a(_pick("대기", [x("플래그 대기", "대기", 10400.0)])) == {"price": 10400, "dir": "up", "label": "돌파선"}
    # 돌파: 진입가(종가)가 아니라 대표 셋업이 넘은 선. 다른 셋업의 선이 더 높아도 대표 것
    p = _pick("돌파", [x("VCP 돌파", "돌파", 9700.0), x("55일 신고가 돌파", "돌파", 9800.0)], breakout={"level": 9800})
    assert a(p) == {"price": 9700, "dir": "down", "label": "돌파선"}
    for n, v in (("10일선", 9904), ("20일선", 9700)):
        assert a(_pick("눌림", [x(f"{n} 눌림 (EP 후)", "눌림", 10000.0, **{"이평선": n, "이평선 값": v})])) == {"price": v, "dir": "down", "label": n}


def test_alert_without_a_line():
    """EP 당일은 넘은 선이 없다(피벗 = 그날 종가). 다른 돌파 셋업이 있으면 그 선, 없으면 칸 자체가 없다."""
    ep = {"setup": "EP 당일", "kind": "돌파", "pivot": 10000.0, "stop": 1.0}
    assert L.alert_of(_pick("돌파", [ep], breakout=None)) is None
    assert L.alert_of(_pick("돌파", [ep], breakout={"level": 9300})) == {"price": 9300, "dir": "down", "label": "돌파선"}
    # 눌림 대기에서 넘어온 눌림: 이평선이 없으니 원래 돌파선. 그 선도 없거나 이미 깨졌으면 없음
    z = {"setup": "눌림 진입 (VCP 돌파)", "kind": "눌림", "pivot": 10000.0, "stop": 1.0, "detail": {"눌림 대기 시작": "2026-12-20"}}
    assert L.alert_of(_pick("눌림", [z | {"floor_level": 9800}])) == {"price": 9800, "dir": "down", "label": "돌파선"}
    assert L.alert_of(_pick("눌림", [z | {"floor_level": None}])) is None
    assert L.alert_of(_pick("눌림", [z | {"floor_level": 10100}])) is None
    assert L.alert_of({"code": "000001", "close": 100}) is None


def test_alert_only_on_picks_and_not_in_lines():
    rep = _report()
    rep["picks"][0]["setups"] = [{"setup": rep["picks"][0]["main_setup"], "kind": rep["picks"][0]["action"], "pivot": 1.0, "stop": 1.0, "detail": {"이평선": "10일선", "이평선 값": rep["picks"][0]["close"] - 100}}]
    rep["watch"][0]["setups"] = [{"setup": rep["watch"][0]["main_setup"], "kind": "대기", "pivot": 10000.0, "stop": 1.0}]
    frames = {x["code"]: _bars(x["close"]) for k in ("picks", "watch", "below", "near") for x in rep[k]}
    doc = L.build(rep, frames, {}, generated_at="t", next_open="2026-12-24")
    s = doc["stocks"]
    assert doc["next_open"] == "2026-12-24" and doc["version"] == 1
    assert s["000001"]["alert"]["dir"] == "down" and not [c for c in s if c != "000001" and "alert" in s[c]]
    assert not [x for x in s["000001"]["lines"] if x["label"] in ("돌파선", "10일선")]


def test_alert_failure_keeps_the_stock(monkeypatch):
    rep = _report()
    frames = {x["code"]: _bars(x["close"]) for k in ("picks", "watch", "below", "near") for x in rep[k]}
    monkeypatch.setattr(L, "alert_of", lambda x: 1 / 0)
    assert "000001" in L.build(rep, frames, {}, generated_at="t")["stocks"]


def test_next_open():
    hol = ["2026-12-25", "2026-12-31", "2027-01-01"]
    assert L.next_open("2026-12-23", hol) == "2026-12-24"
    assert L.next_open("2026-12-24", hol) == "2026-12-28"          # 성탄절 + 주말
    assert L.next_open("2026-12-30", hol) == "2027-01-04"          # 연말 휴장 + 새해 + 주말
    assert L.next_open("2026-12-18", []) == "2026-12-21"
