import json

import pandas as pd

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
    return {"itemcode": "1", "itemname": "SOL 조선", "etfTabCode": 2, "nowVal": 100, "changeRate": 1.2, "amonut": 1000, "marketSum": 500} | k


def bars(c):
    return pd.DataFrame({"close": c}, index=pd.bdate_range(end=D, periods=len(c)))


def row(e, code):
    return next(dict(zip(e["k"], x)) for x in e["e"] if x[0] == code)


def test_etf_filter():
    L = H.pick_etf([item(), item(itemname="SOL 조선레버리지"), item(etfTabCode=6), item(amonut=999), item(itemname="A 채권혼합", etfTabCode=4),
                    item(itemname="B 커버드콜액티브"), item(itemcode="2", etfTabCode=4), item(etfTabCode=1)])
    assert [x["itemcode"] for x in L] == ["1", "2"]


def test_won():
    assert [H.won(x) for x in ("-4,020억", "2조 9,410억", "50.2억", "3조", "0억", "", None, "-")] == [-4020, 29410, 50.2, 30000, 0, None, None, None]


def test_trend_rule_and_missing_day():
    up, dn = bars([100 + i for i in range(80)]), bars([200 - i for i in range(80)])
    assert H.trend(up, D)["ok"] == 1 and H.trend(dn, D)["ok"] == 0
    assert H.trend(bars([1.] * 30), D)["ok"] is None and H.trend(up, "2026-12-28") == {} and H.trend(None, D) == {}
    t = H.trend(up, D)
    assert len(t["line"]) == 30 and t["line"][-1] == 179 and t["r1w"] == round((179 / 174 - 1) * 100, 1)


def hold(*w):
    return {"etfTop10MajorConstituentAssets": [{"itemCode": c, "itemName": c, "etfWeight": f"{x}%"} for c, x in w] + [{"itemCode": "Z", "itemName": "Z", "etfWeight": "-"}]}


def test_etf_groups_similar_and_flow():
    L = [item(itemcode="a", amonut=9000), item(itemcode="b", amonut=2000), item(itemcode="c", amonut=3000), item(itemcode="d"), item(itemcode="u", etfTabCode=4)]
    info = {"a": hold(("x", 50), ("y", 30)) | {"cumulativeNetInflowList": {"referenceDate": "2026.12.23", "cumulativeNetInflow1w": "-1억"}},
            "b": hold(("x", 40), ("q", 40)), "c": hold(("q", 80)), "d": hold(("x", 90)), "u": hold(("x", 90))}
    up, dn = bars([100 + i for i in range(80)]), bars([200 - i for i in range(80)])
    e = H.etf(L, D, info, {"a": up, "b": up, "c": up, "d": dn, "u": up})
    assert e["flow"] == "2026-12-23" and row(e, "a")["in1w"] == -1 and row(e, "a")["hold"] == [["x", "x", 50.0, None], ["y", "y", 30.0, None], ["Z", "Z", None, None]]
    assert {c: row(e, c)["rep"] for c in "abcdu"} == {"a": "a", "b": "a", "c": "c", "d": None, "u": "u"}   # 내려가는 것·다른 갈래는 안 묶음


def test_etf_same_index_grouped():
    n = {"a": ("미국S&P500", "S&P 500"), "b": ("미국S&P500 TR", "S&P 500 Total Return Index"), "c": ("미국S&P500액티브", "S&P 500"), "d": ("미국나스닥100", "NASDAQ-100 Total Return Index"),
         "e": ("미국S&P500모멘텀", "S&P500 모멘텀 지수"), "f": ("모름", None), "g": ("모름2", None), "h": ("나스닥100", "NASDAQ 100")}
    e = H.etf([item(itemcode=c, itemname=x[0], etfTabCode=4, amonut=9000 - i) for i, (c, x) in enumerate(n.items())], D, {c: {"etfBaseIndex": x[1]} for c, x in n.items()}, {})
    assert "".join(row(e, c)["all"] for c in "abcdefgh") == "aacdefgd" and row(e, "a")["rep"] is None


def test_changes_use_share_count():
    a = [["1", "가", 10, 100], ["2", "나", 9, 100], ["3", "다", 8, 100], ["", "D INC", None, 50]]
    b = [["1", "가", 20, 100], ["2", "나", 9, 130], ["", "D INC", None, 40], ["5", "마", 3, 10]]
    assert H.changes(a, b) == [["마", "들어옴", None], ["다", "빠짐", None], ["나", "늘림", 30], ["D INC", "줄임", -20]]   # 비중만 바뀐 '가' 는 없음
    assert H.changes(a, [[*h[:3], h[3] * 2] for h in a]) == [] and H.changes([], b) == [] and H.changes(a, []) == []


def test_timefolio_bench_and_log(tmp_path):
    L = [item(itemcode="426030", itemname="TIME 미국나스닥100액티브", etfTabCode=4, amonut=1), item(itemcode="t2", itemname="TIME K컬처액티브", amonut=1),
         item(itemcode="x", itemname="TIME 채권혼합50"), item(itemcode="y")]
    def info(n):
        h = {"etfTop10MajorConstituentAssets": [{"itemCode": "", "itemName": "IONQ", "etfWeight": "-", "stockCount": n}], "returnPerformanceReferenceDate": "2026.12.23",
             "returnPerformanceList": [{"periodTypeCode": "M1", "value": 11}, {"periodTypeCode": "D1", "value": 1}]}
        return {"426030": h, "133690": {"returnPerformanceList": [{"periodTypeCode": "M1", "value": 5}]}}
    a = H.timefolio(L, "2026-11-20", info("1,000"), {}, None)
    assert [(x["code"], x["bm"], x["ret"], x["bret"]) for x in a["e"]] == [("426030", "나스닥100", {"M1": 11}, {"M1": 5}), ("t2", "코스피200", {}, {})] and a["day"] == "2026-12-23" and a["log"] == []
    b = H.timefolio(L, "2026-12-10", info("1,200"), {}, a)
    c = H.timefolio(L, "2026-12-11", {}, {}, b)                 # 하루 못 받아도 기록이 이어짐
    d = H.timefolio(L, D, info("600"), {}, c)
    assert d["log"] == [[D, "426030", "IONQ", "줄임", -50], ["2026-12-10", "426030", "IONQ", "늘림", 20]]
    assert len(H.timefolio(L, "2027-01-20", info("600"), {}, d)["log"]) == 1
    for n, v in ((D, b), ("2026-12-10", a)):
        (tmp_path / f"{n}.json").write_text(json.dumps({"t": v}))
    assert H.prev_time(tmp_path, D) == a and H.prev_time(tmp_path, "2026-12-10") is None


def test_run_steps_are_independent(tmp_path, monkeypatch):
    def boom():
        raise OSError("x")
    monkeypatch.setattr(H, "fetch_themes", boom)
    monkeypatch.setattr(H, "fetch_etf", lambda: [item()])
    monkeypatch.setattr(H, "etf_detail", lambda codes: ({}, {}))
    H.run(tmp_path, tmp_path, D, ["A"], {"A": {"market": "KOSPI", "mcap_eok": 1}}, {"A": "제약"}, D)
    assert (tmp_path / "snap/map.json").exists() and not (tmp_path / "snap/themes.json").exists()
    assert json.loads((tmp_path / f"etf/{D}.json").read_text())["date"] == D


def test_etf_only_same_day(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "fetch_themes", dict)
    monkeypatch.setattr(H, "fetch_etf", lambda: [item()])
    monkeypatch.setattr(H, "etf_detail", lambda codes: ({}, {}))
    H.run(tmp_path, tmp_path, D, ["A"], {}, {"A": "제약"}, "2026-12-28")
    assert not (tmp_path / "etf").exists()


def test_old_themes_kept_when_fetch_fails(tmp_path, monkeypatch):
    import os
    p = tmp_path / "t.json"; p.write_text('{"가": ["1"]}'); os.utime(p, (0, 0))

    def boom():
        raise OSError("x")
    monkeypatch.setattr(H, "fetch_themes", boom)
    assert H.load_themes(p) == {"가": ["1"]}
