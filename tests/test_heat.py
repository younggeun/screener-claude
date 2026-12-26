import json

from screener import heat as H

D = "2026-12-24"


def test_sector_map():
    m = H.sector_map(["A", "B", "C"], {"A": {"market": "KOSDAQ", "mcap_eok": 12.4}, "B": {"market": "KOSPI", "mcap_eok": float("nan")}}, {"A": "제약", "B": "기계"})
    assert m == {"g": ["기계", "제약"], "c": {"A": [1, 12, 1], "B": [0, None, 0], "C": [-1, None, 0]}}


def test_themes_min_and_universe():
    codes = [f"{i:06d}" for i in range(10)]
    t = H.themes({"큰": codes + codes[:1], "작은": codes[:9], "밖": codes[:9] + ["999999"]}, set(codes))
    assert t == {"t": [["큰", codes]]}


def test_parse_kis():
    assert H.parse_kis(["114유리기판                                005930    ", "114유리기판                                000660    "]) == {"유리기판": ["005930", "000660"]}


def item(**k):
    return {"itemcode": "1", "itemname": "SOL 조선", "etfTabCode": 2, "nowVal": 100, "changeRate": 1.2, "amonut": 1000, "threeMonthEarnRate": 3.14} | k


def test_etf_filter():
    e = H.etf([item(), item(itemname="SOL 조선레버리지"), item(etfTabCode=6), item(amonut=999), item(itemname="A 채권혼합", etfTabCode=4),
               item(itemcode="2", etfTabCode=1, threeMonthEarnRate=None)], D)
    assert e == {"date": D, "e": [["1", "SOL 조선", "kr", 100, 1.2, 10.0, 3.1], ["2", "SOL 조선", "idx", 100, 1.2, 10.0, None]]}


def test_run_steps_are_independent(tmp_path, monkeypatch):
    def boom():
        raise OSError("x")
    monkeypatch.setattr(H, "fetch_themes", boom)
    monkeypatch.setattr(H, "fetch_etf", lambda: [item()])
    H.run(tmp_path, tmp_path, D, ["A"], {"A": {"market": "KOSPI", "mcap_eok": 1}}, {"A": "제약"}, D)
    assert (tmp_path / "snap/map.json").exists() and not (tmp_path / "snap/themes.json").exists()
    assert json.loads((tmp_path / f"etf/{D}.json").read_text())["date"] == D


def test_etf_only_same_day(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "fetch_themes", dict)
    monkeypatch.setattr(H, "fetch_etf", lambda: [item()])
    H.run(tmp_path, tmp_path, D, ["A"], {}, {"A": "제약"}, "2026-12-28")
    assert not (tmp_path / "etf").exists()


def test_old_themes_kept_when_fetch_fails(tmp_path, monkeypatch):
    import os
    p = tmp_path / "t.json"; p.write_text('{"가": ["1"]}'); os.utime(p, (0, 0))

    def boom():
        raise OSError("x")
    monkeypatch.setattr(H, "fetch_themes", boom)
    assert H.load_themes(p) == {"가": ["1"]}
