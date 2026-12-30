import json

import pandas as pd

from screener.scan import snapshot, write_snap


def _df(closes):
    return pd.DataFrame({"close": closes}, index=pd.date_range("2026-12-01", periods=len(closes)))


def test_snapshot_status_priority_and_why(tmp_path):
    live = {"A": _df([100, 110]), "B": _df([50, 50]), "C": _df([10, 9]), "D": _df([5, 5])}
    meta = {k: {"name": k + "사"} for k in live}
    rep = {"date": "2026-12-18", "picks": [{"code": "A"}], "near": [{"code": "B"}], "below": [{"code": "B"}], "watch": []}
    s = snapshot(rep, live, meta, {"A", "B", "C"}, {"C": "오늘 셋업 없음"})
    assert s["c"]["A"][:4] == ["A사", 110.0, 10.0, "P"]
    assert s["c"]["B"][3] == "B"                 # 기준 미달이 다음 순위보다 우선
    assert s["c"]["C"][3:] == ["", "오늘 셋업 없음"]
    assert s["c"]["D"][3] == "L"
    write_snap(tmp_path, s)
    assert json.loads((tmp_path / "snap" / "2026-12-18.json").read_text())["c"]["A"][3] == "P"


def test_write_hist(tmp_path):
    from screener.scan import write_hist
    live = {"A": _df([100, 110, 120]), "B": _df([5.5, 6.0])}
    write_hist(tmp_path, live, "2026-12-03")
    h = json.loads((tmp_path / "snap" / "hist.json").read_text())
    assert h["d"][-1] == "2026-12-03" and h["c"]["A"] == [100, 110, 120] and h["c"]["B"] == [5.5, 6.0, None]


def test_outside_lists_every_stock_with_reason():
    from screener.scan import outside, young
    s = pd.Timestamp("2026-12-29")
    df = lambda n, end=s: pd.DataFrame({"close": [100.0] * (n - 1) + [110.0]}, index=pd.bdate_range(end=end, periods=n))  # noqa: E731
    prices = {"A": df(300), "B": df(251), "C": df(300, s - pd.Timedelta(days=30)), "D": df(1),
              "F": pd.DataFrame({"close": [1.0, 2.0]}, index=[pd.Timestamp("2025-01-02"), s])}
    meta = {k: {"name": k + "사"} for k in "ABCDEF"}
    y = outside({"A": prices["A"]}, prices, meta, {"G": ["G우", "우선주"]}, s, {"B", "D"})
    assert y["B"] == ["B사", 110.0, 10.0, "", "신규상장"] and y["D"] == ["D사", 110.0, None, "", "신규상장"]
    assert y["C"][1:] == [110.0, None, "", "오늘 거래 없음"] and y["E"][1:] == [None, None, "", "거래 정지 등으로 일봉 없음"]
    assert y["F"][4] == "거래 기록 1년 미만" and y["G"] == ["G우", None, None, "", "우선주"]
    assert set(y) | {"A"} == set("ABCDEFG")                       # 하나도 안 빠짐
    assert set(young(prices, {"A": 1}, s)) == {"B", "D", "F"}


def test_left_out_names():
    from screener import data
    df = pd.DataFrame({"code": ["005930", "005935", "123450", "088980", "330590", "0126Z0"], "name": ["삼성전자", "삼성전자우", "가나스팩3호", "맥쿼리인프라", "롯데리츠", "새회사"]})
    assert data._clean(df)["code"].tolist() == ["005930", "0126Z0"]
    assert {k: v[1] for k, v in data.LEFT_OUT.items()} == {"005935": "우선주", "123450": "스팩", "088980": "인프라 펀드", "330590": "리츠"}


def test_chart_file_for_short_history(tmp_path):
    from screener.groups import write_charts
    ix = pd.bdate_range(end="2026-12-29", periods=30)
    d = pd.DataFrame({k: [100.0 + i for i in range(30)] for k in ("open", "high", "low", "close")} | {"volume": 1000.0}, index=ix)
    assert write_charts(tmp_path, {"476830": d}) == 1
    json.loads((tmp_path / "476830.json").read_text(), parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))   # NaN 이 섞이면 브라우저가 못 읽음


def test_newly_listed(monkeypatch):
    import io
    import zipfile
    from screener import data
    line = lambda c, d, at: c.ljust(9).encode() + "가나다".encode("cp949") + b"0" * 150 + d.encode() + b" " * (-at - 8)   # noqa: E731
    rows = {"kospi": [("005930", "19750611")], "kosdaq": [("0091L0", "20261211"), ("035890", "19991224"), ("476830", "20251218"), ("111110", "20251229"), ("222220", "00000000")]}

    def get(url, **k):
        m = "kosdaq" if "kosdaq" in url else "kospi"
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("x.mst", b"\r\n".join(line(c, d, data.LISTED_AT[m]) for c, d in rows[m]) + b"\r\n")
        return type("R", (), {"content": b.getvalue(), "raise_for_status": lambda self: None})()
    monkeypatch.setattr(data.requests, "get", get)
    s = pd.Timestamp("2026-12-29")
    assert data.newly_listed(s) == {"0091L0", "476830", "111110"}      # 오래된 회사는 빠짐
    assert data.newly_listed(pd.Timestamp("2027-06-01")) == {"0091L0"}
    rows["kospi"][0] = ("005930", "20200101")                     # 파일 모양이 바뀐 것처럼 보이면 쓰지 않음
    assert data.newly_listed(s) == set()
