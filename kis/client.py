"""한투 Open API 조회 전용 클라이언트. 키·토큰 값은 어디에도 출력·기록하지 않는다.

엔드포인트·필드는 공식 예제 기준으로 작성했고, 실제 키로는 `python -m kis selftest`로 하나씩 확인한다.
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

from kis import tokenstore

BASE = {
    "prod": "https://openapi.koreainvestment.com:9443",
    "paper": "https://openapivts.koreainvestment.com:29443",
}
RATE = {"prod": 8.0, "paper": 2.0}    # 초당 호출. 실전 공식 20건. 이 앱키는 12월 중순엔 ~2건만 받았지만 12/28 에 다시 재니 8건은 거절 없음, 15건은 5% 거절. KIS_RATE로 바꿀 수 있음
KST = dt.timezone(dt.timedelta(hours=9))
TOKEN_PATH = "/oauth2/tokenP"

# 허용하는 조회 경로 → tr_id. 여기에 없는 경로는 호출하지 않는다 (주문·잔고 API 차단).
ALLOWED_GET = {
    "/uapi/domestic-stock/v1/quotations/inquire-price": "FHKST01010100",
    "/uapi/domestic-stock/v1/quotations/intstock-multprice": "FHKST11300006",
    "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice": "FHKST03010100",
    "/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice": "FHKST03010200",
    "/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice": "FHKST03010230",
    "/uapi/domestic-stock/v1/quotations/inquire-investor": "FHKST01010900",
    "/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily": "FHPTJ04160001",
    "/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice": "FHKUP03500100",
    "/uapi/domestic-stock/v1/quotations/inquire-investor-daily-by-market": "FHPTJ04040000",
    "/uapi/domestic-stock/v1/quotations/inquire-investor-time-by-market": "FHPTJ04030000",
    "/uapi/domestic-stock/v1/quotations/inquire-time-indexchartprice": "FHKUP03500200",
    "/uapi/domestic-stock/v1/quotations/mktfunds": "FHKST649100C0",
    "/uapi/domestic-stock/v1/quotations/program-trade-by-stock-daily": "FHPPG04650200",
    "/uapi/domestic-stock/v1/quotations/foreign-institution-total": "FHPTJ04400000",
    "/uapi/domestic-stock/v1/quotations/estimate-perform": "HHKST668300C0",
    "/uapi/domestic-stock/v1/quotations/invest-opinion": "FHKST663300C0",
    "/uapi/domestic-stock/v1/quotations/news-title": "FHKST01011800",
    "/uapi/domestic-stock/v1/quotations/chk-holiday": "CTCA0903R",
    "/uapi/domestic-stock/v1/ksdinfo/paidin-capin": "HHKDB669100C0",
    "/uapi/domestic-stock/v1/ksdinfo/bonus-issue": "HHKDB669101C0",
    "/uapi/domestic-stock/v1/ksdinfo/merger-split": "HHKDB669104C0",
    "/uapi/domestic-stock/v1/ksdinfo/rev-split": "HHKDB669105C0",
    "/uapi/domestic-stock/v1/ksdinfo/cap-dcrs": "HHKDB669106C0",
    "/uapi/domestic-stock/v1/ksdinfo/list-info": "HHKDB669107C0",
    "/uapi/domestic-stock/v1/ksdinfo/pub-offer": "HHKDB669108C0",
    "/uapi/domestic-stock/v1/ksdinfo/mand-deposit": "HHKDB669110C0",
    "/uapi/domestic-stock/v1/quotations/inquire-index-category-price": "FHPUP02140000",
    "/uapi/overseas-price/v1/quotations/inquire-daily-chartprice": "FHKST03030100",
    "/uapi/overseas-price/v1/quotations/price": "HHDFS00000300",
    "/uapi/overseas-price/v1/quotations/dailyprice": "HHDFS76240000",
}
MULTI_KEYS = {"open": "inter2_oprc", "high": "inter2_hgpr", "low": "inter2_lwpr", "close": "inter2_prpr",
              "volume": "acml_vol", "value": "acml_tr_pbmn", "prev_close": "inter2_prdy_clpr"}
# 코스닥 업종 목록 조회가 부를 때마다 넣었다 뺐다 하는 업종 (목록이 100개에서 잘림) → 빠지면 지수 일봉으로 채운다
KOSDAQ_OFTEN_MISSING = {"1010": "건설", "1032": "통신", "1033": "IT 서비스"}
INDEX_CODE = {"KOSPI": "0001", "KOSDAQ": "1001", "KOSPI200": "2001"}
RATE_LIMIT_MSG = {"EGW00201"}         # 초당 거래건수 초과
TOKEN_EXPIRED_MSG = {"EGW00123", "EGW00121"}
TOKEN_RATE_MSG = "EGW00133"           # 토큰 발급 1분당 1회
TOKEN_GAP = 61.0


class KisError(RuntimeError):
    def __init__(self, path: str, http: int | None, msg_cd: str = "", msg1: str = ""):
        self.path, self.http, self.msg_cd, self.msg1 = path, http, msg_cd, msg1
        super().__init__(f"{path} http={http} msg_cd={msg_cd} msg1={msg1}")


def available() -> bool:
    return bool(os.environ.get("KIS_APP_KEY") and os.environ.get("KIS_APP_SECRET"))


_client: KisClient | None = None
_client_lock = threading.Lock()


def get_client() -> KisClient:
    """프로세스 안에서 클라이언트 하나를 공유 (토큰·호출 제한 공유)."""
    global _client
    with _client_lock:
        if _client is None:
            _client = KisClient()
        return _client


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


class KisClient:
    def __init__(self, appkey: str | None = None, secret: str | None = None, env: str | None = None,
                 cache_dir: str | Path | None = None, rate: float | None = None):
        self._appkey = (appkey or os.environ.get("KIS_APP_KEY", "")).strip()
        self._secret = (secret or os.environ.get("KIS_APP_SECRET", "")).strip()
        if not self._appkey or not self._secret:
            raise KisError("config", None, "NO_KEY", "KIS_APP_KEY / KIS_APP_SECRET 없음")
        self.env = (env or os.environ.get("KIS_ENV", "prod")).strip().lower()
        if self.env not in BASE:
            raise KisError("config", None, "BAD_ENV", f"KIS_ENV must be prod|paper (got {self.env!r})")
        self.base = BASE[self.env]
        self.cache_dir = Path(cache_dir or os.environ.get("KIS_CACHE_DIR") or Path.home() / ".cache" / "kis")
        self._base_interval = self._interval = 1.0 / (rate or float(os.environ.get("KIS_RATE") or 0) or RATE[self.env])
        self._next = 0.0
        self.rate_hits = 0                 # 초당 한도 거절(EGW00201) 횟수
        self._rate_lock = threading.Lock()
        self._token: str | None = None
        self._token_exp = 0.0
        self._token_lock = threading.Lock()
        self._last_issue = 0.0            # 마지막 발급 시도 시각 (monotonic)
        self.session = requests.Session()
        self.calls = 0

    def __repr__(self) -> str:  # 키가 repr로 새지 않게
        return f"KisClient(env={self.env})"

    # ---------- 토큰 ----------
    def _token_file(self) -> Path:
        return self.cache_dir / f"token-{self.env}-{hashlib.sha256(self._appkey.encode()).hexdigest()[:12]}.json"

    def _read_token_file(self) -> bool:
        try:
            j = json.loads(self._token_file().read_text())
        except (OSError, ValueError):
            return False
        return self._take(j)

    def _take(self, j: dict | None) -> bool:
        if j and j.get("expires_at", 0) - time.time() > 600:
            self._token, self._token_exp = j["access_token"], j["expires_at"]
            return True
        return False

    def _write_token_file(self) -> None:
        f = self._token_file()
        tmp = f.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump({"access_token": self._token, "expires_at": self._token_exp}, fh)
        tmp.replace(f)

    def _issue(self) -> requests.Response:
        """토큰 발급 POST. 서버에 연결조차 안 된 때만(발급 안 됨이 확실) 쉬었다 다시: 해외 서버에서 가끔 그렇다 (2026-12-26 두 번)."""
        for wait in (5, 15, 30, None):
            try:
                return self.session.post(
                    self.base + TOKEN_PATH,
                    json={"grant_type": "client_credentials", "appkey": self._appkey, "appsecret": self._secret},
                    headers={"content-type": "application/json; charset=utf-8"}, timeout=(10, 20))
            except requests.exceptions.ConnectTimeout:
                if wait is None:
                    raise KisError(TOKEN_PATH, None, "ConnectTimeout", "network") from None
                time.sleep(wait)
        raise AssertionError                                       # 여기까지 오지 않음

    def token(self, force: bool = False) -> str:
        with self._token_lock:
            if not force and self._token and self._token_exp - time.time() > 600:
                return self._token
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(self.cache_dir, 0o700)
            # 프로세스 사이에서도 한 번만 발급 (1분 1회 제한)
            with open(self.cache_dir / f".lock-{self.env}", "w") as lk:
                fcntl.flock(lk, fcntl.LOCK_EX)
                if not force and self._read_token_file():
                    return self._token
                if not force and self._take(tokenstore.load(self._token_file().stem, self._secret)):    # 서버가 꺼졌다 켜졌을 때
                    self._write_token_file()
                    return self._token
                # 발급은 1분 1회. 거절되면 연달아 다시 시도하지 않고 61초 뒤 한 번만 재시도 (잠금 안이라 다른 요청은 기다렸다 같은 토큰 사용)
                for attempt in range(2):
                    wait = self._last_issue + TOKEN_GAP - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
                    self._last_issue = time.monotonic()
                    r = self._issue()
                    j = _json(r)
                    if r.status_code == 200 and "access_token" in j:
                        break
                    err = KisError(TOKEN_PATH, r.status_code, j.get("error_code", j.get("msg_cd", "")),
                                   j.get("error_description", j.get("msg1", "")))
                    if err.msg_cd != TOKEN_RATE_MSG or attempt == 1:
                        raise err
                self._token = j["access_token"]
                self._token_exp = time.time() + int(j.get("expires_in", 86400))
                self._write_token_file()
                tokenstore.save(self._token_file().stem, self._secret, {"access_token": self._token, "expires_at": self._token_exp})
                return self._token

    # ---------- 공통 GET ----------
    def _wait(self) -> None:
        with self._rate_lock:
            now = time.monotonic()
            t = max(now, self._next)
            self._next = t + self._interval
        if t > now:
            time.sleep(t - now)

    def _paced(self, hit: bool) -> None:
        """한도 거절이 나면 전체 호출 간격을 1.5배 넓히고(최대 1초), 성공 몇 번이면 원래대로."""
        with self._rate_lock:
            if hit:
                self.rate_hits += 1
                self._interval = min(max(1.0, self._base_interval), self._interval * 1.5)
                self._next = max(self._next, time.monotonic() + self._interval)
                n = self.rate_hits
            else:
                self._interval = max(self._base_interval, self._interval * 0.85)
                return
        if n == 1 or n % 50 == 0:
            print(f"[한투] 초당 한도 거절 누적 {n}회 → 호출 간격 {self._interval:.2f}s", file=sys.stderr, flush=True)

    def get(self, path: str, params: dict, tr_cont: str = "") -> tuple[dict, dict]:
        """조회 GET. (응답 JSON, 응답 헤더) 반환. ALLOWED_GET 밖의 경로는 거부."""
        tr_id = ALLOWED_GET.get(path)
        if tr_id is None:
            raise KisError(path, None, "NOT_ALLOWED", "조회 전용 클라이언트: 허용 목록 밖 경로")
        last: KisError | None = None
        for attempt in range(6):
            self._wait()
            headers = {
                "content-type": "application/json; charset=utf-8",
                "authorization": f"Bearer {self.token(force=attempt > 0 and last is not None and last.msg_cd in TOKEN_EXPIRED_MSG)}",
                "appkey": self._appkey, "appsecret": self._secret,
                "tr_id": tr_id, "custtype": "P", "tr_cont": tr_cont,
            }
            try:
                r = self.session.get(self.base + path, params=params, headers=headers, timeout=(10, 20))
            except requests.RequestException as e:
                last = KisError(path, None, type(e).__name__, "network")
                time.sleep(1.0 * (attempt + 1))
                continue
            self.calls += 1
            j = _json(r)
            if r.status_code == 200 and j.get("rt_cd") == "0":
                self._paced(False)
                return j, dict(r.headers)
            last = KisError(path, r.status_code, j.get("msg_cd", j.get("error_code", "")),
                            j.get("msg1", j.get("error_description", "")))
            if last.msg_cd in RATE_LIMIT_MSG:
                self._paced(True)
                time.sleep(0.3 * (attempt + 1) + random.random() * 0.3)
                continue
            if last.msg_cd in TOKEN_EXPIRED_MSG:
                continue
            if r.status_code >= 500:
                time.sleep(1.0 * (attempt + 1))
                continue
            raise last
        raise last  # type: ignore[misc]

    # ---------- 국내 ----------
    def price(self, code: str) -> dict:
        """현재가·시총·PER·PBR·52주 고저 등. 숫자는 float로 바꾼 주요 필드만."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-price",
                        {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code})
        o = j.get("output", {})
        keys = {"price": "stck_prpr", "change": "prdy_vrss", "change_pct": "prdy_ctrt", "open": "stck_oprc",
                "high": "stck_hgpr", "low": "stck_lwpr", "volume": "acml_vol", "value": "acml_tr_pbmn",
                "mcap_100m": "hts_avls", "per": "per", "pbr": "pbr", "eps": "eps", "bps": "bps",
                "w52_high": "w52_hgpr", "w52_low": "w52_lwpr", "foreign_pct": "hts_frgn_ehrt"}
        out = {k: _num(o.get(v)) for k, v in keys.items()}
        out["code"], out["sector"], out["market"] = code, o.get("bstp_kor_isnm"), o.get("rprs_mrkt_kor_name")
        return out

    def multi_price(self, codes: list[str]) -> dict[str, dict]:
        """여러 종목 오늘 시세를 30개씩 묶어 조회 (관심종목 멀티 시세). 장 마감 뒤면 오늘 일봉과 같다.
        → {code: {open, high, low, close, volume, value, prev_close}}"""
        out = {}

        def ask(chunk):
            params = {}
            for n, c in enumerate(chunk, 1):
                params[f"FID_COND_MRKT_DIV_CODE_{n}"] = "J"
                params[f"FID_INPUT_ISCD_{n}"] = c
            return self.get("/uapi/domestic-stock/v1/quotations/intstock-multprice", params)[0]
        with ThreadPoolExecutor(4) as ex:                # 초당 호출 수는 get 이 지킨다
            got = list(ex.map(ask, [codes[i:i + 30] for i in range(0, len(codes), 30)]))
        for j in got:
            for o in j.get("output") or []:
                code = o.get("inter_shrn_iscd")
                if code:
                    out[code] = {k: _num(o.get(v)) for k, v in MULTI_KEYS.items()}
        return out

    def daily(self, code: str, count: int = 300, period: str = "D", adjusted: bool = True,
              start: dt.date | None = None, end: dt.date | None = None) -> pd.DataFrame:
        """일·주·월봉 OHLCV. 한 번에 100봉 → 과거로 이어 받는다. index=date, open/high/low/close/volume/value."""
        end = end or dt.datetime.now(KST).date()
        days_per_bar = {"D": 1.6, "W": 7.5, "M": 32}[period]
        start = start or end - dt.timedelta(days=int(count * days_per_bar) + 10)
        rows = self._paged("/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice", {
            "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code,
            "FID_PERIOD_DIV_CODE": period, "FID_ORG_ADJ_PRC": "0" if adjusted else "1"}, start, end, page_size=100)
        df = _frame(rows, "stck_bsop_date", {"open": "stck_oprc", "high": "stck_hgpr", "low": "stck_lwpr",
                                             "close": "stck_clpr", "volume": "acml_vol", "value": "acml_tr_pbmn"})
        return df.iloc[-count:] if count else df

    def index_daily(self, index: str = "KOSPI", count: int = 300, period: str = "D") -> pd.DataFrame:
        """지수 일봉. index = KOSPI / KOSDAQ / KOSPI200 또는 업종코드 4자리."""
        iscd = INDEX_CODE.get(index.upper(), index)
        end = dt.datetime.now(KST).date()
        start = end - dt.timedelta(days=int(count * {"D": 1.6, "W": 7.5, "M": 32}[period]) + 10)
        rows = self._paged("/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice", {
            "FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": iscd, "FID_PERIOD_DIV_CODE": period}, start, end, page_size=50)
        df = _frame(rows, "stck_bsop_date", {"open": "bstp_nmix_oprc", "high": "bstp_nmix_hgpr",
                                             "low": "bstp_nmix_lwpr", "close": "bstp_nmix_prpr",
                                             "volume": "acml_vol", "value": "acml_tr_pbmn"})
        return df.iloc[-count:] if count else df

    def _paged(self, path: str, params: dict, start: dt.date, end: dt.date, max_pages: int = 60,
               page_size: int = 0) -> list[dict]:
        """기간 조회를 과거로 이어 받는다. 한 번에 받는 개수는 API마다 달라(주식 100, 지수 50) 날짜로 판단.

        page_size를 주면: 한 페이지가 그보다 적게 왔고 가장 이른 날짜가 시작일 근처(연휴 감안 12일 안)면
        더 받을 게 없으니 멈춘다 (예전엔 빈 페이지를 한 번 더 불러 확인했다)."""
        rows, cursor, s = [], end, start.strftime("%Y%m%d")
        near = (start + dt.timedelta(days=12)).strftime("%Y%m%d")
        for _ in range(max_pages):
            j, _ = self.get(path, {**params, "FID_INPUT_DATE_1": s, "FID_INPUT_DATE_2": cursor.strftime("%Y%m%d")})
            got = [b for b in j.get("output2", []) if b.get("stck_bsop_date")]
            if not got:
                break
            rows += got
            earliest = min(b["stck_bsop_date"] for b in got)
            nxt = dt.datetime.strptime(earliest, "%Y%m%d").date() - dt.timedelta(days=1)
            if earliest <= s or nxt >= cursor or (page_size and len(got) < page_size and earliest <= near):
                break
            cursor = nxt
        return rows

    def investor(self, code: str) -> pd.DataFrame:
        """일별 투자자 순매수(개인·외국인·기관, 수량·금액). 최근 약 30거래일. 당일분은 장 마감 후 확정."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-investor",
                        {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code})
        return _frame(j.get("output", []), "stck_bsop_date", {
            "close": "stck_clpr", "retail_qty": "prsn_ntby_qty", "foreign_qty": "frgn_ntby_qty",
            "inst_qty": "orgn_ntby_qty", "retail_amt": "prsn_ntby_tr_pbmn",
            "foreign_amt": "frgn_ntby_tr_pbmn", "inst_amt": "orgn_ntby_tr_pbmn"}, drop_zero_volume=False)

    def investor_detail(self, code: str, day: dt.date | None = None) -> pd.DataFrame:
        """investor 와 같은 일별 확정치 + 기관 세부 (금융투자·투신·사모·연기금·보험·은행·기타법인). day 까지 30거래일, 금액 백만원."""
        day = day or dt.datetime.now(KST).date()
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily", {
            "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": day.strftime("%Y%m%d"),
            "FID_ORG_ADJ_PRC": "", "FID_ETC_CLS_CODE": ""})
        return _frame(j.get("output2") or [], "stck_bsop_date", INVESTOR_DETAIL, drop_zero_volume=False).dropna(subset=["close"])   # 상장 전 날짜는 빈 값

    def market_investor(self, market: str, day: dt.date) -> pd.DataFrame:
        """시장 전체(KOSPI/KOSDAQ) 투자자별 순매수 금액, day 까지 최근 300거래일. 백만원."""
        d, code = day.strftime("%Y%m%d"), INDEX_CODE[market]
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-investor-daily-by-market", {
            "FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": d,
            "FID_INPUT_ISCD_1": {"KOSPI": "KSP", "KOSDAQ": "KSQ"}[market], "FID_INPUT_DATE_2": d, "FID_INPUT_ISCD_2": code})
        return _frame(j.get("output") or [], "stck_bsop_date", {
            f"{k}_amt": f"{v}_ntby_tr_pbmn" for k, v in {"foreign": "frgn", "inst": "orgn", "pension": "fund", "invtrust": "ivtr",
                                                         "securities": "scrt", "indiv": "prsn"}.items()}, drop_zero_volume=False)

    def market_investor_now(self, market: str, part: str) -> dict:
        """시장 전체의 지금까지 투자자별 매매 (한 줄, 지난 시각은 안 줌). 현물 KSP/0001 · KSQ/1001, 선물 K2I/F001 · 999/S001 · KQI/F002. 금액은 백만원."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-investor-time-by-market", {"FID_INPUT_ISCD": market, "FID_INPUT_ISCD_2": part})
        return (j.get("output") or [{}])[0]

    def index_now(self, index: str = "KOSPI") -> dict:
        """지수 현재값과 전일 종가. day 는 마지막 분봉의 날짜 (쉬는 날이면 앞 장날)."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-time-indexchartprice", {
            "FID_COND_MRKT_DIV_CODE": "U", "FID_ETC_CLS_CODE": "0", "FID_INPUT_ISCD": INDEX_CODE[index],
            "FID_INPUT_HOUR_1": "60", "FID_PW_DATA_INCU_YN": "Y"})
        o, d = j["output1"], max(b["stck_bsop_date"] for b in j["output2"])
        return {"day": f"{d[:4]}-{d[4:6]}-{d[6:]}", "close": float(o["bstp_nmix_prpr"]), "prev_close": float(o["prdy_nmix"])}

    def market_funds(self, day: dt.date) -> dict:
        """고객 예탁금·신용 잔고 최근 100일 {이름: {날짜: 조원}}. 하루쯤 늦게 나온다."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/mktfunds", {"FID_INPUT_DATE_1": day.strftime("%Y%m%d")})
        df = _frame(j.get("output") or [], "bsop_date", {"deposit": "cust_dpmn_amt", "credit": "crdt_loan_rmnd"}, drop_zero_volume=False)
        return {k: {str(i)[:10]: round(float(x) / 1e4, 4) for i, x in df[k].dropna().items()} for k in ("deposit", "credit")}

    def vkospi(self, end: dt.date, count: int = 260) -> dict:
        """VKOSPI 종가 {날짜: 값}. 거래량이 늘 0 이라 index_daily 로는 못 받는다."""
        rows = self._paged("/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice", {
            "FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": "0503", "FID_PERIOD_DIV_CODE": "D"},
            end - dt.timedelta(days=int(count * 1.45) + 5), end, page_size=50)
        return {f"{r['stck_bsop_date'][:4]}-{r['stck_bsop_date'][4:6]}-{r['stck_bsop_date'][6:]}": float(r["bstp_nmix_prpr"]) for r in rows}

    def program_daily_raw(self, code: str, day: dt.date | None = None) -> list[dict]:
        """종목별 프로그램매매 일별 (원본 행). 필드는 selftest로 확인."""
        day = day or dt.datetime.now(KST).date()
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/program-trade-by-stock-daily", {
            "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": day.strftime("%Y%m%d")})
        out = j.get("output", j.get("output1", []))
        return out if isinstance(out, list) else [out]

    def program_daily(self, code: str, day: dt.date | None = None) -> pd.DataFrame:
        """종목별 프로그램매매 일별 최근 30거래일. 금액은 백만원 (원 단위 응답을 환산)."""
        df = _frame(self.program_daily_raw(code, day), "stck_bsop_date", {
            "close": "stck_clpr", "program_net_qty": "whol_smtn_ntby_qty", "program_net_amt": "whol_smtn_ntby_tr_pbmn",
            "program_buy_amt": "whol_smtn_shnu_tr_pbmn", "program_sell_amt": "whol_smtn_seln_tr_pbmn"},
            drop_zero_volume=False)
        for c in ("program_net_amt", "program_buy_amt", "program_sell_amt"):
            df[c] = (df[c] / 1e6).round(0)
        return df

    def foreign_inst_rank(self, market: str = "0000", who: str = "1", sort: str = "0", by: str = "1") -> list[dict]:
        """외국인·기관 순매수/순매도 상위 30 (장중 가집계). 금액 백만원."""
        rows = self.foreign_inst_rank_raw(market, who, sort, by)
        keys = {"price": "stck_prpr", "change_pct": "prdy_ctrt", "volume": "acml_vol",
                "foreign_qty": "frgn_ntby_qty", "inst_qty": "orgn_ntby_qty", "foreign_amt": "frgn_ntby_tr_pbmn",
                "inst_amt": "orgn_ntby_tr_pbmn", "invtrust_amt": "ivtr_ntby_tr_pbmn", "pension_fund_amt": "fund_ntby_tr_pbmn",
                "insurance_amt": "insu_ntby_tr_pbmn", "bank_amt": "bank_ntby_tr_pbmn", "corp_amt": "etc_corp_ntby_tr_pbmn"}
        return [{"rank": i + 1, "code": r.get("mksc_shrn_iscd"), "name": r.get("hts_kor_isnm"),
                 **{k: _num(r.get(v)) for k, v in keys.items()}} for i, r in enumerate(rows)]

    def foreign_inst_rank_raw(self, market: str = "0000", who: str = "1", sort: str = "0", by: str = "1") -> list[dict]:
        """외국인·기관 순매수 상위 종목 (가집계, 장중). market 0000 전체 / 0001 코스피 / 1001 코스닥,
        who 0 외인+기관 / 1 외국인 / 2 기관, sort 0 순매수 상위 / 1 순매도 상위, by 0 수량 / 1 금액."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/foreign-institution-total", {
            "FID_COND_MRKT_DIV_CODE": "V", "FID_COND_SCR_DIV_CODE": "16449", "FID_INPUT_ISCD": market,
            "FID_DIV_CLS_CODE": by, "FID_RANK_SORT_CLS_CODE": sort, "FID_ETC_CLS_CODE": who})
        return j.get("output", [])

    # ---------- 실적 추정·투자의견·뉴스·휴장일 ----------
    def estimate(self, code: str) -> dict:
        """연간 추정실적 (과거 3년 실적 + 2년 추정). 응답 행 순서는 한투 문서 기준, 행 원본도 함께 준다."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/estimate-perform", {"SHT_CD": code})
        head = j.get("output1") or {}
        years = [r.get("dt") for r in (j.get("output4") or [])]
        def rows(k):
            return [[_num(r.get(f"data{i}")) for i in range(1, len(years) + 1)] for r in (j.get(k) or [])]
        return {"code": code, "name": head.get("item_kor_nm"), "consensus": head.get("rcmd_name"),
                "estimate_date": head.get("estdate"), "analyst": head.get("name1"), "years": years,
                "income": rows("output2"), "ratios": rows("output3")}

    def invest_opinion(self, code: str, days: int = 120) -> list[dict]:
        end = dt.datetime.now(KST).date()
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/invest-opinion", {
            "FID_COND_MRKT_DIV_CODE": "J", "FID_COND_SCR_DIV_CODE": "16633", "FID_INPUT_ISCD": code,
            "FID_INPUT_DATE_1": (end - dt.timedelta(days=days)).strftime("%Y%m%d"), "FID_INPUT_DATE_2": end.strftime("%Y%m%d")})
        return [{"date": f"{r['stck_bsop_date'][:4]}-{r['stck_bsop_date'][4:6]}-{r['stck_bsop_date'][6:]}",
                 "broker": r.get("mbcr_name"), "opinion": r.get("invt_opnn"), "prev_opinion": r.get("rgbf_invt_opnn"),
                 "target": _num(r.get("hts_goal_prc")), "close_before": _num(r.get("stck_prdy_clpr")),
                 "gap_pct": _num(r.get("dprt"))} for r in (j.get("output") or []) if r.get("stck_bsop_date")]

    def news(self, code: str = "") -> list[dict]:
        """뉴스·공시 제목 최근 순 (본문 없음). code 비우면 전체."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/news-title", {
            "FID_NEWS_OFER_ENTP_CODE": "", "FID_COND_MRKT_CLS_CODE": "", "FID_INPUT_ISCD": code, "FID_TITL_CNTT": "",
            "FID_INPUT_DATE_1": "", "FID_INPUT_HOUR_1": "", "FID_RANK_SORT_CLS_CODE": "", "FID_INPUT_SRNO": ""})
        out = []
        for r in j.get("output") or []:
            d, t = r.get("data_dt", ""), r.get("data_tm", "")
            out.append({"time": f"{d[:4]}-{d[4:6]}-{d[6:]} {t[:2]}:{t[2:4]}", "title": (r.get("hts_pbnt_titl_cntt") or "").replace("\x1a", "·").replace("\u001a", "·"),
                         "source": r.get("dorg"),
                         "stocks": [r.get(f"kor_isnm{i}") for i in range(1, 11) if r.get(f"kor_isnm{i}")]})
        return out

    def holidays(self, start: dt.date | None = None) -> list[dict]:
        """start부터 약 한 달 영업일·개장일 여부. 한투 권고: 하루 한 번 정도만 호출 (호출 쪽에서 캐시)."""
        start = start or dt.datetime.now(KST).date()
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/chk-holiday",
                        {"BASS_DT": start.strftime("%Y%m%d"), "CTX_AREA_NK": "", "CTX_AREA_FK": ""})
        wd = "일월화수목금토"
        return [{"date": f"{r['bass_dt'][:4]}-{r['bass_dt'][4:6]}-{r['bass_dt'][6:]}",
                 "weekday": wd[int(r.get("wday_dvsn_cd", "1")) - 1], "open": r.get("opnd_yn") == "Y",
                 "settle": r.get("sttl_day_yn") == "Y"} for r in (j.get("output") or []) if r.get("bass_dt")]

    def ksd(self, kind: str, start: dt.date, end: dt.date, **extra) -> list[dict]:
        """예탁원 일정 (유상증자 paidin-capin, 보호예수 mand-deposit 등). 한 번에 20~100개까지만 오고 다음 쪽이 없다 → 날짜를 나눠 부른다 (kis/calsnap.py)."""
        more = {"paidin-capin": {"GB1": "1"}, "rev-split": {"MARKET_GB": "0"}}.get(kind, {})
        j, _ = self.get(f"/uapi/domestic-stock/v1/ksdinfo/{kind}", {
            "CTS": "", "F_DT": f"{start:%Y%m%d}", "T_DT": f"{end:%Y%m%d}", "SHT_CD": "", **more, **extra})
        r = j.get("output1") or []
        return [x for x in (r if isinstance(r, list) else [r]) if (x.get("sht_cd") or "").strip()]    # 새 주식 상장은 빈 줄로 100개를 채워 옴

    # ---------- 업종 ----------
    def sector_quotes(self, market: str = "KOSPI") -> list[dict]:
        """업종 지수 전체 현재가·등락률 (KOSPI / KOSDAQ). 장 시작 전엔 등락이 0으로 온다."""
        iscd, mk = ("0001", "K") if market.upper() == "KOSPI" else ("1001", "Q")
        # 소속 구분값마다 나오는 목록이 달라 (코스닥은 0이면 코스피·KRX 지수가 섞이고 3이면 업종만) 모두 받아 합친다
        seen, out = set(), []
        for blng in (("0",) if mk == "K" else ("3", "1", "0")):
            j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-index-category-price", {
                "FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": iscd, "FID_COND_SCR_DIV_CODE": "20214",
                "FID_MRKT_CLS_CODE": mk, "FID_BLNG_CLS_CODE": blng})
            for r in j.get("output2") or []:
                code = r.get("bstp_cls_code")
                if not code or code in seen:
                    continue
                seen.add(code)
                out.append({"code": code, "name": r.get("hts_kor_isnm"), "close": _num(r.get("bstp_nmix_prpr")),
                            "change_pct": _num(r.get("bstp_nmix_prdy_ctrt")), "value_mil": _num(r.get("acml_tr_pbmn")),
                            "value_share_pct": _num(r.get("acml_tr_pbmn_rlim"))})
        for code, name in (KOSDAQ_OFTEN_MISSING if mk == "Q" else {}).items():
            if code in seen:
                continue
            try:
                d = self.index_daily(code, 2)
            except KisError as e:
                print(f"[업종] {name} 못 받음 ({e.msg_cd})")
                continue
            if len(d) == 2:
                last, before = d.iloc[-1], d["close"].iloc[-2]
                out.append({"code": code, "name": name, "close": float(last["close"]),
                            "change_pct": round((float(last["close"]) / float(before) - 1) * 100, 2),
                            "value_mil": _num(last["value"]), "value_share_pct": None})
        return out

    # ---------- 해외 지수·환율 ----------
    def global_daily(self, symbol: str = "SPX", count: int = 120) -> pd.DataFrame:
        """해외 지수·환율 일봉. SPX(S&P500) COMP(나스닥 종합) NDX(나스닥100) .DJI(다우) FX@KRW(원/달러)."""
        mk = "X" if symbol.startswith("FX@") else "N"
        end = dt.datetime.now(KST).date()
        start = end - dt.timedelta(days=int(count * 1.5) + 10)
        rows, cursor = [], end
        for _ in range(20):
            j, _ = self.get("/uapi/overseas-price/v1/quotations/inquire-daily-chartprice", {
                "FID_COND_MRKT_DIV_CODE": mk, "FID_INPUT_ISCD": symbol, "FID_INPUT_DATE_1": start.strftime("%Y%m%d"),
                "FID_INPUT_DATE_2": cursor.strftime("%Y%m%d"), "FID_PERIOD_DIV_CODE": "D"})
            got = [b for b in (j.get("output2") or []) if b.get("stck_bsop_date")]
            if not got:
                break
            rows += got
            earliest = min(b["stck_bsop_date"] for b in got)
            nxt = dt.datetime.strptime(earliest, "%Y%m%d").date() - dt.timedelta(days=1)
            near = (start + dt.timedelta(days=12)).strftime("%Y%m%d")
            if earliest <= start.strftime("%Y%m%d") or nxt >= cursor or (len(got) < 100 and earliest <= near):
                break                              # 한 페이지(100)보다 적게 왔고 시작일 근처면 끝 — 빈 페이지 한 번 더 안 부름
            cursor = nxt
        df = _frame(rows, "stck_bsop_date", {"open": "ovrs_nmix_oprc", "high": "ovrs_nmix_hgpr", "low": "ovrs_nmix_lwpr",
                                             "close": "ovrs_nmix_prpr", "volume": "acml_vol"}, drop_zero_volume=False)
        return df.iloc[-count:]

    def minute_today(self, code: str, until: str = "153000", pages: int = 13) -> pd.DataFrame:
        """당일 1분봉. 한 번에 30봉, until(HHMMSS)부터 과거로 pages번."""
        rows, hour = [], until
        for _ in range(pages):
            j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice", {
                "FID_ETC_CLS_CODE": "", "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code,
                "FID_INPUT_HOUR_1": hour, "FID_PW_DATA_INCU_YN": "Y"})
            got = [b for b in j.get("output2", []) if b.get("stck_cntg_hour")]
            if not got:
                break
            rows += got
            first = min(b["stck_cntg_hour"] for b in got)
            if first <= "090000" or len(got) < 30:
                break
            hour = (dt.datetime.strptime(first, "%H%M%S") - dt.timedelta(minutes=1)).strftime("%H%M%S")
        return _minute_frame(rows)

    def minute_window(self, code: str, hour: str) -> list[dict]:
        """당일 1분봉 한 페이지: hour(HHMMSS)까지 최근 30봉 원본 행. 여러 창을 동시에 받을 때 쓴다."""
        j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-time-itemchartprice", {
            "FID_ETC_CLS_CODE": "", "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code,
            "FID_INPUT_HOUR_1": hour, "FID_PW_DATA_INCU_YN": "Y"})
        return [b for b in j.get("output2", []) if b.get("stck_cntg_hour")]

    def minute_day(self, code: str, day: dt.date, until: str = "153000", pages: int = 4) -> pd.DataFrame:
        """과거 특정일 1분봉 (실전 전용, 최근 1년). 한 번에 120봉."""
        rows, hour = [], until
        for _ in range(pages):
            j, _ = self.get("/uapi/domestic-stock/v1/quotations/inquire-time-dailychartprice", {
                "FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": code, "FID_INPUT_HOUR_1": hour,
                "FID_INPUT_DATE_1": day.strftime("%Y%m%d"), "FID_PW_DATA_INCU_YN": "Y",
                "FID_FAKE_TICK_INCU_YN": ""})
            got = [b for b in j.get("output2", []) if b.get("stck_cntg_hour")
                   and b.get("stck_bsop_date") == day.strftime("%Y%m%d")]
            if not got:
                break
            rows += got
            first = min(b["stck_cntg_hour"] for b in got)
            if first <= "090000":
                break
            hour = (dt.datetime.strptime(first, "%H%M%S") - dt.timedelta(minutes=1)).strftime("%H%M%S")
        return _minute_frame(rows)

    # ---------- 해외 ----------
    def us_price(self, symbol: str, exchange: str = "NAS") -> dict:
        """미국 현재가. exchange = NAS / NYS / AMS. 무료 시세는 지연일 수 있음."""
        j, _ = self.get("/uapi/overseas-price/v1/quotations/price",
                        {"AUTH": "", "EXCD": exchange, "SYMB": symbol})
        o = j.get("output", {})
        return {"symbol": symbol, "price": _num(o.get("last")), "change": _num(o.get("diff")),
                "change_pct": _num(o.get("rate")), "volume": _num(o.get("tvol")), "prev_close": _num(o.get("base"))}

    def us_daily(self, symbol: str, exchange: str = "NAS", count: int = 300, period: str = "D") -> pd.DataFrame:
        """미국 일·주·월봉(수정주가). 한 번에 100봉 → 과거로 이어 받는다."""
        gubn = {"D": "0", "W": "1", "M": "2"}[period]
        rows, bymd = [], ""
        while len(rows) < count:
            j, _ = self.get("/uapi/overseas-price/v1/quotations/dailyprice", {
                "AUTH": "", "EXCD": exchange, "SYMB": symbol, "GUBN": gubn, "BYMD": bymd, "MODP": "1"})
            got = [b for b in j.get("output2", []) if b.get("xymd")]
            rows += got
            if len(got) < 100:
                break
            earliest = min(b["xymd"] for b in got)
            bymd = (dt.datetime.strptime(earliest, "%Y%m%d") - dt.timedelta(days=1)).strftime("%Y%m%d")
        df = _frame(rows, "xymd", {"open": "open", "high": "high", "low": "low", "close": "clos", "volume": "tvol"})
        return df.iloc[-count:] if count else df


def _json(r: requests.Response) -> dict:
    try:
        j = r.json()
        return j if isinstance(j, dict) else {}
    except ValueError:
        return {}


INVESTOR_DETAIL = {
    "close": "stck_clpr", "change_pct": "prdy_ctrt", "foreign_qty": "frgn_ntby_qty", "inst_qty": "orgn_ntby_qty",
    "foreign_amt": "frgn_ntby_tr_pbmn", "inst_amt": "orgn_ntby_tr_pbmn", "securities_amt": "scrt_ntby_tr_pbmn",
    "invtrust_amt": "ivtr_ntby_tr_pbmn", "pe_fund_amt": "pe_fund_ntby_tr_pbmn", "pension_fund_amt": "fund_ntby_tr_pbmn",
    "insurance_amt": "insu_ntby_tr_pbmn", "bank_amt": "bank_ntby_tr_pbmn", "corp_amt": "etc_corp_ntby_tr_pbmn"}


def _frame(rows: list[dict], date_key: str, cols: dict[str, str], drop_zero_volume: bool = True) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=list(cols)).rename_axis("date")
    df = pd.DataFrame({k: [r.get(v) for r in rows] for k, v in cols.items()})
    df.index = pd.to_datetime([r[date_key] for r in rows], format="%Y%m%d")
    df.index.name = "date"
    df = df.apply(pd.to_numeric, errors="coerce")
    df = df[~df.index.duplicated(keep="first")].sort_index()
    if drop_zero_volume and "volume" in df:
        df = df.dropna(subset=["close"])
        df = df[df["volume"] > 0]
    return df


def _minute_frame(rows: list[dict]) -> pd.DataFrame:
    cols = {"open": "stck_oprc", "high": "stck_hgpr", "low": "stck_lwpr", "close": "stck_prpr", "volume": "cntg_vol"}
    if not rows:
        return pd.DataFrame(columns=list(cols)).rename_axis("time")
    df = pd.DataFrame({k: [r.get(v) for r in rows] for k, v in cols.items()}).apply(pd.to_numeric, errors="coerce")
    df.index = pd.to_datetime([r["stck_bsop_date"] + r["stck_cntg_hour"] for r in rows], format="%Y%m%d%H%M%S")
    df.index.name = "time"
    return df[~df.index.duplicated(keep="first")].sort_index()
