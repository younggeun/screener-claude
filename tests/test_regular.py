"""정규장 봉 맞추기: 애프터마켓이 섞인 오늘 봉을 15:30 까지의 값으로."""
import json
from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from screener import closecheck as K
from screener import regular as R
from screener.day import KST

S = pd.Timestamp("2026-12-28")
COLS = ["open", "high", "low", "close", "volume"]


def minutes(vals: dict[str, tuple]) -> pd.DataFrame:
    return pd.DataFrame([(*v, 1.0) for v in vals.values()], columns=COLS, index=pd.to_datetime([f"2026-12-28 {t}" for t in vals]))


def full_day(high_at="09:30", low_at="10:00") -> pd.DataFrame:
    t = [f"{x:%H:%M}" for x in pd.date_range("2026-12-28 09:00", "2026-12-28 15:19", freq="min")] + ["15:30"]
    d = minutes({x: (100.0, 101.0, 99.0, 100.0) for x in t})
    d.loc[f"2026-12-28 {high_at}", "high"] = 120.0
    d.loc[f"2026-12-28 {low_at}", "low"] = 90.0
    d.iloc[-1, :4] = 98.0
    return d


class Client:
    def __init__(self, frames, fail=()):
        self.f, self.fail, self.calls = frames, set(fail), []

    def minute_day(self, code, day, until="153000", pages=4):
        self.calls.append((code, until))
        if code in self.fail:
            raise RuntimeError("network")
        d = self.f.get(code, minutes({}))
        return d[d.index <= pd.Timestamp(f"{day} {until[:2]}:{until[2:4]}")].iloc[-R.PAGE * pages:]


def bar(o, h, lo, c, last=S):
    return pd.DataFrame([[50, 60, 40, 55, 9], [o, h, lo, c, 7]], columns=COLS, dtype=float, index=[last - pd.Timedelta(days=3), last])


def test_low_from_after_market_is_dropped_and_volume_kept():
    p = {"A": bar(100, 120, 85, 86)}                       # 저가 85·종가 86 은 애프터마켓
    before = p["A"]
    got = R.fix(p, S, Client({"A": full_day()}), {})
    assert p["A"].iloc[-1].tolist() == [100, 120, 90, 98, 7] and p["A"].iloc[0].tolist() == [50, 60, 40, 55, 9]
    assert got["minutes"] == 1 and got["changed"] == 1 and before["close"].iloc[-1] == 86   # 원본 프레임은 그대로


def test_stops_as_soon_as_day_range_is_covered():
    c = Client({"A": full_day("14:00", "14:30"), "B": full_day("09:00", "09:00")})
    assert R.from_minutes(c, "A", S.date(), 120, 90) == (120, 90, 98) and len(c.calls) == 1
    c.calls.clear()
    assert R.from_minutes(c, "B", S.date(), 120, 90) == (120, 90, 98) and len(c.calls) == 4


def test_thin_stock_and_no_regular_trade():
    thin = Client({"A": minutes({"09:05": (10, 11, 10, 11), "13:00": (12, 12, 12, 12)})})
    assert R.from_minutes(thin, "A", S.date(), 13, 9) == (12, 10, 12) and len(thin.calls) == 1   # 종가 단일가 체결 없음 → 마지막 체결가
    p = {"A": bar(10, 10, 10, 10)}
    assert R.fix(p, S, Client({"A": minutes({"17:00": (10, 10, 10, 10)})}), {})["no_trade"] == 1
    assert len(p["A"]) == 1                                                                       # 오늘은 거래 없던 날


def test_late_closing_auction_is_included():
    c = Client({"A": minutes({"15:19": (10, 10, 10, 10), "15:32": (12, 12, 12, 12)})})
    assert R.from_minutes(c, "A", S.date(), 12, 10) == (12, 10, 12)


def test_saved_bars_need_no_calls_and_other_days_are_left_alone():
    c = Client({})
    p = {"A": bar(100, 125, 85, 86), "B": bar(1, 1, 1, 1, S - pd.Timedelta(days=1))}
    old = p["B"]
    got = R.fix(p, S, c, {"A": [100, 120, 90, 98]})
    assert p["A"].iloc[-1].tolist() == [100, 120, 90, 98, 7] and p["B"] is old and not c.calls and got["saved"] == 1


def test_failed_stock_is_removed_and_many_failures_stop_the_scan():
    p = {"A": bar(100, 120, 85, 86), "X": bar(1, 2, 1, 2)}
    c = Client({"A": full_day()}, fail={"X"})
    assert R.fix(p, S, c, {})["failed"] == ["X"] and "X" not in p and [x for x, _ in c.calls].count("X") == 2
    with pytest.raises(K.NotFinal):
        R.fix({f"X{i}": bar(1, 2, 1, 2) for i in range(5)}, S, Client({}, fail={f"X{i}" for i in range(5)}), {})
    with pytest.raises(K.NotFinal):                                                               # 시간 초과
        R.fix({f"A{i}": bar(1, 2, 1, 2) for i in range(5)}, S, Client({}), {}, budget=-1)


class Snap(Client):
    def __init__(self, close=98.0):
        super().__init__({c: full_day() for c in K.CODES})
        self.close = close

    def multi_price(self, codes):
        return {c: {"open": 100.0, "high": 120.0, "low": 90.0, "close": self.close, "volume": 5.0 if c != "HALT" else 0.0} for c in codes}


def at(h, m):
    return datetime(2026, 12, 28, h, m, tzinfo=KST)


def test_snap_only_between_1540_and_1559_and_must_match_1530(tmp_path):
    codes = [*K.CODES, "HALT"]
    j = R.snap(Snap(), codes, at(15, 50))
    assert j["date"] == "2026-12-28" and len(j["bars"]) == 10 and j["bars"]["005930"] == [100, 120, 90, 98]
    for t in (at(15, 39), at(15, 59), at(18, 10)):
        with pytest.raises(ValueError):
            R.snap(Snap(), codes, t)
    with pytest.raises(ValueError):
        R.snap(Snap(close=97.0), codes, at(15, 50))
    f = tmp_path / "bars.json"
    f.write_text(json.dumps(j))
    assert R.load(f, S)["005930"][3] == 98 and R.load(f, S + pd.Timedelta(days=1)) == {} and R.load(tmp_path / "x", S) == {}


def test_random_days_match_plain_range():
    rng = np.random.default_rng(1)
    for _ in range(30):
        t = sorted(rng.choice(380, int(rng.integers(1, 380)), replace=False))
        base = pd.Timestamp("2026-12-28 09:00")
        px = rng.integers(90, 111, len(t)).astype(float)
        d = pd.DataFrame({"open": px, "high": px + 1, "low": px - 1, "close": px, "volume": 1.0}, index=[base + pd.Timedelta(minutes=int(x)) for x in t])
        hi, lo = d["high"].max(), d["low"].min()
        got = R.from_minutes(Client({"A": d}), "A", S.date(), max(hi, rng.integers(90, 120)), min(lo, rng.integers(80, 110)))
        assert got == (hi, lo, px[-1])


def test_refresh_keeps_only_finished_days(tmp_path, monkeypatch):
    from screener import data
    old, y = bar(1, 2, 1, 2, S - pd.Timedelta(days=1)), S - pd.Timedelta(days=1)
    f = tmp_path / "c.pkl.gz"
    data.save_cache({"A": old}, f)

    def fake(code, count=0):
        d = pd.concat([old.assign(volume=[9.0, 70.0]), bar(5, 5, 5, 5).iloc[-1:]])      # 어제 거래량이 밤사이 늘어남 + 오늘 봉
        return d
    monkeypatch.setattr(data, "ohlcv", fake)
    assert R.refresh(["A"], f, S) == (1, 0)
    got = data.load_cache(f)["A"]
    assert got.index[-1] == y and got["volume"].iloc[-1] == 70


def test_snap_saves_when_minutes_are_late_and_evening_checks_first(monkeypatch):
    late = Snap()
    late.f = {}                                                       # 15:40 에 분봉이 아직 안 나옴
    assert len(R.snap(late, [*K.CODES], at(15, 40))["bars"]) == 10
    good = {c: [100, 120, 90, 98] for c in K.CODES}
    assert R.trusted(Snap(), good, S) is good and R.trusted(Snap(), {}, S) == {}
    assert R.trusted(Snap(), {c: [100, 120, 90, 97] for c in K.CODES}, S) == {} and R.trusted(late, good, S) is good


def test_today_minutes_fill_in_when_past_day_query_is_empty():
    now = datetime.now(KST).date()

    class Today:
        def minute_day(self, code, day, pages=1):
            return minutes({})

        def minute_today(self, code, until, pages):
            return pd.DataFrame({"close": [98.0], "volume": [vol]}, index=pd.to_datetime([f"{now} 15:30"]))
    vol = 5
    assert K.against(Today(), now, {"005930": 98.0, "000660": 97.0})[0] == 2
    vol = 0                                                           # 단일가가 아직 안 들어와 15:19 가격으로 채운 빈 봉
    assert K.against(Today(), now, {"005930": 98.0, "000660": 97.0}) == (0, [])


def test_missing_closing_auction_is_taken_from_todays_minutes(monkeypatch):
    """지난 날짜용 분봉이 15:19 에서 끝나면 당일 분봉의 15:30 단일가를 종가로. 그래도 없으면 마지막 체결가."""
    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 28, 18, 20, tzinfo=tz)
    monkeypatch.setattr(R, "datetime", Now)
    day = full_day()

    class Cut(Client):
        today = day.iloc[-30:]

        def minute_today(self, code, until, pages):
            self.calls.append((code, "today"))
            return self.today
    c = Cut({"A": day.iloc[:-1]})                                     # 15:30 봉이 빠져서 옴
    assert R.from_minutes(c, "A", S.date(), 120.0, 90.0) == (120.0, 90.0, 98.0)
    c.today = day.iloc[-30:-1]                                        # 단일가 거래가 정말 없던 종목
    assert R.from_minutes(c, "A", S.date(), 120.0, 90.0)[2] == 100.0
    c.today = day.iloc[-30:].assign(volume=[1.0] * 29 + [0.0])        # 15:30 이 거래량 0 인 채움 봉
    assert R.from_minutes(c, "A", S.date(), 120.0, 90.0)[2] == 100.0
    whole = Cut({"A": day})
    assert R.from_minutes(whole, "A", S.date(), 120.0, 90.0)[2] == 98.0 and ("A", "today") not in whole.calls


def test_load_uses_dated_file_when_automatic_save_failed(tmp_path):
    f = tmp_path / "bars.json"
    (tmp_path / "2026-12-28.json").write_text(json.dumps({"date": "2026-12-28", "bars": {"A": [1, 2, 1, 2]}}))
    assert R.load(f, S) == {"A": [1, 2, 1, 2]} and R.load(f, S + pd.Timedelta(days=1)) == {}
    f.write_text(json.dumps({"date": "2026-12-24", "bars": {"A": [9, 9, 9, 9]}}))
    assert R.load(f, S)["A"][3] == 2
