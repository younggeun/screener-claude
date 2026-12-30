"""종목 목록 거르기: 코드에 영문이 든 새 상장 종목은 넣고, 우선주·스팩·리츠는 뺀다."""
from screener.data import _is_common_stock as ok


def test_codes():
    assert ok("005930", "삼성전자") and ok("0126Z0", "삼성에피스홀딩스") and ok("0009K0", "에임드바이오")
    for c, n in [("005935", "삼성전자우"), ("00680K", "미래에셋증권2우B"), ("0220WL", "한화머시너리앤서비스홀딩스3우B"),
                 ("0197V0", "엔에이치스팩34호"), ("0030R0", "대신밸류리츠"), ("0126Z", "")]:
        assert not ok(c, n)
    for c, n in [("138040", "메리츠금융지주"), ("369370", "블리츠웨이엔터테인먼트"), ("063570", "NICE인프라"), ("199730", "바이오인프라"), ("206400", "아인스팩씨엔에스")]:
        assert ok(c, n), n
    for n in ("한국제17호스팩", "미래에셋비전스팩7호", "SK리츠", "이리츠코크렙", "코람코라이프인프라리츠", "맥쿼리인프라", "KB발해인프라", "메리츠제1호스팩"):
        assert not ok("000000", n), n


def test_kosdaq_global_is_kosdaq(monkeypatch):
    import sys
    import types

    import pandas as pd

    from screener import data
    n = 1600
    df = pd.DataFrame({"Code": [f"{i:05d}0" for i in range(n)], "Name": "가나", "Market": "KOSPI", "Marcap": 1e12})
    df.loc[1, "Market"], df.loc[2, "Market"], df.loc[3, "Market"] = "KOSDAQ GLOBAL", "KONEX", "KOSDAQ"
    monkeypatch.setitem(sys.modules, "FinanceDataReader", types.SimpleNamespace(StockListing=lambda m: df.copy()))
    u = data.universe().set_index("code")
    assert u.at["000010", "market"] == "KOSDAQ" and "000020" not in u.index and u.at["000030", "market"] == "KOSDAQ" and len(u) == n - 1


def test_half_filled_krx_list_falls_back(monkeypatch):
    """장 시작 무렵 KRX 목록은 시총이 비고 종목도 덜 온다 → 네이버 목록을 쓴다."""
    import sys
    import types

    import pandas as pd

    from screener import data
    df = pd.DataFrame({"Code": [f"{i:05d}0" for i in range(1600)], "Name": "가나", "Market": "KOSPI", "Marcap": None})
    monkeypatch.setitem(sys.modules, "FinanceDataReader", types.SimpleNamespace(StockListing=lambda m: df.copy()))
    page = {"stocks": [{"itemCode": "005930", "stockName": "삼성전자", "marketValue": "10,301,143", "stockEndType": "stock"}]}
    monkeypatch.setattr(data, "_get", lambda *a, **k: types.SimpleNamespace(json=lambda: page))
    u = data.universe()
    assert u["code"].tolist() == ["005930"] and u["mcap_eok"].tolist() == [10301143.0]
