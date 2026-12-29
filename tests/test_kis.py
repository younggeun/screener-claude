"""한투 클라이언트: 네트워크 없이 가짜 응답으로 확인."""
from __future__ import annotations

import datetime as dt
import time
import json
import os
import stat

import pandas as pd
import pytest

import kis
from kis.client import KisClient, KisError
from screener import data


class Resp:
    def __init__(self, status, j, headers=None):
        self.status_code, self._j, self.headers = status, j, headers or {}

    def json(self):
        return self._j


def bars_json(start: dt.date, n: int) -> dict:
    """start부터 과거로 n개 영업일 (최신이 앞)."""
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append({"stck_bsop_date": d.strftime("%Y%m%d"), "stck_oprc": "100", "stck_hgpr": "110",
                        "stck_lwpr": "90", "stck_clpr": "105", "acml_vol": "1000", "acml_tr_pbmn": "1"})
        d -= dt.timedelta(days=1)
    return {"rt_cd": "0", "msg_cd": "MCA00000", "msg1": "ok", "output1": {}, "output2": out}


class FakeSession:
    def __init__(self):
        self.posts, self.gets = 0, []
        self.fail_next = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.posts += 1
        assert url.endswith("/oauth2/tokenP")
        return Resp(200, {"access_token": "TOKEN-SECRET", "expires_in": 86400,
                          "access_token_token_expired": "x"})

    def get(self, url, params=None, headers=None, timeout=None):
        self.gets.append((url, dict(params), headers["tr_id"]))
        if self.fail_next:
            return self.fail_next.pop(0)
        if "itemchartprice" in url:
            cursor = dt.datetime.strptime(params["FID_INPUT_DATE_2"], "%Y%m%d").date()
            start = dt.datetime.strptime(params["FID_INPUT_DATE_1"], "%Y%m%d").date()
            j = bars_json(cursor, 100)
            j["output2"] = [b for b in j["output2"] if b["stck_bsop_date"] >= start.strftime("%Y%m%d")]
            return Resp(200, j)
        return Resp(200, {"rt_cd": "0", "output": {"stck_prpr": "70000", "per": "12.3"}})


@pytest.fixture
def client(tmp_path):
    c = KisClient("APPKEY-SECRET", "APPSECRET-SECRET", env="prod", cache_dir=tmp_path, rate=1000)
    c.session = FakeSession()
    return c


def test_daily_paginates_back(client):
    df = client.daily("005930", 300)
    assert len(df) == 300
    assert df.index.is_monotonic_increasing and not df.index.duplicated().any()
    assert list(df.columns[:5]) == ["open", "high", "low", "close", "volume"]
    assert len(client.session.gets) >= 3
    assert all(tr == "FHKST03010100" for _, _, tr in client.session.gets)


def test_index_paginates_with_50_per_page(client):
    def get(url, params=None, headers=None, timeout=None):
        cursor = dt.datetime.strptime(params["FID_INPUT_DATE_2"], "%Y%m%d").date()
        j = bars_json(cursor, 50)
        for b in j["output2"]:
            b.update(bstp_nmix_prpr="2500", bstp_nmix_oprc="2490", bstp_nmix_hgpr="2510", bstp_nmix_lwpr="2480")
        j["output2"] = [b for b in j["output2"] if b["stck_bsop_date"] >= params["FID_INPUT_DATE_1"]]
        return Resp(200, j)
    client.session.get = get
    df = client.index_daily("KOSPI", 300)
    assert len(df) == 300 and df["close"].iloc[-1] == 2500


def test_token_cached_on_disk_and_private(client, tmp_path):
    client.price("005930")
    client.price("005930")
    assert client.session.posts == 1
    f = next(tmp_path.glob("token-prod-*.json"))
    assert stat.S_IMODE(os.stat(f).st_mode) == 0o600
    assert "APPKEY" not in f.name
    # 새 클라이언트(다른 프로세스 흉내)도 파일 캐시를 재사용
    c2 = KisClient("APPKEY-SECRET", "APPSECRET-SECRET", env="prod", cache_dir=tmp_path, rate=1000)
    c2.session = FakeSession()
    c2.price("005930")
    assert c2.session.posts == 0


def test_rejects_non_quote_paths(client):
    with pytest.raises(KisError) as e:
        client.get("/uapi/domestic-stock/v1/trading/order-cash", {})
    assert e.value.msg_cd == "NOT_ALLOWED"
    assert client.session.gets == []


def test_retries_rate_limit_then_succeeds(client):
    client.session.fail_next = [Resp(500, {"rt_cd": "1", "msg_cd": "EGW00201", "msg1": "초당 거래건수를 초과"})]
    assert client.price("005930")["price"] == 70000


def test_error_carries_codes_not_secrets(client):
    client.session.fail_next = [Resp(200, {"rt_cd": "1", "msg_cd": "OPSQ0002", "msg1": "bad"})]
    with pytest.raises(KisError) as e:
        client.price("005930")
    assert e.value.msg_cd == "OPSQ0002"
    assert "SECRET" not in str(e.value) and "SECRET" not in repr(client)


def test_screener_falls_back_to_kis(monkeypatch, client):
    monkeypatch.setattr(data, "_ohlcv_naver", lambda s, n: (_ for _ in ()).throw(RuntimeError("naver down")))
    monkeypatch.setattr(data, "_kis_ready", lambda: True)
    monkeypatch.setattr(kis, "get_client", lambda: client)
    df = data.ohlcv("005930", 120)
    assert len(df) == 120 and df["close"].iloc[-1] == 105


def test_screener_uses_kis_first_when_keys(monkeypatch, client):
    """키가 있으면 네이버(시간외 섞인 종가)를 부르지 않고 한투(KRX 종가)에서 받는다."""
    called = []
    monkeypatch.setattr(data, "_ohlcv_naver", lambda s, n: called.append(s))
    monkeypatch.setattr(data, "_kis_ready", lambda: True)
    monkeypatch.setattr(kis, "get_client", lambda: client)
    monkeypatch.delenv("SCREENER_SOURCE", raising=False)
    data.SERVED.clear()
    df = data.ohlcv("005930", 120)
    assert len(df) == 120 and called == []
    assert data.SERVED == {"한투": 1} and data.source_note().startswith("한투")


def test_screener_kis_fails_then_naver(monkeypatch):
    naver = pd.DataFrame({"open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0], "volume": [1.0]},
                         index=pd.to_datetime(["2026-12-16"]))
    monkeypatch.setattr(data, "_kis_ready", lambda: True)
    monkeypatch.setattr(data, "_ohlcv_kis", lambda s, n: (_ for _ in ()).throw(RuntimeError("kis down")))
    monkeypatch.setattr(data, "_ohlcv_naver", lambda s, n: naver)
    data.SERVED.clear()
    assert data.ohlcv("005930", 1) is naver
    assert data.SERVED == {"네이버": 1} and "시간외" in data.source_note()


def test_screener_kis_budget_falls_back_to_naver(monkeypatch):
    """종목 일봉이 한투 시간 예산을 넘기면 남은 종목은 네이버로 (지수는 계속 한투)."""
    one = pd.DataFrame({"open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0], "volume": [1.0]},
                       index=pd.to_datetime(["2026-12-16"]))
    kis_calls = []
    monkeypatch.setattr(data, "_kis_ready", lambda: True)
    monkeypatch.setattr(data, "_ohlcv_kis", lambda s, n: kis_calls.append(s) or one)
    monkeypatch.setattr(data, "_ohlcv_naver", lambda s, n: one)
    monkeypatch.delenv("SCREENER_SOURCE", raising=False)
    data.SERVED.clear()
    monkeypatch.setattr(data, "_kis_deadline", None)
    data.ohlcv("005930", 1)
    monkeypatch.setattr(data, "_kis_deadline", time.monotonic() - 1)
    data.ohlcv("000660", 1)
    data.ohlcv("KOSPI", 1)
    assert kis_calls == ["005930", "KOSPI"] and data.SERVED == {"한투": 2, "네이버": 1}


def test_screener_source_naver_override(monkeypatch):
    order = []
    df = pd.DataFrame({"open": [1.0], "high": [1.0], "low": [1.0], "close": [1.0], "volume": [1.0]},
                      index=pd.to_datetime(["2026-12-16"]))
    monkeypatch.setattr(data, "_kis_ready", lambda: True)
    monkeypatch.setattr(data, "_ohlcv_kis", lambda s, n: order.append("kis") or df)
    monkeypatch.setattr(data, "_ohlcv_naver", lambda s, n: order.append("naver") or df)
    monkeypatch.setenv("SCREENER_SOURCE", "naver")
    data.ohlcv("005930", 1)
    assert order == ["naver"]


def test_screener_without_keys_keeps_naver_error(monkeypatch):
    monkeypatch.setattr(data, "_ohlcv_naver", lambda s, n: (_ for _ in ()).throw(RuntimeError("naver down")))
    monkeypatch.setattr(data, "_kis_ready", lambda: False)
    with pytest.raises(RuntimeError, match="naver down"):
        data.ohlcv("005930", 120)


def test_token_rate_limit_waits_once_then_succeeds(client, monkeypatch):
    import kis.client as kc
    slept = []
    monkeypatch.setattr(kc.time, "sleep", lambda s: slept.append(s))
    posts = []

    def post(url, json=None, headers=None, timeout=None):
        posts.append(1)
        if len(posts) == 1:
            return Resp(403, {"error_code": "EGW00133", "error_description": "1분당 1회"})
        return Resp(200, {"access_token": "T", "expires_in": 86400})
    client.session.post = post
    assert client.token() == "T"
    assert len(posts) == 2 and slept and 55 < max(slept) <= 61.5


def test_quick_today_appends_bar_and_skips_adjusted(monkeypatch, tmp_path):
    import numpy as np
    import pandas as pd
    import kis as kis_pkg
    from screener import config, data

    days = pd.bdate_range("2025-06-02", periods=config.MIN_CANDLES + 5)
    hist = days[:-1]

    def frame(c):
        x = pd.Series(np.full(len(hist), float(c)), index=hist)
        return pd.DataFrame({"open": x, "high": x, "low": x, "close": x, "volume": 1000.0})

    cache = {"000001": frame(100), "000002": frame(200), "000003": frame(300).iloc[:-3]}
    data.save_cache(cache, tmp_path / "c.pkl.gz")
    calls = []

    class Fake:
        def multi_price(self, codes):
            calls.append(list(codes))
            return {"000001": {"open": 101, "high": 105, "low": 99, "close": 104, "volume": 5000, "value": 1, "prev_close": 100},
                    "000002": {"open": 100, "high": 101, "low": 99, "close": 100, "volume": 9000, "value": 1, "prev_close": 100}}

    monkeypatch.setattr(data, "_kis_ready", lambda: True)
    monkeypatch.delenv("SCREENER_SOURCE", raising=False)
    monkeypatch.setattr(kis_pkg, "get_client", lambda: Fake())
    slow = []
    monkeypatch.setattr(data, "ohlcv", lambda code, n=0: slow.append(code) or frame(1))
    today_bar = pd.DataFrame({"open": [101.0], "high": [105.0], "low": [99.0], "close": [104.0], "volume": [5000.0]}, index=[days[-1]])
    monkeypatch.setattr(data, "_ohlcv_kis", lambda code, n: today_bar)
    data.SERVED.clear()
    out, failed = data.load_all(list(cache), tmp_path / "c.pkl.gz", days)
    assert calls == [["000001", "000002"]]          # 하루 넘게 빈 000003은 묶음 대상 아님
    assert out["000001"].index[-1] == days[-1] and out["000001"]["close"].iloc[-1] == 104
    assert "000002" in slow and "000003" in slow     # 전일 종가 불일치(수정주가 변경) → 종목별로
    assert "000001" not in slow and data.SERVED["한투 묶음"] == 1 and not failed


def test_load_all_short_history_and_no_bars(monkeypatch, tmp_path):
    """상장한 지 얼마 안 된 종목은 오늘 봉만 붙이고, 오후에 일봉이 없던 종목은 그날만 안 묻는다."""
    import pandas as pd
    import kis as kis_pkg
    from screener import data
    days = pd.bdate_range("2026-12-01", periods=10)
    old = pd.DataFrame({k: 100.0 for k in ("open", "high", "low", "close", "volume")}, index=days[:-1])
    f = tmp_path / "c.pkl.gz"
    data.save_cache({"000001": old}, f)
    r = {"open": 101, "high": 105, "low": 99, "close": 104, "volume": 5000, "value": 1, "prev_close": 100}
    monkeypatch.setattr(kis_pkg, "get_client", lambda: type("F", (), {"multi_price": lambda self, c: {"000001": r}})())
    monkeypatch.setattr(data, "_kis_ready", lambda: True)
    monkeypatch.delenv("SCREENER_SOURCE", raising=False)
    monkeypatch.setattr(data, "_quick_matches_daily", lambda *a: True)
    monkeypatch.setattr(data, "NO_BARS", set())
    asked = []
    monkeypatch.setattr(data, "ohlcv", lambda code, n=0: asked.append(code) or old.iloc[:0])
    data.save_no_bars(f, ["000009"], days[-1])
    out, failed = data.load_all(["000001", "000008", "000009"], f, days)
    assert len(out["000001"]) == 10 and out["000001"]["close"].iloc[-1] == 104
    assert asked == ["000008"] and failed == ["000008", "000009"] and data.NO_BARS == {"000008", "000009"}
    monkeypatch.setattr(data, "NO_BARS", set())
    data.save_no_bars(f, ["000009"], days[-2])                    # 어제 적은 것은 쓰지 않음
    asked.clear()
    data.load_all(["000009"], f, days)
    assert asked == ["000009"]


def test_multi_price_keeps_every_chunk(monkeypatch, tmp_path):
    from kis.client import KisClient
    c = KisClient("k", "s", cache_dir=tmp_path)
    monkeypatch.setattr(c, "get", lambda path, p: ({"output": [{"inter_shrn_iscd": v} for k, v in p.items() if "ISCD" in k]}, {}))
    codes = [f"{i:06d}" for i in range(95)]
    assert list(c.multi_price(codes)) == codes


def test_sector_rows_handed_over(tmp_path, monkeypatch):
    import datetime as dt
    from kis import sectors
    raw = {"KOSPI": {"index": {"r1m": 1.23}, "sectors": [{"name": "전기", "r1m": None}]}}
    sectors.keep_rows(tmp_path, raw)
    assert sectors.kept_rows(tmp_path) == raw
    p = tmp_path / "sector-rows.json"
    j = json.loads(p.read_text())
    j["at"] = (dt.datetime.now(sectors.KST) - dt.timedelta(minutes=sectors.ROWS_MIN + 1)).isoformat()
    p.write_text(json.dumps(j))
    assert sectors.kept_rows(tmp_path) == {} and sectors.kept_rows(tmp_path / "x") == {}


def test_quick_today_dropped_when_daily_disagrees(monkeypatch, tmp_path):
    import pandas as pd
    from screener import data
    days = pd.bdate_range("2026-01-05", periods=3)
    bar = pd.DataFrame({"open": [1.0], "high": [2.0], "low": [1.0], "close": [2.0], "volume": [1.0]}, index=[days[-1]])
    other = bar.assign(close=2.1)
    monkeypatch.setattr(data, "_ohlcv_kis", lambda code, n: other)
    assert not data._quick_matches_daily({"000001": bar}, days[-1])
    assert data._quick_matches_daily({"000001": bar}, days[-1], moving=True)          # 애프터마켓 중엔 종가가 움직여도 됨
    monkeypatch.setattr(data, "_ohlcv_kis", lambda code, n: bar.assign(open=1.1))
    assert not data._quick_matches_daily({"000001": bar}, days[-1], moving=True)
    monkeypatch.setattr(data, "_ohlcv_kis", lambda code, n: bar)
    assert data._quick_matches_daily({"000001": bar}, days[-1])


@pytest.mark.parametrize("count", [5, 10, 100, 300])
def test_daily_stops_without_extra_empty_page(client, count):
    df = client.daily("005930", count)
    assert len(df) == count
    n = len(client.session.gets)
    pages = -(-int(count * 1.6 + 10) * 5 // 7 // 100)   # 범위 안 영업일 / 100 (올림)
    assert n <= max(1, pages) + 1, n                     # 예전엔 마지막에 빈 페이지를 한 번 더 불렀다
    assert n <= 4


def test_mcp_daily_live_and_index_live(monkeypatch):
    from kis_mcp import server as S
    S._cache.clear()
    d, _ = S._phase()
    idx = pd.to_datetime(pd.bdate_range(end=d, periods=300))
    base = pd.DataFrame({"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0, "value": 1.0}, index=idx)
    calls = {"daily": 0, "index": []}

    class C:
        def daily(self, c, n):
            calls["daily"] += 1
            return base.copy()

        def index_daily(self, m, n):
            calls["index"].append(n)
            return base.iloc[-n:].assign(close=9.0) if n < 300 else base.copy()
    cl = C()
    px = {"price": 3.0, "open": 1.1, "high": 3.2, "low": 1.0, "volume": 99.0, "value": 5.0}
    a = S._daily_live(cl, "005930", px)
    b = S._daily_live(cl, "005930", None)
    assert calls["daily"] == 1                                  # 과거분은 한 번만
    if a.index[-1].strftime("%Y-%m-%d") == d:
        assert a["close"].iloc[-1] == 3.0 and a["volume"].iloc[-1] == 99.0
    assert b["close"].iloc[-1] == 1.5                           # 캐시 원본은 안 바뀜

    # 사이트 과거분이 없으면: 최근 10개 + 한투 300개 (그날 캐시)
    monkeypatch.setattr(S, "_site_hist", lambda kind, key: None)
    i1 = S._index_live(cl, "KOSPI")
    S._index_live(cl, "KOSPI")
    assert calls["index"] == [10, 300] and len(i1) == 300 and (i1["close"].iloc[-10:] == 9.0).all()

    # 사이트 과거분(어제까지)이 있으면: 최근 10개 한 번만 받는다
    S._cache.clear(); calls["index"].clear()
    site = base.iloc[:-1][["open", "high", "low", "close", "volume"]]
    monkeypatch.setattr(S, "_site_hist", lambda kind, key: site)
    i2 = S._index_live(cl, "KOSDAQ")
    assert calls["index"] == [10] and len(i2) == 300 and i2.index.is_unique
    assert (i2["close"].iloc[-10:] == 9.0).all() and i2["close"].iloc[-11] == 1.5


def test_stitch_refuses_gap():
    from kis_mcp import server as S
    hist = pd.DataFrame({"close": [1.0, 2.0]}, index=pd.to_datetime(["2026-01-02", "2026-01-05"]))
    recent = pd.DataFrame({"close": [3.0]}, index=pd.to_datetime(["2026-01-07"]))
    assert S._stitch(hist, recent, 300) is None                 # 1/6이 비면 이어 붙이지 않음
    recent = pd.DataFrame({"close": [2.5, 3.0]}, index=pd.to_datetime(["2026-01-05", "2026-01-06"]))
    assert S._stitch(hist, recent, 300)["close"].tolist() == [1.0, 2.5, 3.0]


def test_histsnap_roundtrip():
    from kis.histsnap import pack, unpack
    df = pd.DataFrame({"open": [1.0, 2.0], "high": 3.0, "low": 0.5, "close": [1.23456, 2.0], "volume": 5.0},
                      index=pd.to_datetime(["2026-01-02", "2026-01-05"]))
    back = unpack(json.loads(json.dumps(pack(df))))
    assert back["close"].round(4).tolist() == [1.2346, 2.0] and list(back.index) == list(df.index)


def test_mcp_minute_windows_fixed_grid():
    from kis_mcp import server as S
    assert S._minute_windows("1005") == ["090000", "093000", "100000", "100500"]
    w = S._minute_windows("1645")
    assert w[0] == "090000" and w[-1] == "153000" and len(w) == 14


def test_rate_limit_slows_then_recovers(client, monkeypatch):
    monkeypatch.setattr("kis.client.time.sleep", lambda s: None)
    base = client._interval
    client.session.fail_next = [Resp(500, {"rt_cd": "1", "msg_cd": "EGW00201", "msg1": "초당 거래건수를 초과하였습니다."})] * 4
    assert client.price("005930")["price"] == 70000          # 4번 거절돼도 6번 안에 성공
    assert client.rate_hits == 4 and client._interval > base  # 간격이 넓어짐
    for _ in range(200):
        client._paced(False)
    assert client._interval == base                          # 성공이 이어지면 원래대로


def test_krx_close_fix_replaces_naver_today_bar(monkeypatch):
    """네이버 오늘 봉(넥스트레이드 애프터마켓 섞임)을 한투 정규장 시세로 바꾼다 — 2026-12-17 안랩 사례."""
    import pandas as pd
    import kis as kis_pkg
    from screener import data
    days = pd.to_datetime(["2026-12-16", "2026-12-17"])
    naver = pd.DataFrame({"open": [277000.0, 250500.0], "high": [297000.0, 318500.0], "low": [230500.0, 241500.0],
                          "close": [245000.0, 318500.0], "volume": [1.0, 2.0]}, index=days)
    kisbar = pd.DataFrame({"open": [1.0, 1.0], "high": [1.0, 1.0], "low": [1.0, 1.0], "close": [1.0, 1.0],
                           "volume": [1.0, 1.0]}, index=days)

    class Fake:
        def multi_price(self, codes):
            assert codes == ["053800"]                    # 한투로 받은 종목은 건드리지 않음
            return {"053800": {"open": 250500, "high": 309500, "low": 241500, "close": 308000,
                               "volume": 1383847, "value": 1, "prev_close": 245000}}

    monkeypatch.setattr(data, "_kis_ready", lambda: True)
    monkeypatch.setattr(kis_pkg, "get_client", lambda: Fake())
    data.SERVED.clear()
    data.NAVER_CODES.clear()
    data.NAVER_CODES.add("053800")
    prices = {"053800": naver, "000660": kisbar}
    assert data.krx_close_fix(prices, days[-1]) == 1
    last = prices["053800"].iloc[-1]
    assert last["close"] == 308000 and last["high"] == 309500
    assert round((last["close"] / prices["053800"]["close"].iloc[-2] - 1) * 100, 2) == 25.71
    assert naver["close"].iloc[-1] == 318500                 # 원본 프레임은 그대로
    assert prices["000660"] is kisbar and not data.NAVER_CODES
    data.SERVED["한투"] += 5
    data.SERVED["네이버"] += 1
    assert "1건은 오늘 봉을 한투 정규장 시세로 교체" in data.source_note()


def test_kosdaq_sectors_always_include_the_three_often_missing(monkeypatch):
    c = KisClient.__new__(KisClient)
    row = lambda k, n: {"bstp_cls_code": k, "hts_kor_isnm": n, "bstp_nmix_prpr": "10", "bstp_nmix_prdy_ctrt": "1", "acml_tr_pbmn": "5", "acml_tr_pbmn_rlim": "1"}  # noqa: E731
    rows, asked, down = [row("1006", "일반서비스"), row("1010", "건설")], [], set()

    def daily(code, count):
        asked.append(code)
        if code in down:
            raise KisError("x", None, "E", "m")
        return pd.DataFrame({"close": [100.0, 102.0], "value": [1.0, 7.0]}, index=pd.to_datetime(["2026-12-28", "2026-12-29"]))
    monkeypatch.setattr(c, "get", lambda *a, **k: ({"output2": rows}, None), raising=False)
    monkeypatch.setattr(c, "index_daily", daily, raising=False)
    q = {x["code"]: x for x in c.sector_quotes("KOSDAQ")}
    assert set(q) == {"1006", "1010", "1032", "1033"} and asked == ["1032", "1033"]          # 온 것은 다시 안 물음
    assert q["1033"] == {"code": "1033", "name": "IT 서비스", "close": 102.0, "change_pct": 2.0, "value_mil": 7.0, "value_share_pct": None}
    down.add("1032")
    assert {x["code"] for x in c.sector_quotes("KOSDAQ")} == {"1006", "1010", "1033"}
    asked.clear()
    c.sector_quotes("KOSPI")
    assert not asked
