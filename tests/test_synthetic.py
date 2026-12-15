"""네트워크 없이 가상 일봉으로 전체 흐름을 돌려 본다.  python -m pytest -q tests"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from screener import arena, data, fundamentals, indicators, patterns, scan

DAYS = pd.bdate_range("2025-10-01", periods=300)
rng = np.random.default_rng(7)


def bars(close: np.ndarray, vol: np.ndarray | None = None, wick: float = 0.012) -> pd.DataFrame:
    close = np.asarray(close, float)
    o = np.r_[close[0], close[:-1]] * (1 + rng.normal(0, 0.002, len(close)))
    hi = np.maximum(o, close) * (1 + wick); lo = np.minimum(o, close) * (1 - wick)
    v = vol if vol is not None else np.full(len(close), 1e6)
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": close, "volume": v}, index=DAYS[-len(close):])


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
    monkeypatch.setattr(data, "load_all", lambda codes, cache: ({c: stocks[c] for c in codes}, []))
    monkeypatch.setattr(fundamentals, "earnings", lambda c: {"eps_q_yoy": 40.0, "sales_q_yoy": 25.0, "eps_a_yoy": 30.0})
    monkeypatch.setattr(fundamentals, "institutions", lambda c: {"inst_20d": 1000.0, "foreign_20d": -10.0})
    monkeypatch.setattr(arena, "muse_picks", lambda d: [])
    monkeypatch.setattr(arena, "gpt_picks", lambda d: [])
    cache = tmp_path / "c.pkl.gz"
    r = scan.run(tmp_path / "site", cache, force=True)
    assert isinstance(r["near"], list)
    codes = [p["code"] for p in r["picks"]]
    assert "000010" in codes and "000040" not in codes, codes
    p = next(p for p in r["picks"] if p["code"] == "000010")
    assert p["risk"]["stop_pct"] <= 8 and p["risk"]["target_2r"] > p["risk"]["entry"]
    assert "미너비니" in p["methods"]
    assert "000030" in codes + [w["code"] for w in r["watch"]]  # EP는 기본 손절 -8%로 후보 유지
    a = arena.update(tmp_path / "site", cache, r)
    assert "table" in a
    size = (tmp_path / "site" / "reports" / f"{r['date']}.json").stat().st_size
    assert size < 200_000, size
    json.loads((tmp_path / "site" / "dates.json").read_text())
    # 근거: 숫자가 들어간 항목, 차트 파일
    ev = p["evidence"]
    titles = [s["title"] for s in ev["sections"]]
    assert titles[0] == "셋업" and any(t.startswith("추세 템플릿") for t in titles)
    setup_txt = ev["sections"][0]["items"][0]["value"]
    assert "피벗" in setup_txt and "수축" in setup_txt
    charts = json.loads((tmp_path / "site" / "reports" / f"{r['date']}.charts.json").read_text())
    ch = charts["000010"]
    assert len(ch["c"]) == 120 and ch["lines"]["stop"] == p["risk"]["stop"]
    print(json.dumps(ev, ensure_ascii=False, indent=1))


def test_near_tier():
    """셋업 없는 강세 종목은 다음 순위로, RS가 낮으면 빠진다."""
    df = bars(uptrend())
    ctx = {"rs": {"A": 95, "B": 40}, "leaders": {"A"}}
    n = scan.near("A", {"name": "가", "market": "KOSDAQ"}, df, ctx, "오늘 셋업 없음")
    assert n and n["tt"] >= 6 and n["leader"] and n["why"] == "오늘 셋업 없음"
    assert scan.near("B", {"name": "나", "market": "KOSDAQ"}, df, ctx, "오늘 셋업 없음") is None
    out = scan.next_rank([], [dict(n, tt=6, rs=99, leader=False), n])
    assert out[0]["code"] == "A" and len(out) == 2
