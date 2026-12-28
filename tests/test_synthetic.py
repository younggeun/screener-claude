"""네트워크 없이 가상 일봉으로 전체 흐름을 돌려 본다.  python -m pytest -q tests"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from screener import arena, data, fundamentals, indicators, patterns, scan

DAYS = pd.bdate_range("2025-10-01", periods=300)
rng = np.random.default_rng(7)


def bars(close: np.ndarray, vol: np.ndarray | None = None, wick: float = 0.012, days=DAYS) -> pd.DataFrame:
    close = np.asarray(close, float)
    o = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.002, len(close)))
    hi = np.maximum(o, close) * (1 + wick); lo = np.minimum(o, close) * (1 - wick)
    v = vol if vol is not None else np.full(len(close), 1e6)
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": close, "volume": v}, index=days[-len(close):])


def uptrend(n=300, start=10000, drift=0.002):
    return start * np.exp(np.cumsum(np.full(n, drift) + rng.normal(0, 0.004, n)))


def vcp_stock(breakout: bool) -> pd.DataFrame:
    """상승 후 20%→10%→5% 수축, 마지막 날 거래량 실린 돌파."""
    a = uptrend(200, 10000, 0.003)
    top = a[-1]
    seg = []
    for depth, n in ((0.18, 30), (0.09, 25), (0.04, 20)):
        down = np.linspace(top, top * (1 - depth), n // 2)
        up = np.linspace(top * (1 - depth), top * 0.995, n - n // 2)
        seg += [down, up]
    c = np.r_[a, *seg]
    c = c[-299:]
    last = c[-1] * (1.025 if breakout else 0.99)
    c = np.r_[c, last]
    v = np.full(len(c), 1e6); v[-12:-1] = 5e5
    v[-1] = 3e6 if breakout else 4e5
    df = bars(c, v, wick=0.004)
    if breakout:
        df.iloc[-1, df.columns.get_loc("high")] = last * 1.002
    return df


def ep_stock() -> pd.DataFrame:
    c = uptrend(299, 8000, 0.0025)
    c = np.r_[c, c[-1] * 1.15]
    v = np.full(len(c), 1e6); v[-1] = 6e6
    df = bars(c, v)
    df.iloc[-1, df.columns.get_loc("high")] = c[-1] * 1.003
    return df


def downtrend():
    return bars(uptrend(300, 20000, -0.002))


def test_zigzag_and_vcp():
    df = vcp_stock(True)
    v = indicators.vcp(df.iloc[:-1])
    assert v["valid"], v
    assert v["contractions"][0] > v["contractions"][-1]
    x = patterns.minervini_vcp(df, float(df["volume"].rolling(50).mean().iloc[-2]))
    assert x and x["kind"] == "돌파", x


def test_ep():
    df = ep_stock()
    out = patterns.kullamagi(df, df["volume"].rolling(50).mean(), leader=True)
    assert any(x["setup"] == "EP 당일" for x in out), out


def test_full_run(tmp_path, monkeypatch):
    stocks = {"000010": vcp_stock(True), "000020": vcp_stock(False), "000030": ep_stock(),
              "000040": downtrend()}
    for i in range(40):  # RS 모집단
        stocks[f"1{i:04d}0"] = bars(uptrend(300, 10000, rng.normal(0.0005, 0.001)), np.full(300, 5e5))
    stocks = {k: d.assign(volume=d["volume"] * 50) for k, d in stocks.items()}  # 유동성 통과
    idx = bars(uptrend(300, 2500, 0.0012), np.full(300, 3e5))
    uni = pd.DataFrame([{"code": k, "name": f"테스트{k}", "market": "KOSDAQ"} for k in stocks])
    monkeypatch.setattr(data, "universe", lambda: uni)
    monkeypatch.setattr(data, "ohlcv", lambda s, n=300: idx)
    monkeypatch.setattr(data, "load_all", lambda codes, cache, days=None, **k: ({c: stocks[c] for c in codes}, []))
    monkeypatch.setattr(data, "ohlcv_long", lambda c, n: (stocks[c], ["naver"]))
    monkeypatch.setattr(fundamentals, "earnings", lambda c: {"eps_q_yoy": 40.0, "sales_q_yoy": 25.0, "eps_a_yoy": 30.0})
    monkeypatch.setattr(fundamentals, "institutions", lambda c: {"inst_20d": 1000.0, "foreign_20d": -10.0})
    monkeypatch.setattr(arena, "muse_picks", lambda d: [])
    monkeypatch.setattr(arena, "gpt_picks", lambda d: [])
    cache = tmp_path / "c.pkl.gz"
    r = scan.run(tmp_path / "site", cache, force=True)
    assert isinstance(r["near"], list) and r["past"] == []
    codes = [p["code"] for p in r["picks"]]
    assert "000010" in codes and "000040" not in codes, codes
    p = next(p for p in r["picks"] if p["code"] == "000010")
    assert p["risk"]["stop_pct"] <= 8 and p["risk"]["target_2r"] > p["risk"]["entry"]
    assert "미너비니" in p["methods"]
    assert "000030" not in codes + [w["code"] for w in r["watch"]]  # 1.3: EP 당일 셋업은 과거 검증 성적이 나빠 제외
    a = arena.update(tmp_path / "site", cache, r)
    assert "table" in a
    size = (tmp_path / "site" / "reports" / f"{r['date']}.json").stat().st_size
    assert size < 200_000, size
    json.loads((tmp_path / "site" / "dates.json").read_text())
    # 레벨 파일 (Cloudflare 전용 폴더): 픽은 피벗·손절 = 리스크 계획
    lv = json.loads((tmp_path / "cfonly" / "levels" / "latest.json").read_text())
    assert lv["date"] == r["date"] and "000010" in lv["stocks"]
    pl = {x["kind"]: x["price"] for x in lv["stocks"]["000010"]["lines"] if x["tf"] == "D" and x["kind"] in ("pivot", "stop")}
    assert pl["stop"] == p["risk"]["stop"] and lv["stocks"]["000010"]["tier"] == "픽"
    # 근거: 숫자가 들어간 항목, 차트 파일
    ev = p["evidence"]
    titles = [s["title"] for s in ev["sections"]]
    assert titles[0] == "셋업" and any(t.startswith("추세 템플릿") for t in titles)
    setup_txt = ev["sections"][0]["items"][0]["value"]
    assert "피벗" in setup_txt and "수축" in setup_txt
    charts = json.loads((tmp_path / "site" / "reports" / f"{r['date']}.charts.json").read_text())
    ch = charts["000010"]
    assert len(ch["c"]) == 120 and ch["lines"]["stop"] == p["risk"]["stop"]
    # 조건 체크표: 통과·실패·모름 개수가 행 수와 맞고, 셋업 조건은 실제 숫자로
    ck = p["checklist"]
    rows = [i for g in ck["groups"] for i in g["items"]]
    assert sum(ck["counts"].values()) == len(rows) and all(i["status"] in ("pass", "fail", "unknown") for i in rows)
    st = next(g for g in ck["groups"] if g["title"].startswith("셋업 · 미너비니"))
    labels = [i["label"] for i in st["items"]]
    assert any("직전 봉까지 고가" in x for x in labels) and any(x.startswith("거래량 ≥") for x in labels)
    assert all(i["status"] == "pass" for i in st["items"]), st
    assert p["breakout"] and p["breakout"]["level"] == round(next(x["pivot"] for x in p["setups"] if x["kind"] == "돌파"))
    print(json.dumps(ev, ensure_ascii=False, indent=1))


def test_checklist_unknown_is_not_pass():
    from screener import evidence
    df = vcp_stock(True)
    x = patterns.minervini_vcp(df, float(df["volume"].rolling(50).mean().iloc[-2]))
    s = {"market": "KOSDAQ", "risk": {"stop_pct": 5.0}, "turnover_eok": 50.0, "from_high_pct": -2.0,
         "tt": [True] * 8, "setups": [x], "main_setup": x["setup"], "rs": 90, "rs_line_lead": False,
         "leader": True, "adr": {5: 2.0, 10: 3.0, 20: 4.0}, "adr_contracting": True, "vdu": 0.5, "updown_vol": 1.3,
         "fund": {}, "inst": {}, "sector": None}
    ck = evidence.checklist(df, s, {"state": "방어", "size": 0.0})
    rows = {i["label"]: i["status"] for g in ck["groups"] for i in g["items"]}
    assert rows["기관 20일 순매수"] == "unknown" and rows["주도 업종 (업종 지수 순위 상위 1/3)"] == "unknown"
    assert rows["시장 국면이 신규 진입 허용"] == "fail" and rows["RS선이 주가보다 먼저 신고가"] == "fail"
    assert ck["counts"]["unknown"] == 6


def test_breakout_followup_hanguk_pim():
    """한국피아이엠(448900): 12-16 종가 102,800으로 직전 55일 고가 92,000 돌파 → 12-17 종가가 92,000 아래면 실패."""
    from screener import evidence
    days = pd.to_datetime(["2026-12-11", "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"])
    def df(last):
        c = [84400, 82800, 85500, 102800, last]
        return pd.DataFrame({"open": c, "high": [92000, 83700, 86900, 106200, 101100], "low": c, "close": c,
                             "volume": [1] * 5}, index=days)
    pick = {"code": "448900", "name": "한국피아이엠", "close": 102800, "risk": {"stop": 90528},
            "setups": [{"kind": "돌파", "setup": "EP 당일", "method": "쿨라메기", "pivot": 102800},
                       {"kind": "돌파", "setup": "55일 신고가 돌파", "method": "터틀", "pivot": 92000.0}]}
    assert evidence.breakout_level(pick) == {"level": 92000, "setup": "55일 신고가 돌파", "method": "터틀"}
    prev = {"date": "2026-12-16", "picks": [pick], "watch": [{"code": "000001", "name": "대기", "kinds": ["눌림"], "risk": {"stop": 1}}], "near": []}
    r = evidence.breakout_followup(prev, {"448900": df(91600)})
    it = r["items"][0]
    assert (it["status"], it["next_close"], it["level"], it["next_date"]) == ("실패", 91600, 92000, "2026-12-17")
    assert r["failed"] == 1 and r["n"] == 1
    assert evidence.breakout_followup(prev, {"448900": df(92000)})["items"][0]["status"] == "유지"
    assert evidence.breakout_followup(prev, {"448900": df(91600).iloc[:-1]})["items"][0]["status"] == "확인 전"
    assert evidence.breakout_followup(None, {}) is None
    # 픽에서 빠진 이유에 돌파 실패가 붙는다
    d = scan.compare(prev, {"picks": [], "watch": [], "near": []}, {"448900": df(91600)}, {"448900"}, {}, {"448900"})
    assert d["dropped"][0]["reason"].startswith("돌파 실패")


def test_near_tier():
    """셋업 없는 강세 종목은 다음 순위로, RS가 낮으면 빠진다."""
    df = bars(uptrend())
    ctx = {"rs": {"A": 95, "B": 40}, "leaders": {"A"}}
    n = scan.near("A", {"name": "가", "market": "KOSDAQ"}, df, ctx, "오늘 셋업 없음")
    assert n and n["tt"] >= 6 and n["leader"] and n["why"] == "오늘 셋업 없음"
    assert scan.near("B", {"name": "나", "market": "KOSDAQ"}, df, ctx, "오늘 셋업 없음") is None
    out = scan.next_rank([], [dict(n, tt=6, rs=99, leader=False), n])
    assert out[0]["code"] == "A" and len(out) == 2


def test_compare_with_previous():
    df = bars(uptrend(300))
    live = {"A": df, "B": df, "C": df, "D": df}
    low = float(df["low"].iloc[-1])
    pick = lambda c, stop: {"code": c, "name": c, "risk": {"stop": stop}, "setups": [{"kind": "대기"}]}
    prev = {"date": "2026-12-14", "picks": [pick("A", 1), pick("B", low * 1.01), pick("C", 1), pick("E", 1)],
            "watch": [], "near": []}
    rep = {"picks": [pick("A", 1) | {"setups": [{"kind": "돌파"}]}, pick("D", 1)],
           "watch": [{"code": "C", "name": "C", "risk": {"stop": 1}, "kinds": ["대기"]}], "near": []}
    d = scan.compare(prev, rep, live, {"A", "B", "C", "D"}, {})
    assert d["prev_date"] == "2026-12-14"
    assert d["marks"]["A"] == {"status": "유지", "rank_change": 0, "kinds_from": ["대기"]}
    assert d["marks"]["D"]["status"] == "신규"
    assert d["marks"]["C"] == {"status": "하향", "from": "픽"}
    why = {x["code"]: x["reason"] for x in d["dropped"]}
    assert why == {"B": "손절선 이탈", "C": "관심 1위로 내려감", "E": "오늘 시세 없음"}
    assert scan.compare(None, rep, live, set(), {}) == {"prev_date": None}


def test_backtest_exit_rules():
    from screener import backtest
    idx = pd.bdate_range("2026-01-01", periods=30)
    df = pd.DataFrame({"open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1e6}, index=idx)
    # 3R 목표: 진입 100, 손절 95 → 목표 115
    up = df.copy(); up.iloc[5, up.columns.get_loc("high")] = 116
    x = backtest._exit(up, 0, 95.0)
    assert x["why"] == "목표" and x["exit"] == 115 and x["r"] > 2.9
    # 같은 날 손절·목표 모두 닿으면 손절
    both = up.copy(); both.iloc[5, both.columns.get_loc("low")] = 90
    assert backtest._exit(both, 0, 95.0)["why"] == "손절"
    # 갭 하락은 시가에 손절
    gap = df.copy(); gap.iloc[4, gap.columns.get_loc("open")] = 90; gap.iloc[4, gap.columns.get_loc("low")] = 89
    g = backtest._exit(gap, 0, 95.0)
    assert g["why"] == "손절" and g["exit"] == 90
    # 20일 지나면 종가 청산, 손절폭 8% 상한
    t = backtest._exit(df, 0, 50.0)
    assert t["why"] == "기간" and t["stop"] == 92 and t["hold"] == backtest.HOLD
    # 시가가 이미 손절 아래면 진입 취소, 끝나지 않은 거래는 None
    assert backtest._exit(df, 0, 100.0)["status"] == "취소"
    assert backtest._exit(df, 25, 95.0) is None


def test_backtest_walk_and_stats():
    from screener import backtest
    days = pd.bdate_range("2024-06-03", periods=420)
    prices, meta = {}, {}
    for k in range(12):
        c = 10000 * np.exp(np.cumsum(np.full(420, 0.0015 + k * 1e-4) + rng.normal(0, 0.012, 420)))
        v = rng.uniform(5e5, 3e6, 420)
        d = bars(c, v, days=days)
        prices[f"{k:06d}"], meta[f"{k:06d}"] = d, {"name": f"종목{k}", "market": "KOSDAQ" if k % 2 else "KOSPI"}
    ix = bars(2500 * np.exp(np.cumsum(np.full(420, 0.0008) + rng.normal(0, 0.006, 420))), days=days)
    index = {"KOSPI": ix, "KOSDAQ": ix}
    test0 = days[backtest.WARMUP]
    P = backtest.panels(prices, meta, index, days[days >= test0])
    backtest.G.update({"prices": prices, "meta": meta, "panels": P, "index": index, "test0": test0})
    trades = sum((backtest.walk(k) for k in prices), [])
    for t in trades:
        assert t["date"] >= test0.strftime("%Y-%m-%d") and t["why"] in ("손절", "목표", "기간")
        assert t["stop"] >= t["entry"] * 0.919
    rep = backtest.summarize(trades, ("a", "b"), len(prices), {})
    assert set(rep["all"]) == {"전체", *backtest.C.METHODS} if trades else rep["all"] == {}
    s = backtest.stats(pd.DataFrame([{"ret": 5.0, "r": 1.0, "why": "목표", "hold": 3, "date": "2025-01-02"},
                                     {"ret": -2.0, "r": -0.5, "why": "손절", "hold": 2, "date": "2025-02-03"},
                                     {"ret": -1.0, "r": -0.25, "why": "기간", "hold": 20, "date": "2026-01-02"}]))
    assert s["win_rate"] == 33.3 and s["pass"] and s["expectancy_r"] == round((1 - 0.75) / 3, 3)
    assert s["by_year"]["2025"]["n"] == 2


def _df(rows, start="2026-12-15"):
    idx = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx).assign(volume=1e6)


def test_track_follow_rules():
    from screener import track
    base = [(100, 101, 99, 100)]
    # 눌림: 다음 날 시가 100 진입, 손절 95 → 1R 5, 2R 110. 3일째 2R 닿음 → 승
    df = _df(base + [(100, 103, 98, 102), (102, 106, 101, 105), (105, 111, 104, 110)] + [(110, 112, 108, 111)] * 20)
    r = track.follow(df, "2026-12-15", "눌림", 100, 95)
    assert r["status"] == "승" and r["entry"] == 100 and r["t2"] == 110 and r["win_date"] == "2026-12-18"
    assert r["ret20"] > 0 and r["hit3"] is False
    # 같은 날 손절과 2R → 손절
    df = _df(base + [(100, 111, 94, 100)] + [(100, 101, 99, 100)] * 20)
    assert track.follow(df, "2026-12-15", "돌파", 100, 95)["status"] == "패"
    # 20일 동안 둘 다 안 닿음 → 만기, 20일 수익 판정
    df = _df(base + [(100, 102, 98, 101)] * 20)
    r = track.follow(df, "2026-12-15", "돌파", 100, 95)
    assert r["status"] == "만기" and r["ret20"] == 1.0 and r["days"] == 20
    # 아직 진행 중
    df = _df(base + [(100, 102, 98, 101)] * 5)
    assert track.follow(df, "2026-12-15", "돌파", 100, 95)["status"] == "진행중"
    # 대기: 진입가 105를 3일째 장중 돌파 → 105 진입
    df = _df(base + [(100, 102, 99, 101), (101, 103, 100, 102), (103, 106, 102, 105)] + [(105, 106, 104, 105)] * 20)
    r = track.follow(df, "2026-12-15", "대기", 105, 95)
    assert r["entry"] == 105 and r["entry_date"] == "2026-12-18" and r["status"] == "만기"
    # 대기: 진입 전에 손절가 → 미진입
    df = _df(base + [(100, 102, 94, 96)] + [(96, 110, 95, 109)] * 20)
    assert track.follow(df, "2026-12-15", "대기", 105, 95)["status"] == "미진입"
    # 대기: 아직 안 넘었고 기다리는 중
    df = _df(base + [(100, 102, 99, 101)] * 3)
    assert track.follow(df, "2026-12-15", "대기", 105, 95)["status"] == "대기중"
    # 시가가 손절가 아래 → 미진입
    df = _df(base + [(94, 96, 93, 95)] + [(95, 96, 94, 95)] * 20)
    assert track.follow(df, "2026-12-15", "돌파", 100, 95)["status"] == "미진입"


def test_track_records_dedupe_and_stats(tmp_path):
    import json
    from screener import track
    df = _df([(100, 101, 99, 100)] + [(100, 102, 98, 101)] * 25)
    prices = {"000001": df}
    pick = {"code": "000001", "name": "가", "action": "돌파", "methods": ["터틀", "미너비니"], "main_setup": "x",
            "risk": {"entry": 100, "stop": 95}}
    (tmp_path / "reports").mkdir()
    ds = ["2026-12-15", "2026-12-16", "2026-12-17"]
    for d in ds:
        (tmp_path / "reports" / f"{d}.json").write_text(json.dumps({"date": d, "picks": [pick], "watch": []}))
    (tmp_path / "dates.json").write_text(json.dumps(ds[::-1]))
    recs = track.records(tmp_path, prices)
    assert len(recs) == 1                         # 열려 있는 동안 연속 픽은 한 번
    out = track.update(tmp_path, tmp_path / "none", "2026-12-17", prices)
    g = out["groups"]["픽"]
    assert g["all"]["n"] == 1 and g["all"]["wins"] == 0 and g["all"]["small"]
    assert g["by_method"]["터틀"]["n"] == 1 and g["by_kind"]["돌파"]["n"] == 1 and g["by_kind"]["눌림"]["n"] == 0
