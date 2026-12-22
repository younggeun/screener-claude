import numpy as np
import pandas as pd

from screener import breakouts as B


def _df(n=320, start=1000.0):
    idx = pd.bdate_range("2025-01-01", periods=n)
    c = pd.Series(np.linspace(start, start * 2, n), index=idx)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e5}, index=idx)


def test_capture_only_breakouts():
    raw = [{"kind": "돌파", "setup": "VCP 돌파", "method": "미너비니", "pivot": 100, "stop": 93},
           {"kind": "대기", "setup": "VCP 대기", "method": "미너비니", "pivot": 100, "stop": 93},
           {"kind": "돌파", "setup": "EP 당일", "method": "쿨라메기", "pivot": 100, "stop": 80, "cap_stop": True}]
    b = B.capture(raw)
    assert [x["setup"] for x in b] == ["VCP 돌파", "EP 당일"] and b[1]["cap"]


def test_outcome_hold_fail_first():
    idx = pd.bdate_range("2025-01-01", periods=20)
    # 진입 100 (다음 날 시가), 기준선 98, 손절 구조 95 → 94.525, 2R = 100 + 2*5.475 = 110.95
    cl = [101, 99, 97, 99, 103, 105, 108, 112] + [112] * 12
    after = pd.DataFrame({"open": [100] + cl[:-1], "high": [x + 1 for x in cl], "low": [x - 1 for x in cl],
                          "close": cl, "volume": 1}, index=idx)
    r = dict(zip(B.O_COLS, B.outcome_row("2025-01-01", "000001", "VCP 돌파", 98, 95, after)))
    assert r["cancel"] == 0 and r["hold1"] == 1 and r["hold3"] == 0 and r["hold20"] == 1
    assert r["fail_day"] == 3 and r["first"] == "2R" and r["first_day"] == 8


def test_outcome_cancel_when_open_below_stop():
    idx = pd.bdate_range("2025-01-01", periods=20)
    after = pd.DataFrame({"open": 90.0, "high": 91.0, "low": 89.0, "close": 90.0, "volume": 1}, index=idx)
    r = dict(zip(B.O_COLS, B.outcome_row("d", "c", "s", 98, 95, after)))
    assert r["cancel"] == 1


def test_live_run_and_outcomes(tmp_path):
    df = _df()
    d0 = df.index[-25].strftime("%Y-%m-%d")
    bos = {"000001": [{"setup": "VCP 돌파", "method": "미너비니", "pivot": float(df["close"].iloc[-26]), "stop": float(df["close"].iloc[-30]), "cap": False}]}
    rep = {"date": d0, "picks": [{"code": "000001"}]}
    regs = {"KOSPI": {"state": "주의", "size": 0.5}}
    r = B.live_run(tmp_path, {"000001": df.loc[:d0]}, d0, bos, {"000001": {"name": "가", "market": "KOSPI"}},
                   {"000001": 95}, {"000001"}, regs, rep, {}, {"000001": "소프트웨어"}, {"000001": "주도"})
    assert r["rows"] == 1 and r["outcomes"] == []
    f = B.read(tmp_path / "ledger" / "bf" / f"{d0}.csv.gz")[0]
    assert f["status"] == "P" and f["group_tier"] == "주도" and f["regime"] == "주의" and f["rs"] == "95"
    assert B.outcomes_for(tmp_path / "ledger", {"000001": df}) == [d0]
    o = B.read(tmp_path / "ledger" / "bo" / f"{d0}.csv.gz")[0]
    assert o["setup"] == "VCP 돌파" and o["hold20"] == "1"


def test_stats_report(tmp_path):
    from tools import bo_stats
    rows_f, rows_o = [], []
    for i in range(40):
        d = (pd.Timestamp("2025-01-01") + pd.Timedelta(days=i * 20)).strftime("%Y-%m-%d")
        f = dict.fromkeys(B.F_COLS, "")
        f.update(date=d, code="000001", setup="VCP 돌파", pivot=100, vol_x=2.5, rs=91, tt=8, gap_pct=2, stop_pct=5,
                 from_high=-2, leader=1, regime="공격", market="KOSPI", dropped=0, status="C", group_tier="")
        o = dict.fromkeys(B.O_COLS, "")
        o.update(date=d, code="000001", setup="VCP 돌파", cancel=0, hold5=1, hold20=int(i % 2 == 0), ret20=3.0,
                 fail_day=None, first="2R" if i % 4 == 0 else "손절")
        rows_f.append([f[c] for c in B.F_COLS]); rows_o.append([o[c] for c in B.O_COLS])
    B.write(tmp_path / "ledger" / "bf" / "x.csv.gz", B.F_COLS, rows_f)
    B.write(tmp_path / "ledger" / "bo" / "x.csv.gz", B.O_COLS, rows_o)
    r = bo_stats.report(bo_stats.load(str(tmp_path)))
    assert r["all"]["n"] == 40 and r["all"]["win2r"] == 25.0 and r["all"]["hold20"] == 50.0
    assert r["by"]["거래량 배수"][0]["key"] == "2~3배"


def test_analyse_records_breakouts():
    src = open("screener/scan.py", encoding="utf-8").read()
    assert "breakouts.capture(raw)" in src and "breakouts.live_run(" in src
