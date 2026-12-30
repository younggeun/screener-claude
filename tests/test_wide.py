import json

import numpy as np
import pandas as pd

from screener import wide


def make(dip, end, vol=300., n=40):
    c = np.r_[np.full(220 + n, 10000.), np.linspace(10100, 15000, 25), np.linspace(14800, dip, 10), np.linspace(dip + 100, end, 5)]
    v = np.r_[np.full(220 + n, 1e6), np.full(25, vol * 1e4), np.full(15, 1.2e6)]
    return c * 1.002, c * .998, c, v


def df(x):
    return pd.DataFrame({"open": x[2], "high": x[0], "low": x[1], "close": x[2], "volume": x[3]}, index=pd.bdate_range(end="2026-12-24", periods=len(x[2])))


def test_on_only_when_held():
    on = lambda *a, **k: bool(wide.flags(*make(*a, **k))["on"].iloc[-1])
    assert on(13000, 14000)
    assert not on(11000, 14000)              # 오른 폭의 60% 넘게 토함
    assert not on(12500, 12600)              # 고점에서 15% 넘게 떨어져 있음
    assert on(13000, 14000, vol=100.)        # 거래량이 안 붙어도 오르고 버티면 올림
    assert on(13000, 14000, n=-10) and on(13000, 14000, n=-220)      # 새로 상장한 종목도 같은 규칙
    assert not on(11000, 14000, n=-10)


def test_no_future_and_last():
    x = make(13000, 14000)
    a, b = wide.flags(*x), wide.flags(*(q[:290] for q in x))
    assert a.iloc[:290].equals(b)
    assert a.iloc[-2:].equals(wide.flags(*x, 2).iloc[-2:])


def test_build(tmp_path):
    live = {"1": df(make(13000, 14000)), "2": df(make(13000, 15500)), "3": df(make(13000, 14700)), "4": df(make(11000, 14000)),
            "5": df(tuple(q[:-1] for q in make(13000, 14000)))}
    live["5"].index = pd.bdate_range(end="2026-12-23", periods=len(live["5"]))
    meta = {k: {"name": "종목" + k, "market": "KOSDAQ", "mcap_eok": 777.0} for k in live}
    rows, more, thin, bars = wide.build(live, meta, "2026-12-24", {"1": "기계"}, ["4", "1", "5"])
    assert {x["mcap_eok"] for x in rows + more + thin} == {777.0}         # 시총 순 정렬용
    assert [x["code"] for x in more] == ["4"] and not more[0]["new"] and len(bars["4"]) == wide.BARS and not thin   # 흐름에 있거나 봉이 없는 종목은 뺌
    assert [(x["code"], x["st"]) for x in rows] == [("2", "오늘 돌파"), ("3", "뚫기 직전"), ("1", "지지 중")]
    assert rows[2]["group"] == "기계" and rows[0]["sup"] is None and rows[0]["top"] == 15030
    assert not any(x["new"] for x in rows[1:])                  # 어제도 있던 종목
    assert all(x["sup"] is None or x["sup"] <= x["close"] for x in rows)
    assert len(bars["1"]) == wide.BARS
    wide.write(tmp_path, "2026-12-24", bars)
    json.dumps(rows)
    assert json.loads((tmp_path / "snap" / "wide.json").read_text())["date"] == "2026-12-24"


def test_new():
    x = make(13000, 13500)
    x[2][-2] = 12600                                            # 어제는 15% 밖
    r = wide.build({"1": df(x)}, {"1": {"name": "가", "market": "KOSDAQ"}}, "2026-12-24", {})[0]
    assert r and r[0]["new"]


def test_wall():
    def one(high, end=14000):
        x = make(13000, end)
        x[0][-200] = high                                       # 60일보다 앞, 1년 안의 고점
        return wide.build({"1": df(x)}, {"1": {"name": "가", "market": "KOSDAQ"}}, "2026-12-24", {})[0][0]
    assert one(18000)["wall"] == 18000 and one(18000)["top"] == 15030
    assert one(15200)["wall"] is None                           # 2% 안은 같은 자리
    assert one(10020)["wall"] is None
    assert one(15500, 15800)["wall"] is None                    # 이미 종가로 넘음
    assert one(18000, 15800)["wall"] == 18000                   # 오늘 돌파해도 위에 남은 자리는 표시
    x = make(13000, 14000)
    x[0][-wide.YEAR - 1] = 30000                                # 1년보다 오래된 고점은 안 봄
    assert wide.build({"1": df(x)}, {"1": {"name": "가", "market": "KOSDAQ"}}, "2026-12-24", {})[0][0]["wall"] is None


def test_thin():
    x = make(13000, 14000)
    d = {k: df((*x[:3], x[3] * m)) for k, m in (("1", 1), ("2", .11), ("3", .08), ("4", .04), ("5", .11))}   # 거래대금만 다름
    meta = {k: {"name": k, "market": "KOSDAQ"} for k in d}
    rows, more, thin, bars = wide.build(d, meta, "2026-12-24", {}, ["5"])
    assert [r["code"] for r in rows] == ["1"] and [r["code"] for r in more] == ["5"]
    assert [r["code"] for r in thin] == ["2", "3"] and all(15 <= r["value_eok"] < 30 for r in thin) and "2" in bars and "4" not in bars


def test_young_same_rule():
    x = make(13000, 14000)
    for m in (150, 200, 259):                                   # 필요한 날이 다 있으면 긴 종목과 판정이 같음
        a, b = wide.flags(*x, 2).iloc[-2:], wide.flags(*(q[-m:] for q in x), 2).iloc[-2:]
        assert a["on"].tolist() == b["on"].tolist() and (b["p"] + len(x[2]) - m).tolist() == a["p"].tolist()
    c = np.array([20000., 26000, 28000, 26000, 30000, 31000, 33000])
    d = df((c * 1.01, c * .97, c, np.full(7, 1e6)))
    meta = {"9": {"name": "새회사", "market": "KOSDAQ"}}
    day = lambda k: wide.build({"9": d.iloc[:k]}, meta, str(d.index[k - 1])[:10], {}, (), {"9"})[0]   # noqa: E731
    assert not day(4) and day(5)[0]["ipo"] and day(5)[0]["new"] and not day(6)[0]["new"]
    c2 = c * [1, 1, 1, .8, .7, .7, .7]                          # 상장 뒤 밀린 종목은 안 올림
    assert not wide.build({"9": df((c2 * 1.01, c2 * .97, c2, np.full(7, 1e6)))}, meta, "2026-12-24", {})[0]
    assert "ipo" not in wide.build({"9": d}, meta, "2026-12-24", {})[0][0]      # 오래 멈췄다 다시 거래되는 회사
