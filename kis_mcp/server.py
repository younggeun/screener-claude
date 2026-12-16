"""한투(KIS) 조회 전용 원격 MCP 서버.

  KIS_APP_KEY, KIS_APP_SECRET, KIS_ENV   한투 키 (계좌번호는 받지 않음)
  MCP_TOKEN                              접속 비밀값 (32자 이상). URL /mcp/<MCP_TOKEN> 또는 헤더 Authorization: Bearer <MCP_TOKEN>
  PORT                                   기본 8080

python -m kis_mcp.server  → http://0.0.0.0:$PORT/mcp/<MCP_TOKEN>
"""
from __future__ import annotations

import hmac
from concurrent.futures import ThreadPoolExecutor
import os
import re
import threading
import time

import anyio
import pandas as pd
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

import kis
from kis.client import KisError

from .analysis import summarize

INSTRUCTIONS = """한국투자증권 Open API 시세 조회 (조회 전용, 주문 불가).
주가·차트 분석은 이 도구를 먼저 쓰고, 여기서 안 되는 것(기술 등급·뉴스·경제지표·차트 이미지·미국 지수 자체)만 TradingView로 보충한다.
국내 종목은 6자리 코드(삼성전자 005930). 일봉은 수정주가. 수급의 당일분은 장 마감 후 확정.
분석은 kis_analyze 하나로 대부분(추세 템플릿·이평·ATR·52주·거래량·지수 대비) 충분하다."""

mcp = FastMCP("kis", instructions=INSTRUCTIONS, stateless_http=True, json_response=True,
              streamable_http_path="/mcp",
              transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

CODE = re.compile(r"^[0-9A-Z]{6}$")
SYMBOL = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
EXCHANGES = {"NAS", "NYS", "AMS"}

# ---------- 짧은 메모리 캐시 ----------
_cache: dict[tuple, tuple[float, object]] = {}
_cache_lock = threading.Lock()


def _cached(ttl: float, key: tuple, fn):
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _cache_lock:
        if len(_cache) > 500:
            _cache.clear()
        _cache[key] = (now, val)
    return val


def market_index(market: str | None) -> str:
    """inquire-price 대표시장명 → 비교 지수. 코스닥 계열이면 KOSDAQ, 나머지 KOSPI."""
    m = (market or "").upper()
    return "KOSDAQ" if ("KOSDAQ" in m or "코스닥" in m or m.startswith("KSQ")) else "KOSPI"


def _client():
    return kis.get_client()


def _code(code: str) -> str:
    code = code.strip().upper()
    if not CODE.match(code):
        raise ValueError("국내 종목코드는 6자리 (예: 005930)")
    return code


def _sym(symbol: str, exchange: str) -> tuple[str, str]:
    symbol, exchange = symbol.strip().upper(), exchange.strip().upper()
    if not SYMBOL.match(symbol):
        raise ValueError("미국 티커 형식 오류 (예: AAPL)")
    if exchange not in EXCHANGES:
        raise ValueError("exchange는 NAS / NYS / AMS")
    return symbol, exchange


def _csv(df: pd.DataFrame, fmt: str = "%Y-%m-%d") -> str:
    if df.empty:
        return "(데이터 없음)"
    d = df.copy()
    d.index = d.index.strftime(fmt)
    return d.to_csv(float_format="%.6g")


async def _run(fn, *a):
    try:
        return await anyio.to_thread.run_sync(lambda: fn(*a))
    except KisError as e:
        raise ValueError(f"한투 오류 {e.msg_cd}: {e.msg1}") from None


def _count(n: int, hi: int = 1000) -> int:
    return max(1, min(int(n), hi))


# ---------- 도구 ----------
@mcp.tool()
async def kis_price(code: str) -> dict:
    """국내 주식 현재가·등락·거래대금·시총(억원)·PER/PBR/EPS/BPS·52주 고저·외인 소진율·업종. code: 6자리."""
    c = _code(code)
    return await _run(lambda: _cached(20, ("price", c), lambda: _client().price(c)))


@mcp.tool()
async def kis_daily(code: str, count: int = 120, period: str = "D", adjusted: bool = True) -> str:
    """국내 주식 OHLCV (CSV: date,open,high,low,close,volume,value). period D/W/M, count 최대 1000, adjusted=수정주가."""
    c, n, p = _code(code), _count(count), period.upper()
    if p not in ("D", "W", "M"):
        raise ValueError("period는 D / W / M")
    df = await _run(lambda: _cached(300, ("daily", c, n, p, adjusted), lambda: _client().daily(c, n, p, adjusted)))
    return _csv(df)


@mcp.tool()
async def kis_index(index: str = "KOSPI", count: int = 120, period: str = "D") -> str:
    """국내 지수 OHLCV (CSV). index: KOSPI / KOSDAQ / KOSPI200 또는 업종코드 4자리."""
    i, n, p = index.strip().upper(), _count(count), period.upper()
    if p not in ("D", "W", "M"):
        raise ValueError("period는 D / W / M")
    if i not in kis.client.INDEX_CODE and not re.fullmatch(r"\d{4}", i):
        raise ValueError("index는 KOSPI / KOSDAQ / KOSPI200 또는 업종코드 4자리")
    df = await _run(lambda: _cached(300, ("index", i, n, p), lambda: _client().index_daily(i, n, p)))
    return _csv(df)


@mcp.tool()
async def kis_investor(code: str) -> str:
    """국내 종목 일별 투자자 순매수 최근 약 30거래일 (CSV: 개인·외국인·기관 수량 qty, 금액 amt 백만원). 당일분은 장 마감 후 확정."""
    c = _code(code)
    df = await _run(lambda: _cached(300, ("investor", c), lambda: _client().investor(c)))
    return _csv(df)


@mcp.tool()
async def kis_minute(code: str, day: str = "") -> str:
    """국내 종목 1분봉 (CSV). day 비우면 당일, YYYY-MM-DD면 그날(최근 1년)."""
    import datetime as dt
    c = _code(code)
    if day:
        d = dt.date.fromisoformat(day)
        df = await _run(lambda: _cached(3600, ("minute", c, day), lambda: _client().minute_day(c, d, pages=4)))
    else:
        df = await _run(lambda: _cached(30, ("minute", c), lambda: _client().minute_today(c)))
    return _csv(df, "%Y-%m-%d %H:%M")


@mcp.tool()
async def kis_analyze(code: str) -> dict:
    """국내 종목 한 번에 분석: 현재가·밸류 + 일봉 300개로 계산한 이평(10/20/50/150/200)·추세 템플릿·ATR·ADR·52주 위치·
    거래량 배수·기간 수익률·소속 지수 대비 초과수익/RS선 + 최근 수급 5·20일 합계."""
    c = _code(code)

    def work():
        cl = _client()
        with ThreadPoolExecutor(4) as ex:  # 호출 제한은 클라이언트가 공유해서 지킴
            f_price = ex.submit(_cached, 20, ("price", c), lambda: cl.price(c))
            f_df = ex.submit(_cached, 300, ("daily", c, 300, "D", True), lambda: cl.daily(c, 300))
            f_inv = ex.submit(_cached, 300, ("investor", c), lambda: cl.investor(c))
            f_idx = {m: ex.submit(_cached, 300, ("index", m, 300, "D"), lambda m=m: cl.index_daily(m, 300))
                     for m in ("KOSPI", "KOSDAQ")}
            price = f_price.result()
            idx_name = market_index(price.get("market"))
            out = {"price": price, "technical": summarize(f_df.result(), f_idx[idx_name].result(), idx_name)}
        try:
            inv = f_inv.result()
            inv = inv.dropna(subset=["foreign_amt"])
            out["flows_amt_million_krw"] = {
                f"{k}_{n}d": float(inv[f"{k}_amt"].iloc[-n:].sum()) for k in ("foreign", "inst", "retail") for n in (5, 20)}
            out["flows_last_date"] = inv.index[-1].strftime("%Y-%m-%d") if len(inv) else None
        except KisError as e:
            out["flows_warning"] = f"수급 조회 실패 {e.msg_cd}"
        return out

    return await _run(work)


@mcp.tool()
async def kis_us_price(symbol: str, exchange: str = "NAS") -> dict:
    """미국 주식 현재가. exchange: NAS(나스닥) / NYS(뉴욕) / AMS(아멕스)."""
    s, e = _sym(symbol, exchange)
    return await _run(lambda: _cached(20, ("usprice", s, e), lambda: _client().us_price(s, e)))


@mcp.tool()
async def kis_us_daily(symbol: str, exchange: str = "NAS", count: int = 120, period: str = "D") -> str:
    """미국 주식 OHLCV (CSV, 수정주가). period D/W/M, count 최대 1000."""
    s, e, n, p = *_sym(symbol, exchange), _count(count), period.upper()
    if p not in ("D", "W", "M"):
        raise ValueError("period는 D / W / M")
    df = await _run(lambda: _cached(300, ("usdaily", s, e, n, p), lambda: _client().us_daily(s, e, n, p)))
    return _csv(df)


@mcp.tool()
async def kis_us_analyze(symbol: str, exchange: str = "NAS") -> dict:
    """미국 종목 한 번에 분석: 현재가 + 일봉 300개로 계산한 이평·추세 템플릿·ATR·52주 위치·거래량·기간 수익률 (지수 대비는 없음)."""
    s, e = _sym(symbol, exchange)

    def work():
        cl = _client()
        price = _cached(20, ("usprice", s, e), lambda: cl.us_price(s, e))
        df = _cached(300, ("usdaily", s, e, 300, "D"), lambda: cl.us_daily(s, e, 300))
        return {"price": price, "technical": summarize(df)}

    return await _run(work)


# ---------- 접속 비밀값 확인 ----------
class TokenGate:
    """/mcp/<token> 또는 Authorization: Bearer <token> 만 통과. 그 밖은 404. /healthz 는 열어 둠."""

    def __init__(self, app, token: str):
        self.app, self.token = app, token.encode()
        self.safe = token.replace("+", "-").replace("/", "_").rstrip("=").encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if path == "/healthz":
            return await _plain(send, 200, b"ok")
        ok = False
        if path.startswith("/mcp/"):
            # Render가 만든 값은 base64라 + / = 가 섞일 수 있음 → 원문과 URL-safe 형태 모두 허용
            rest = path[5:]
            ok = any(hmac.compare_digest(v.encode(), self.token) or hmac.compare_digest(v.encode(), self.safe)
                     for v in (rest, rest.rstrip("/")))
            if ok:
                scope = dict(scope, path="/mcp", raw_path=b"/mcp")
        elif path.rstrip("/") == "/mcp":
            auth = dict(scope.get("headers", [])).get(b"authorization", b"")
            ok = auth.startswith(b"Bearer ") and hmac.compare_digest(auth[7:].strip(), self.token)
        if not ok:
            return await _plain(send, 404, b"not found")
        return await self.app(scope, receive, send)


async def _plain(send, status: int, body: bytes):
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"text/plain"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


def build_app():
    token = os.environ.get("MCP_TOKEN", "")
    if len(token) < 32:
        raise SystemExit("MCP_TOKEN(32자 이상)이 필요합니다")
    return TokenGate(mcp.streamable_http_app(), token)


def main():
    uvicorn.run(build_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")),
                proxy_headers=True, forwarded_allow_ips="*", log_level="info",
                access_log=False)  # 접속 로그에 URL(비밀값) 남기지 않음


if __name__ == "__main__":
    main()
