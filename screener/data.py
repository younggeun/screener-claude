"""시세 수집. 한투(KIS) 키가 있으면 일봉·지수를 한투에서 먼저 받고, 실패하거나 키가 없으면 네이버 차트 API.
종목 목록은 FinanceDataReader → 네이버 모바일 API 순서.

왜 한투가 먼저인가: 네이버 일봉은 넥스트레이드(NXT) 시간외 거래가 섞여 종가가 KRX 공식 종가(15:30)와
대부분 날짜에서 다르고(평균 0.9%, 최대 약 4%), 고가·저가도 더 벌어진다. 한투 일봉(시장 구분 J)은 KRX 기준이다.
SCREENER_SOURCE=naver 면 예전처럼 네이버를 먼저 쓴다 (비교·비상용).
어느 출처로 받았는지는 SERVED 에 센다 (리포트에 표시).

이 모듈만 바꾸면 데이터 출처를 갈아끼울 수 있다.
일봉은 cache/ 에 저장해 다음 날엔 최근 10개 봉만 받아 붙인다 (실행 시간·요청 수 절약).
"""
from __future__ import annotations

import gzip
import os
import io
import pickle
import json
import zipfile
import re
import threading
import time
from collections import Counter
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
# 스팩·리츠·인프라 펀드. 글자만 겹치는 회사(메리츠금융지주·블리츠웨이·NICE인프라·아인스팩씨엔에스)는 빼지 않는다
NOT_STOCK = re.compile(r"호스팩|스팩\d|스팩$|SPAC|리츠$|이리츠코크렙|ETN|기업인수목적|맥쿼리인프라|발해인프라")


def _is_common_stock(code: str, name: str) -> bool:
    if not re.fullmatch(r"[0-9A-Z]{5}0", code):      # 우선주(끝자리 5,7,K 등) 제외. 새로 상장한 종목은 코드에 영문이 든다 (0126Z0)
        return False
    return not NOT_STOCK.search(name)


def universe() -> pd.DataFrame:
    """columns: code, name, market, mcap_eok (시가총액 억원, 못 구하면 None)"""
    try:
        import FinanceDataReader as fdr
        df = fdr.StockListing("KRX")
        df = df.rename(columns={"Code": "code", "Name": "name", "Market": "market"})
        df["mcap_eok"] = (pd.to_numeric(df["Marcap"], errors="coerce") / 1e8).round(0) if "Marcap" in df else None
        df["market"] = df["market"].replace("KOSDAQ GLOBAL", "KOSDAQ")     # 코스닥 글로벌 세그먼트 50종목(알테오젠·에코프로비엠 등)도 코스닥
        df = df[df["market"].isin(["KOSPI", "KOSDAQ"])][["code", "name", "market", "mcap_eok"]]
        if len(df) > 1500 and df["mcap_eok"].notna().mean() > .9:     # 장 시작 무렵엔 시총이 비고 종목도 덜 온다 (12/30 09시: 55개 빠짐)
            return _clean(df)
        print(f"[universe] KRX 목록이 덜 참 ({len(df)}종목 · 시총 {int(df['mcap_eok'].notna().sum())}) → 네이버로 대체")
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


LEFT_OUT: dict[str, list] = {}         # 스캔에서 빼는 종목: 코드 → [이름, 이유]. 사이트 검색에만 쓴다


def _left_out(code: str, name: str) -> str:
    if "스팩" in name or "SPAC" in name or "기업인수목적" in name:
        return "스팩"
    if NOT_STOCK.search(name):
        return "ETN" if "ETN" in name else "인프라 펀드" if "인프라" in name else "리츠"
    return "우선주"


def _clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop_duplicates("code")
    mask = [_is_common_stock(c, n) for c, n in zip(df["code"], df["name"])]
    LEFT_OUT.clear()
    LEFT_OUT.update({c: [n, _left_out(c, n)] for c, n, ok in zip(df["code"], df["name"], mask) if not ok})
    return df[mask].reset_index(drop=True)


MASTER = "https://new.real.download.dws.co.kr/common/master/{}_code.mst.zip"    # 한투 공개 종목 파일 (로그인·토큰 없음)
LISTED_AT = {"kospi": -122, "kosdaq": -121}                                      # 줄 끝에서 센 상장일 8자리의 자리


def parse_listed(raw: bytes, at: int) -> dict[str, str]:
    out = {}
    for ln in raw.split(b"\n"):
        ln = ln.rstrip(b"\r")
        d = ln[at:at + 8].decode("ascii", "ignore")
        if re.fullmatch(r"(19|20)\d{2}(0[1-9]|1[0-2])([0-2]\d|3[01])", d):
            out[ln[:9].decode("ascii", "ignore").strip()] = f"{d[:4]}-{d[4:6]}-{d[6:]}"
    return out


def newly_listed(session: pd.Timestamp) -> set[str]:
    """새로 상장해 아직 1년치(260봉) 기록이 없을 수 있는 종목: 상장 400일 안 (화면의 '신규상장' 표시용). 오래 멈췄다 다시 거래되는 회사와 가르려고 상장일을 본다. 못 받으면 빈 것."""
    out = {}
    try:
        for m, at in LISTED_AT.items():
            r = requests.get(MASTER.format(m), headers=UA, timeout=30)
            r.raise_for_status()
            z = zipfile.ZipFile(io.BytesIO(r.content))
            out |= parse_listed(z.read(z.namelist()[0]), at)
        if out.get("005930") != "1975-06-11":            # 파일 모양이 바뀌면 틀린 날짜를 쓰지 않는다
            raise ValueError("상장일 자리가 달라짐")
    except Exception as e:  # noqa: BLE001
        print(f"[상장일] 건너뜀: {e!r}")
        return set()
    return {c for c, d in out.items() if pd.Timestamp(d) > session - pd.Timedelta(days=400)}


# ---------- 일봉 ----------
SERVED: Counter = Counter()          # 출처별 일봉 응답 수 ("한투" / "네이버")
_served_lock = threading.Lock()
NO_BARS: set[str] = set()            # 한투·네이버 모두 일봉이 하나도 없다고 답한 종목 (오래 거래정지). 다시 물어도 같으니 재시도하지 않는다
NAVER_CODES: set[str] = set()        # 이번 실행에서 네이버 일봉으로 받은 종목 (krx_close_fix 대상)


def source_note() -> str:
    """이번 실행에서 일봉을 어디서 받았는지 한 줄 요약."""
    k, n = SERVED.get("한투", 0), SERVED.get("네이버", 0)
    k += SERVED.get("한투 묶음", 0)
    if k and not n:
        return "한투 일봉(KRX 종가·수정주가)"
    if n and not k:
        return "네이버 일봉(수정주가, 시간외 섞임)"
    if k and n:
        fixed = SERVED.get("네이버→KRX 종가", 0)
        tail = f" (그중 {fixed}건은 오늘 봉을 한투 정규장 시세로 교체)" if fixed else ""
        return f"한투 일봉(KRX 종가·수정주가), {n}건은 네이버 대체{tail}"
    return "일봉 없음"


KIS_BUDGET_MIN = float(os.environ.get("SCREENER_KIS_BUDGET_MIN") or 40)  # 종목 일봉을 한투로 받는 최대 시간
_kis_deadline: float | None = None
_budget_note = threading.Event()


def _kis_over_budget(symbol: str) -> bool:
    """종목 일봉 단계가 한투 시간 예산을 넘겼나. 넘기면 남은 종목은 네이버로 (지수는 예외).

    한투 앱키는 초당 ~2건이라 캐시가 없는 날(첫날·캐시 유실)은 전 종목 300봉(종목당 3번)에 90분을 넘긴다.
    예산을 넘긴 종목은 네이버 일봉으로 채워 스캔은 끝내고, 다음 날 한투 대조에서 어긋나면 한투로 다시 받는다."""
    if _kis_deadline is None or symbol in ("KOSPI", "KOSDAQ") or time.monotonic() < _kis_deadline:
        return False
    if not _budget_note.is_set():
        _budget_note.set()
        print(f"[한투] 종목 일봉 시간 예산 {KIS_BUDGET_MIN:.0f}분 초과 → 남은 종목은 네이버로", flush=True)
    return True


def ohlcv(symbol: str, count: int = config.CANDLES) -> pd.DataFrame:
    """일봉. symbol = 종목코드 또는 KOSPI / KOSDAQ. 수정주가 기준. 한투(키 있을 때) → 네이버."""
    naver_first = os.environ.get("SCREENER_SOURCE", "").lower() == "naver" or _kis_over_budget(symbol)
    kis_src, naver_src = ("한투", _ohlcv_kis), ("네이버", _ohlcv_naver)
    sources = (naver_src, kis_src) if naver_first else (kis_src, naver_src)
    errors = []
    for name, fn in sources:
        if name == "한투" and not _kis_ready():
            continue
        try:
            df = fn(symbol, count)
            if not df.empty:
                with _served_lock:
                    SERVED[name] += 1
                    if name == "네이버" and symbol not in ("KOSPI", "KOSDAQ"):
                        NAVER_CODES.add(symbol)
                return df
            errors.append(f"{name}: empty")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e}")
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


def bars_bundle(path: Path | None, codes: list[str], count: int, fetch=None) -> dict[str, pd.DataFrame]:
    """연구용 긴 일봉 묶음: path 에 있으면 읽고(봉 수가 count 이상인 종목), 모자라면 받아서 다시 저장.
    과거 측정(bo_backfill·exit_backfill)이 같은 일봉을 두 번 받지 않게 한다."""
    import gzip
    import pickle
    fetch = fetch or ohlcv
    have: dict[str, pd.DataFrame] = {}
    if path and path.exists():
        try:
            with gzip.open(path, "rb") as f:
                have = pickle.load(f)
        except Exception as e:  # noqa: BLE001
            print(f"[bars] 묶음 읽기 실패: {e!r}")
    today = pd.Timestamp.now(tz="Asia/Seoul").normalize().tz_localize(None)
    fresh = {k: d for k, d in have.items() if len(d) >= min(count, 250) and (today - d.index[-1]).days <= 5}
    need = [c for c in codes if c not in fresh]

    def job(code):
        try:
            return code, fetch(code, count)
        except Exception:  # noqa: BLE001
            return code, None
    if need:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(config.WORKERS) as ex:
            for code, df in ex.map(job, need):
                if df is not None and not df.empty:
                    fresh[code] = df
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(path, "wb") as f:
                pickle.dump(fresh, f)
    print(f"[bars] 묶음 {len(fresh)}종목 (새로 받음 {len(need)})")
    return {c: fresh[c] for c in codes if c in fresh}


def ohlcv_long(symbol: str, count: int) -> tuple[pd.DataFrame, list[str]]:
    """긴 일봉 (레벨 파일의 5년치용): 네이버 먼저(한 번에 받음), 실패하면 한투(100봉씩 이어 받음).
    반환: (일봉, 부른 곳 목록 ['naver'] 또는 ['naver', 'kis'])."""
    tried = ["naver"]
    try:
        df = _ohlcv_naver(symbol, count)
        if not df.empty:
            return df, tried
    except Exception as e:  # noqa: BLE001
        print(f"[ohlcv_long] {symbol} 네이버 실패: {e!r}")
    if not _kis_ready():
        raise RuntimeError(f"{symbol} 네이버 실패, 한투 키 없음")
    tried.append("kis")
    return _ohlcv_kis(symbol, count), tried


def _merge(old: pd.DataFrame | None, new: pd.DataFrame) -> pd.DataFrame:
    if old is None or old.empty:
        return new
    df = pd.concat([old[~old.index.isin(new.index)], new]).sort_index()
    return df.iloc[-(config.CANDLES + 20):]


def _no_bars_file(cache_path: Path) -> Path:
    return cache_path.with_name("no-bars.json")


def save_no_bars(cache_path: Path, codes: list[str], day: pd.Timestamp) -> None:
    """그날 오후(close-snap)에 일봉이 하나도 없던 종목. 그날 저녁 스캔만 건너뛴다."""
    _no_bars_file(cache_path).write_text(json.dumps({"date": f"{day:%Y-%m-%d}", "codes": sorted(codes)}))


def load_no_bars(cache_path: Path, day: pd.Timestamp) -> set[str]:
    try:
        j = json.loads(_no_bars_file(cache_path).read_text())
        return set(j["codes"]) if j["date"] == f"{day:%Y-%m-%d}" else set()
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def quick_today(cache: dict[str, pd.DataFrame], codes: list[str], days: pd.DatetimeIndex | None,
                moving: bool = False) -> dict[str, pd.DataFrame]:
    """빠른 길: 캐시가 바로 전 거래일까지 있는 종목은 한투 멀티 시세(30종목/호출)로 오늘 봉만 붙인다.

    전일 종가가 캐시 마지막 종가와 0.1% 넘게 다르면(분할·권리락 등 수정주가 변경) 붙이지 않고
    느린 길(종목별 일봉)로 넘긴다. 키가 없거나 SCREENER_SOURCE=naver, SCREENER_FRESH(최근 10봉을 모두 다시 받기)면 쓰지 않는다.
    """
    if days is None or len(days) < 2 or not _kis_ready() or os.environ.get("SCREENER_SOURCE", "").lower() == "naver" or os.environ.get("SCREENER_FRESH"):
        return {}
    today, prev = days[-1], days[-2]
    want = [c for c in codes if (o := cache.get(c)) is not None and len(o)    # 상장한 지 얼마 안 된 종목도
            and o.index[-1] in (prev, today)]
    if not want:
        print(f"[quick] 어제까지 있는 캐시 종목 없음 (기준 {prev.date()}) → 종목별로 받음", flush=True)
        return {}
    try:
        import kis
        q = kis.get_client().multi_price(want)
    except Exception as e:  # noqa: BLE001
        print(f"[quick] 한투 멀티 시세 실패 → 종목별로 받음: {e}")
        return {}
    out = {}
    for c in want:
        r, old = q.get(c), cache[c]
        if not r or not r.get("volume") or None in (r["open"], r["high"], r["low"], r["close"], r["prev_close"]):
            continue
        base = old[old.index < today]
        if base.empty or abs(base["close"].iloc[-1] / r["prev_close"] - 1) >= 0.001:
            continue
        bar = pd.DataFrame([{k: float(r[k]) for k in ("open", "high", "low", "close", "volume")}], index=[today])
        out[c] = _merge(base, bar)
    if not _quick_matches_daily(out, today, moving):
        print("[quick] 멀티 시세가 종목별 일봉과 달라 쓰지 않음 → 종목별로 받음")
        return {}
    with _served_lock:
        SERVED["한투 묶음"] += len(out)
    print(f"[quick] 멀티 시세로 오늘 봉만 붙임 {len(out)}/{len(want)} (호출 {-(-len(want) // 30)}번)")
    return out


def krx_close_fix(prices: dict[str, pd.DataFrame], today: pd.Timestamp) -> int:
    """네이버로 받은 종목의 오늘 봉을 한투 멀티 시세(KRX 정규장, 15:30 종가)로 바꾼다. 바꾼 종목 수.

    네이버 일봉의 오늘 봉은 받는 시각의 통합 시세라 장 마감 뒤엔 넥스트레이드 애프터마켓(~20:00) 가격이
    종가·고가·저가에 들어간다 (2026-12-17 안랩: 네이버 318,500 = 상한가 / KRX 종가 308,000).
    한투 시간 예산을 넘겨 네이버로 채운 종목도 종가·등락률·돌파·손절 추적이 KRX 종가 기준이 되게 한다.
    전일 종가도 KRX 전일 종가로 맞춘다 (등락률 기준). 30종목/호출이라 1,000종목에 ~34번.
    """
    codes = sorted(c for c in NAVER_CODES if c in prices and len(prices[c]) and prices[c].index[-1] == today)
    NAVER_CODES.clear()
    if not codes or not _kis_ready():
        return 0
    try:
        import kis
        q = kis.get_client().multi_price(codes)
    except Exception as e:  # noqa: BLE001
        print(f"[KRX 보정] 한투 멀티 시세 실패 → 네이버 오늘 봉 그대로 ({len(codes)}종목): {e}")
        return 0
    fixed = 0
    for c in codes:
        r = q.get(c)
        if not r or not r.get("volume") or None in (r["open"], r["high"], r["low"], r["close"]):
            continue
        df = prices[c].copy()
        for f in ("open", "high", "low", "close", "volume"):
            df.loc[today, f] = float(r[f])
        pc = r.get("prev_close")
        if pc and len(df) >= 2:
            p = df.index[-2]
            df.loc[p, "close"] = float(pc)
            df.loc[p, "high"] = max(df.loc[p, "high"], float(pc))
            df.loc[p, "low"] = min(df.loc[p, "low"], float(pc))
        prices[c] = df
        fixed += 1
    with _served_lock:
        SERVED["네이버→KRX 종가"] += fixed
    print(f"[KRX 보정] 네이버로 받은 {len(codes)}종목 중 {fixed}종목의 오늘 봉을 한투 정규장 시세로 교체")
    return fixed


QUICK_CHECK = 5   # 묶음으로 붙인 봉 중 몇 종목을 종목별 일봉과 대조할지


def _quick_matches_daily(out: dict[str, pd.DataFrame], today: pd.Timestamp, moving: bool = False) -> bool:
    """묶음 봉 몇 개를 종목별 일봉과 대조. 종가·고가·저가가 0.1% 넘게 다르면 묶음 전체를 버린다.

    moving: 애프터마켓 중이라 두 조회 사이에도 값이 움직일 때. 시가만 같으면 된다 (고·저·종은 regular.fix 가 정규장 값으로 바꾸고 다시 확인)."""
    keys = ("open",) if moving else ("close", "high", "low")
    if not out:
        return True
    step = max(1, len(out) // QUICK_CHECK)
    for c in list(out)[::step][:QUICK_CHECK]:
        try:
            d = _ohlcv_kis(c, 2)
        except Exception as e:  # noqa: BLE001
            print(f"[quick] 대조용 일봉 실패 {c}: {e}")
            return False
        if d.empty or d.index[-1] != today:
            return False
        q, r = out[c].iloc[-1], d.iloc[-1]
        if any(abs(q[f] / r[f] - 1) > 0.001 for f in keys):
            print(f"[quick] 대조 불일치 {c}: 묶음 {q[['close', 'high', 'low']].tolist()} / 일봉 {r[['close', 'high', 'low']].tolist()}")
            return False
    return True


def load_all(codes: list[str], cache_path: Path, days: pd.DatetimeIndex | None = None,
             moving: bool = False) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """전 종목 일봉. 캐시가 어제까지 있으면 멀티 시세로 오늘 봉만(quick_today), 아니면 최근 10봉만 받아 붙인다.

    액면분할 등으로 캐시 마지막 봉과 새 데이터가 어긋나면 전체를 다시 받는다.
    days = 지수 거래일 (마지막이 오늘 세션). 없으면 빠른 길을 쓰지 않는다.
    """
    global _kis_deadline
    if _kis_deadline is None:
        _kis_deadline = time.monotonic() + KIS_BUDGET_MIN * 60
    cache = load_cache(cache_path)
    print(f"[일봉] 캐시 {len(cache)}종목 · 대상 {len(codes)}종목", flush=True)
    quick = quick_today(cache, codes, days, moving)
    NO_BARS.update(load_no_bars(cache_path, days[-1]) & set(codes) if days is not None and len(days) else ())

    def job(code: str):
        if code in quick:
            return code, quick[code], None
        if days is not None and code in NO_BARS:
            return code, None, None
        old = cache.get(code)
        try:
            if old is not None and len(old) >= config.MIN_CANDLES:
                new = ohlcv(code, 10)
                overlap = old.index.intersection(new.index)
                if len(overlap) and abs(old.loc[overlap[0], "close"] / new.loc[overlap[0], "close"] - 1) < 0.001:
                    return code, _merge(old, new), None
            df = ohlcv(code)
            (NO_BARS.add if df.empty else NO_BARS.discard)(code)
            return code, df, None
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
    with gzip.open(cache_path, "wb", compresslevel=1) as f:      # 기본 9단계는 12초, 1단계는 0.3초 (9MB → 10MB)
        pickle.dump(prices, f, protocol=pickle.HIGHEST_PROTOCOL)


def load_cache(cache_path: Path) -> dict[str, pd.DataFrame]:
    if not cache_path.exists():
        return {}
    with gzip.open(cache_path, "rb") as f:
        return pickle.load(f)
