"""한투 클라이언트: 네트워크 없이 가짜 응답으로 확인."""
from __future__ import annotations

import datetime as dt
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


def test_quick_today_dropped_when_daily_disagrees(monkeypatch, tmp_path):
    import pandas as pd
    from screener import data
    days = pd.bdate_range("2026-01-05", periods=3)
    bar = pd.DataFrame({"open": [1.0], "high": [2.0], "low": [1.0], "close": [2.0], "volume": [1.0]}, index=[days[-1]])
    other = bar.assign(close=2.1)
    monkeypatch.setattr(data, "_ohlcv_kis", lambda code, n: other)
    assert not data._quick_matches_daily({"000001": bar}, days[-1])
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
        def daily(self, c, n, parallel=False):
            calls["daily"] += 1
            return base.copy()

        def index_daily(self, m, n, parallel=False):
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
    i1 = S._index_live(cl, "KOSPI")
    S._index_live(cl, "KOSPI")
    assert calls["index"] == [300, 5] and len(i1) == 300 and (i1["close"].iloc[-5:] == 9.0).all()


def test_mcp_minute_windows_fixed_grid():
    from kis_mcp import server as S
    assert S._minute_windows("1005") == ["090000", "093000", "100000", "100500"]
    w = S._minute_windows("1645")
    assert w[0] == "090000" and w[-1] == "153000" and len(w) == 14


@pytest.mark.parametrize("count", [10, 120, 300])
def test_daily_parallel_windows_match_sequential(client, count):
    seq = client.daily("005930", count)
    n_seq = len(client.session.gets)
    par = client.daily("005930", count, parallel=True)
    pd.testing.assert_frame_equal(seq, par)
    assert len(client.session.gets) - n_seq <= max(n_seq, 6)   # 구간 수 ≈ 순차 페이지 수 (+잘림 대비 여유)


def test_windows_refetch_when_window_full(client):
    # 구간 하나가 page_size만큼 꽉 차면 그 구간만 순차로 다시 받아 잘림을 막는다
    rows = client._windows("/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice",
                           {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": "005930",
                            "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "0"},
                           dt.date(2025, 1, 1), dt.date(2025, 12, 31), page_size=20)
    dates = {r["stck_bsop_date"] for r in rows}
    want = {d.strftime("%Y%m%d") for d in pd.bdate_range("2025-01-01", "2025-12-31")}
    assert want <= dates


def test_rate_limit_slows_then_recovers(client, monkeypatch):
    monkeypatch.setattr("kis.client.time.sleep", lambda s: None)
    base = client._interval
    client.session.fail_next = [Resp(500, {"rt_cd": "1", "msg_cd": "EGW00201", "msg1": "초당 거래건수를 초과하였습니다."})] * 4
    assert client.price("005930")["price"] == 70000          # 4번 거절돼도 6번 안에 성공
    assert client.rate_hits == 4 and client._interval > base  # 간격이 넓어짐
    for _ in range(200):
        client._paced(False)
    assert client._interval == base                          # 성공이 이어지면 원래대로
