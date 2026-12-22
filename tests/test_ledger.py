import gzip
import csv
import json

import numpy as np
import pandas as pd

from screener import ledger


def _df(n, start=1000.0, step=2.0):
    idx = pd.bdate_range("2025-01-01", periods=n)
    c = pd.Series(start + step * np.arange(n), index=idx)
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e5}, index=idx)


def _read(p):
    with gzip.open(p, "rt", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_run_features_backfill_outcomes(tmp_path):
    a, b = _df(300), _df(300, 5000, -1)
    live = {"000001": a, "000002": b}
    days = [x.strftime("%Y-%m-%d") for x in a.index]
    today, past = days[-1], days[-25]
    (tmp_path / "dates.json").write_text(json.dumps([today, past]))
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / f"{past}.json").write_text(json.dumps(
        {"date": past, "strategy_version": "v0", "picks": [{"code": "000001", "score": {"total": 80}, "kinds": ["돌파"]}]}))
    report = {"date": today, "strategy_version": "v1", "regime": {"KOSPI": {"state": "공격"}},
              "watch": [{"code": "000002", "setups": [{"kind": "눌림"}]}]}
    meta = {"000001": {"name": "가", "market": "KOSPI"}, "000002": {"name": "나", "market": "KOSDAQ"}}
    done = ledger.run(tmp_path, live, {"000001": 90, "000002": 10}, report, meta, {"000001": "추세 아님"},
                      {"000001": "반도체"}, {"000001", "000002"}, lambda fr: {k: 50 for k in fr})
    assert done == {"f": [today], "o": [past], "back": [past]}
    f = {r["code"]: r for r in _read(tmp_path / "ledger" / "f" / f"{today}.csv.gz")}
    assert f["000002"]["status"] == "W" and f["000002"]["kinds"] == "눌림" and f["000002"]["ver"] == "v1"
    assert f["000001"]["status"] == "" and f["000001"]["why"] == "추세 아님" and f["000001"]["group"] == "반도체"
    assert f["000001"]["regime"] == "공격" and f["000001"]["tt"] == "8" and float(f["000001"]["close"]) == float(a["close"].iloc[-1])
    p = {r["code"]: r for r in _read(tmp_path / "ledger" / "f" / f"{past}.csv.gz")}
    assert p["000001"]["status"] == "P" and p["000001"]["score"] == "80" and p["000001"]["ver"] == "v0"
    assert float(p["000001"]["close"]) == float(a.loc[past, "close"]) and p["000001"]["rs"] == "50"
    o = {r["code"]: r for r in _read(tmp_path / "ledger" / "o" / f"{past}.csv.gz")}
    c0 = float(a.loc[past, "close"])
    assert abs(float(o["000001"]["r20"]) - round((c0 + 40) / c0 * 100 - 100, 2)) < 1e-6
    assert not (tmp_path / "ledger" / "o" / f"{today}.csv.gz").exists()
    # 두 번째 실행: 이미 있는 날은 다시 안 씀
    done = ledger.run(tmp_path, live, {}, report, meta, {}, {}, set(), None)
    assert done == {"f": [today], "o": [], "back": []}


def test_feature_rows_setups_as_text():
    """기준 미달(below) 종목은 setups 가 글자 목록 → 그대로 셋업 칸에."""
    a = _df(300)
    rep = {"date": "x", "below": [{"code": "000001", "setups": ["VCP 돌파", "20일선 눌림"]}]}
    rows = ledger.feature_rows("x", {"000001": a}, {}, rep, {}, {}, {}, None)
    r = dict(zip(ledger.F_COLS, rows[0]))
    assert r["status"] == "B" and r["kinds"] == "20일선 눌림|VCP 돌파"


def test_scan_calls_detail_and_ledger():
    src = open("screener/scan.py", encoding="utf-8").read()
    assert "groups.write_detail(out, live, rs" in src and "ledger.run(out, live, rs" in src
