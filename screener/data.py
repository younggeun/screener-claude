"""시세 수집. 1순위 네이버 차트 API, 실패하면 한투(KIS) Open API(키가 있을 때), 종목 목록은 FinanceDataReader → 네이버 모바일 API 순서.

SCREENER_SOURCE=kis 면 일봉·지수를 한투에서 먼저 받고 실패 시 네이버로 (시험·전환용).

이 모듈만 바꾸면 데이터 출처를 갈아끼울 수 있다.
일봉은 cache/ 에 저장해 다음 날엔 최근 10개 봉만 받아 붙인다 (실행 시간·요청 수 절약).
"""
from __future__ import annotations

import gzip
import os
import pickle
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

from . import config

UA = {"User-Agent": "Mozilla/5.0 (compatible; claude-screener/1.0)"}
NAVER_CHART = "https://fchart.stock.naver.com/sise.nhn"
NAVER_LIST = "https://m.stock.naver.com/api/stocks/marketValue/{market}"
_ITEM = re.compile(r'data="([^"]+)"')


def _get(url: str, params: dict, tries: int = 3) -> requests.Response:
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=15)
            if r.status_code == 200:
                return r
            last = RuntimeError(f"HTTP {r.status_code}")
        except requests.RequestException as e:  # 네트워크 오류는 재시도
            last = e
        time.sleep(1.5 * (i + 1))
    raise RuntimeError(f"{url} 실패: {last}")


# ---------- 종목 목록 ----------
def _is_common_stock(code: str, name: str) -> bool:
    if not re.fullmatch(r"\d{5}0", code):      # 우선주(끝자리 5,7 등) 제외
        return False
    bad = ("스팩", "SPAC", "리츠", "ETN", "인프라")
    return not any(b in name for b in bad)


def universe() -> pd.DataFrame:
    """columns: code, name, market, mcap_eok (시가총액 억원, 못 구하면 None)"""
    try:
        import FinanceDataReader as fdr
        df = fdr.StockListing("KRX")
        df = df.rename(columns={"Code": "code", "Name": "name", "Market": "market"})
        df["mcap_eok"] = (pd.to_numeric(df["Marcap"], errors="coerce") / 1e8).round(0) if "Marcap" in df else None
        df = df[df["market"].isin(["KOSPI", "KOSDAQ"])][["code", "name", "market", "mcap_eok"]]
        if len(df) > 1500:
            return _clean(df)
    except Exception as e:  # noqa: BLE001
        print(f"[universe] FinanceDataReader 실패 → 네이버로 대체: {e}")
    rows = []
    for market in ("KOSPI", "KOSDAQ"):
        page = 1
        while True:
            j = _get(NAVER_LIST.format(market=market), {"page": page, "pageSize": 100}).json()
            stocks = j.get("stocks", [])
            for s in stocks:
                if s.get("stockEndType", "stock") == "stock":
                    rows.append({"code": s["itemCode"], "name": s["stockName"], "market": market,
                                 "mcap_eok": _num(s.get("marketValue"))})
            if len(stocks) < 100:
                break
            page += 1
    return _clean(pd.DataFrame(rows))


def _num(x) -> float | None:
    """네이버 '1,234,567'(억원) 같은 문자열 → 숫자."""
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop_duplicates("code")
    mask = [_is_common_stock(c, n) for c, n in zip(df["code"], df["name"])]
    return df[mask].reset_index(drop=True)


# ---------- 일봉 ----------
def ohlcv(symbol: str, count: int = config.CANDLES) -> pd.DataFrame:
    """일봉. symbol = 종목코드 또는 KOSPI / KOSDAQ. 수정주가 기준. 네이버 ↔ 한투 백업."""
    kis_first = os.environ.get("SCREENER_SOURCE", "").lower() == "kis"
    sources = (_ohlcv_kis, _ohlcv_naver) if kis_first else (_ohlcv_naver, _ohlcv_kis)
    errors = []
    for fn in sources:
        if fn is _ohlcv_kis and not _kis_ready():
            continue
        try:
            df = fn(symbol, count)
            if not df.empty:
                return df
            errors.append(f"{fn.__name__}: empty")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{fn.__name__}: {e}")
    if errors and all(e.endswith("empty") for e in errors):
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    raise RuntimeError(f"{symbol} 일봉 실패: " + " / ".join(errors))


def _kis_ready() -> bool:
    try:
        import kis
    except ImportError:
        return False
    return kis.available()


def _ohlcv_kis(symbol: str, count: int) -> pd.DataFrame:
    import kis
    c = kis.get_client()
    if symbol in ("KOSPI", "KOSDAQ"):
        df = c.index_daily(symbol, count)
    else:
        df = c.daily(symbol, count)
    return df[["open", "high", "low", "close", "volume"]].astype(float)


def _ohlcv_naver(symbol: str, count: int) -> pd.DataFrame:
    r = _get(NAVER_CHART, {"symbol": symbol, "timeframe": "day", "count": count, "requestType": 0})
    rows = [x.split("|") for x in _ITEM.findall(r.text)]
    df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna().set_index("date").sort_index()
    return df[df["volume"] > 0]  # 거래정지일 제외


def _merge(old: pd.DataFrame | None, new: pd.DataFrame) -> pd.DataFrame:
    if old is None or old.empty:
        return new
    df = pd.concat([old[~old.index.isin(new.index)], new]).sort_index()
    return df.iloc[-(config.CANDLES + 20):]


def load_all(codes: list[str], cache_path: Path) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """전 종목 일봉. 캐시에 있으면 최근 10봉만 받아 붙인다.

    액면분할 등으로 캐시 마지막 봉과 새 데이터가 어긋나면 전체를 다시 받는다.
    """
    cache = load_cache(cache_path)

    def job(code: str):
        old = cache.get(code)
        try:
            if old is not None and len(old) >= config.MIN_CANDLES:
                new = ohlcv(code, 10)
                overlap = old.index.intersection(new.index)
                if len(overlap) and abs(old.loc[overlap[0], "close"] / new.loc[overlap[0], "close"] - 1) < 0.001:
                    return code, _merge(old, new), None
            return code, ohlcv(code), None
        except Exception as e:  # noqa: BLE001
            return code, None, str(e)

    out, failed = {}, []
    with ThreadPoolExecutor(config.WORKERS) as ex:
        for code, df, err in ex.map(job, codes):
            if df is None or df.empty:
                failed.append(code)
            else:
                out[code] = df
    return out, failed


def save_cache(prices: dict[str, pd.DataFrame], cache_path: Path) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(cache_path, "wb") as f:
        pickle.dump(prices, f, protocol=pickle.HIGHEST_PROTOCOL)


def load_cache(cache_path: Path) -> dict[str, pd.DataFrame]:
    if not cache_path.exists():
        return {}
    with gzip.open(cache_path, "rb") as f:
        return pickle.load(f)
