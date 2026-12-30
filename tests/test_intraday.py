import json
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from screener import data, intraday as I
from screener.day import KST

DAYS = pd.bdate_range(end="2026-12-30", periods=300)
DAY, PREV = DAYS[-1], DAYS[-2]


def bars(end=PREV, last=100.0):
    ix = DAYS[DAYS <= end]
    c = np.linspace(80, last, len(ix))
    return pd.DataFrame({"open": c, "high": c, "low": c, "close": c, "volume": 1e6}, index=ix)


def q(close, prev=100.0, vol=2e6):
    return {"open": prev, "high": max(close, prev), "low": min(close, prev), "close": close, "volume": vol, "value": close * vol, "prev_close": prev}


class Client:
    calls = 0

    def __init__(self, quotes, last=DAY):
        self.q, self.last = quotes, last

    def index_daily(self, m, n):
        ix = DAYS[DAYS <= self.last][-3:]
        return pd.DataFrame({"close": [100.0, 100.0, 102.0 if m == "KOSPI" else 99.0]}, index=ix)

    def multi_price(self, codes):
        return {c: self.q[c] for c in codes if c in self.q}


@pytest.fixture
def site(tmp_path, monkeypatch):
    codes = [f"{i:06d}" for i in range(12)]
    monkeypatch.setattr(data, "newly_listed", lambda day: set())
    monkeypatch.setattr(data, "universe", lambda: pd.DataFrame({"code": codes, "name": [f"종목{c[-2:]}" for c in codes], "market": ["KOSPI"] * 6 + ["KOSDAQ"] * 6, "mcap_eok": 1000.0}))
    cache = tmp_path / "cache" / "ohlcv-krx.pkl.gz"
    cache.parent.mkdir()
    (cache.parent / "group_map.json").write_text(json.dumps({"groups": {"1": "가", "2": "나"}, "stocks": {c: "1" if i < 6 else "2" for i, c in enumerate(codes)}}))
    return codes, cache, tmp_path / "out"


NOW = datetime(2026, 12, 30, 10, 30, tzinfo=KST)


def test_run_writes_one_small_file_and_leaves_cache_alone(site):
    codes, cache, out = site
    data.save_cache({c: bars() for c in codes}, cache)
    before = {p: p.read_bytes() for p in cache.parent.iterdir()}
    r = I.run(out, cache, Client({c: q(112.0 if i < 6 else 98.0) for i, c in enumerate(codes)}), NOW)
    assert [str(p.relative_to(out)) for p in sorted(out.rglob("*")) if p.is_file()] == ["intraday/flow.json", "intraday/now.json"]
    assert {p: p.read_bytes() for p in cache.parent.iterdir()} == before
    assert json.loads((out / "intraday/now.json").read_text()) == json.loads(json.dumps(r, default=float))
    assert r["date"] == "2026-12-30" and r["index"] == {"KOSPI": 2.0, "KOSDAQ": -1.0} and r["updown"] == {"KOSPI": [6, 0, 0], "KOSDAQ": [0, 0, 6]}
    assert r["strong"] == [["가", 12.0]] and r["weak"] == [["나", -2.0]] and r["up_n"] == 0                      # 거래대금 10억 미만은 급등주 아님
    now = json.loads((out / "intraday/flow.json").read_text())
    assert (now["date"], now["at"][2]) == ("2026-12-30", ":") and now["px"]["000000"][:2] == [112, 12.0] and len(now["px"]) == 12
    assert r["value"][0][:6] == ["000000", "종목00", "가", 112.0, 12.0, 100.0] and len(r["value"]) == 12


def test_missing_day_or_few_quotes_is_an_error_and_other_times_are_skipped(site):
    codes, cache, out = site
    full = {c: q(101.0) for c in codes}
    data.save_cache({c: bars(DAYS[-3]) for c in codes}, cache)
    with pytest.raises(RuntimeError, match="어제"):
        I.run(out, cache, Client(full), NOW)
    data.save_cache({c: bars() for c in codes}, cache)
    with pytest.raises(RuntimeError, match="뿐"):
        I.run(out, cache, Client({c: full[c] for c in codes[:6]}), NOW)
    assert I.run(out, cache, Client(full), NOW.replace(hour=16)) is None and I.run(out, cache, Client(full), NOW.replace(hour=8)) is None
    assert I.run(out, cache, Client(full, last=PREV), NOW) is None                                                # 휴장일
    assert not out.exists()


def test_attach_skips_split_adjusted_and_untraded():
    live = I.attach({"A": bars(), "B": bars(), "C": bars(), "D": bars(DAYS[-4])}, {"A": q(105.0), "B": q(52.0, prev=50.0), "C": q(100.0, vol=0), "D": q(101.0), "E": q(1.0)}, DAY, PREV)
    assert list(live) == ["A"] and live["A"].index[-1] == DAY and live["A"]["close"].iloc[-1] == 105 and len(live["A"]) == 300


def test_every_riser_is_kept():
    codes = [f"{i:06d}" for i in range(30)]
    quotes = {c: q(115.0 + i / 10, vol=2e8) for i, c in enumerate(codes)}
    r, _ = I.build(I.attach({c: bars() for c in codes}, quotes, DAY, PREV), quotes, {c: {"name": c, "market": "KOSPI"} for c in codes}, {}, {"KOSPI": 0.}, DAY, "10:30")
    assert (r["up_n"], len(r["up"]), len(r["value"])) == (30, 30, 20)
