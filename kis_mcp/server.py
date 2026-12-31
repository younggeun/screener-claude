"""한투(KIS) 조회 전용 원격 MCP 서버.

  KIS_APP_KEY, KIS_APP_SECRET, KIS_ENV   한투 키 (계좌번호는 받지 않음)
  MCP_TOKEN                              접속 비밀값 (32자 이상). URL /mcp/<MCP_TOKEN> 또는 헤더 Authorization: Bearer <MCP_TOKEN>
  PORT                                   기본 8080

python -m kis_mcp.server  → http://0.0.0.0:$PORT/mcp/<MCP_TOKEN>
"""
from __future__ import annotations

import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import os
import re
import threading
import time

import anyio
import requests
import pandas as pd
import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

import kis
from kis import marketnow
from kis.client import KST, KisError

from . import discord as dc
from . import screener as scr
from . import slack as sb
from .analysis import flow_summary, summarize

INSTRUCTIONS = """한국투자증권 Open API 시세 조회 (조회 전용, 주문 불가).
주가·차트 분석은 이 도구를 먼저 쓰고, 여기서 안 되는 것(기술 등급·뉴스·경제지표·차트 이미지·미국 지수 자체)만 TradingView로 보충한다.
국내 종목은 6자리 코드(삼성전자 005930). 일봉은 수정주가. 수급의 당일분은 장 마감 후 확정.
"주식분석해줘"(국내 종목)는 kis_report 한 번으로 시작한다: 스캔 위치·시장 국면·kis_analyze·수급·실적·뉴스가 한꺼번에 온다
(도구를 하나씩 여러 번 부르는 것보다 훨씬 빠르다). 가격 레벨 지도가 필요하면 kis_report(code, bars=300).
추가 확인만 개별 도구로: kis_daily(300개까지는 kis_report가 받아 둔 것을 재사용해 즉시), kis_minute, kis_sectors.
Claude판 국장 스캔 결과(오늘 픽·관심·빠진 이유·실제 승률)는 screener_* 도구로 본다.
실적·컨센서스는 kis_fundamentals, 뉴스 제목은 kis_news, 미국 지수·환율은 kis_global, 업종 강도는 kis_sectors, 개장일은 kis_market_calendar.
"오늘 시장 어때" 같은 시장 점검은 market_brief 한 번으로 (개장·미국 지수·환율·국면·주도 업종·외국인 기관 상위·오늘 돌파·픽).
디스코드 게시는 사용자가 "올려"라고 할 때만 discord_post로 (종목마다 포럼 글 하나, 새 분석은 그 글에 달려 맨 위로 올라감).
Slack 읽기·검색은 기존 Slack 커넥터로, Slack에 글·댓글을 쓸 때는 slack_bot_post(Claude 전용 봇 명의)로 한다.
slack_bot_post가 실패하면 그 오류를 사용자에게 알리고, 다른 계정(Slack 커넥터의 사용자 계정)으로 대신 보내지 않는다."""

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


# ---------- 일봉: 과거분은 하루 한 번, 오늘 봉만 새로 ----------
DAY = 12 * 3600
PRICE_TTL = 60      # 현재가: 한 번 분석하는 동안(analyze·flow·fundamentals) 다시 안 받게
HIST_BARS = 300     # 종목 과거 일봉: kis_analyze(253개 필요)·kis_report(bars=300)·kis_daily가 같이 쓴다 (한투 4번)


def _phase() -> tuple[str, bool]:
    """(오늘 날짜, 장 시작 후인지). 장 시작 전에 받은 과거분은 장이 열리면 다시 받는다."""
    now = pd.Timestamp.now(tz=KST)
    return now.strftime("%Y-%m-%d"), now.strftime("%H%M") >= "0900"


def _daily_live(cl, c: str, price: dict | None) -> pd.DataFrame:
    """종목 일봉 최근 300개 (kis_analyze·kis_report·kis_daily 공용). 과거분은 그날 한 번 받아 두고, 오늘 봉은 현재가(price)로 고쳐 쓴다."""
    d, opened = _phase()
    df = _cached(DAY, ("daily_hist", c, d, opened), lambda: cl.daily(c, HIST_BARS))
    if price and price.get("price") and price.get("volume") and len(df) and df.index[-1].strftime("%Y-%m-%d") == d:
        df = df.copy()
        for col, k in (("open", "open"), ("high", "high"), ("low", "low"), ("close", "price"), ("volume", "volume"),
                       ("value", "value")):
            if col in df and price.get(k) is not None:
                df.iloc[-1, df.columns.get_loc(col)] = price[k]
    return df


def _site_hist(kind: str, key: str) -> pd.DataFrame | None:
    """야간 스캔이 사이트에 둔 과거 일봉 (data/hist.json: 지수·미국 지수·환율). 없거나 못 받으면 None."""
    try:
        from kis.histsnap import unpack
        return unpack(scr.fetch("data/hist.json", ttl=1800)[kind][key])
    except Exception:  # noqa: BLE001 — 없으면 한투에서 직접 받는다
        return None


def _stitch(hist: pd.DataFrame | None, recent: pd.DataFrame, n: int) -> pd.DataFrame | None:
    """사이트 과거분 + 방금 받은 최근분. 둘 사이에 빈 날이 있으면 None (그땐 한투에서 전부 받음)."""
    if hist is None or not len(hist) or not len(recent) or recent.index[0] > hist.index[-1]:
        return None
    recent = recent[[c for c in hist.columns if c in recent.columns]]
    return pd.concat([hist[hist.index < recent.index[0]], recent]).iloc[-n:]


def _index_live(cl, m: str) -> pd.DataFrame:
    """지수 일봉 300개. 과거분은 사이트(야간 스캔)에서, 최근 열흘만 1분마다 한투에서 (한 번 호출).
    사이트 것이 없거나 끊겨 있으면 한투에서 300개를 받아 그날 하루 캐시."""
    recent = _cached(60, ("index_recent", m), lambda: cl.index_daily(m, 10))
    df = _stitch(_site_hist("index", m), recent, 300)
    if df is None:
        d, opened = _phase()
        hist = _cached(DAY, ("index_hist", m, d, opened), lambda: cl.index_daily(m, 300))
        df = pd.concat([hist[~hist.index.isin(recent.index)], recent]).sort_index().iloc[-300:]
    return df


def _global_live(cl, sym: str) -> pd.DataFrame:
    """미국 지수·환율 일봉 260개. _index_live와 같은 방식 (최근분 10분 캐시, 과거분은 사이트 또는 하루 캐시)."""
    recent = _cached(600, ("global_recent", sym), lambda: cl.global_daily(sym, 10))
    df = _stitch(_site_hist("global", sym), recent, 260)
    if df is None:
        hist = _cached(DAY, ("global_hist", sym, _phase()[0]), lambda: cl.global_daily(sym, 260))
        df = pd.concat([hist[~hist.index.isin(recent.index)], recent]).sort_index().iloc[-260:]
    return df


# ---------- 도구 ----------
@mcp.tool()
async def kis_price(code: str) -> dict:
    """국내 주식 현재가·등락·거래대금·시총(억원)·PER/PBR/EPS/BPS·52주 고저·외인 소진율·업종. code: 6자리."""
    c = _code(code)
    return await _run(lambda: _cached(PRICE_TTL, ("price", c), lambda: _client().price(c)))


@mcp.tool()
async def kis_daily(code: str, count: int = 120, period: str = "D", adjusted: bool = True) -> str:
    """국내 주식 OHLCV (CSV: date,open,high,low,close,volume,value). period D/W/M, count 최대 1000, adjusted=수정주가."""
    c, n, p = _code(code), _count(count), period.upper()
    if p not in ("D", "W", "M"):
        raise ValueError("period는 D / W / M")
    d, opened = _phase()
    shared = ("daily_hist", c, d, opened) in _cache or n > 60     # 몇 개만 볼 땐 300개를 새로 받지 않는다
    if p == "D" and adjusted and n <= HIST_BARS and shared:     # kis_analyze가 받아 둔 일봉을 같이 씀 (오늘 봉만 현재가로)
        def work():
            cl = _client()
            return _daily_live(cl, c, _cached(PRICE_TTL, ("price", c), lambda: cl.price(c))).iloc[-n:]
        return _csv(await _run(work))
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
async def kis_flow(code: str) -> dict:
    """국내 종목 수급 상세: 외국인·기관·개인·프로그램 순매수의 연속 일수(+매수/−매도)와 1·5·10·20일 합계(백만원),
    외국인 보유율, 최근 10거래일 표. 당일분은 장 마감 후 확정."""
    c = _code(code)
    return await _run(_flow_sync, c)


def _flow_sync(c: str) -> dict:
    cl = _client()
    inv = _cached(300, ("investor", c), lambda: cl.investor(c)).dropna(subset=["foreign_amt"])
    try:
        prog = _cached(300, ("program", c), lambda: cl.program_daily(c))
    except KisError:                       # 프로그램 매매만 실패하면 나머지 수급은 준다 (kis_analyze와 같게)
        prog = None
    price = _cached(PRICE_TTL, ("price", c), lambda: cl.price(c))
    table = inv[["close", "foreign_amt", "inst_amt", "retail_amt"]]
    if prog is not None:
        table = table.join(prog[["program_net_amt"]], how="left")
    return {"code": c, "foreign_holding_pct": price.get("foreign_pct"), **flow_summary(inv, prog),
            "last_10d": _csv(table.iloc[-10:])}


FLOW_MKT = {"ALL": "0000", "KOSPI": "0001", "KOSDAQ": "1001"}
FLOW_WHO = {"both": "0", "foreign": "1", "inst": "2"}


@mcp.tool()
async def kis_flow_rank(who: str = "foreign", side: str = "buy", market: str = "ALL", by: str = "amount",
                        limit: int = 20, date: str = "") -> dict:
    """외국인·기관 순매수(또는 순매도) 상위 종목. 금액 백만원.
    date 비우면 오늘 장중 가집계(실시간). 한투는 밤사이 집계를 비우므로 장 시작 전·새벽엔 최근 저장분(전 거래일 마감 후)으로 대신 준다.
    date=YYYY-MM-DD 면 그날 장 마감 후 저장분 (매일 스캔 때 저장, KOSPI·KOSDAQ 각각, 금액 기준).
    who: foreign / inst / both(실시간만), side: buy / sell, market: ALL(실시간만) / KOSPI / KOSDAQ, by: amount / qty(실시간만)."""
    mk, w = market.upper(), who.lower()
    if FLOW_MKT.get(mk) is None or FLOW_WHO.get(w) is None or side not in ("buy", "sell") or by not in ("amount", "qty"):
        raise ValueError("who: foreign/inst/both, side: buy/sell, market: ALL/KOSPI/KOSDAQ, by: amount/qty")
    n = max(1, min(int(limit), 30))
    head = {"who": w, "side": side, "market": mk, "by": by, "unit": "백만원"}
    if not date:
        m, srt, b = FLOW_MKT[mk], ("0" if side == "buy" else "1"), ("1" if by == "amount" else "0")
        rows = await _run(lambda: _cached(120, ("fi_rank", m, FLOW_WHO[w], srt, b),
                                          lambda: _client().foreign_inst_rank(m, FLOW_WHO[w], srt, b)))
        if rows:
            return {**head, "source": "실시간 장중 가집계 (마감 후 확정치와 다를 수 있음)", "items": rows[:n]}
        live_note = "오늘 가집계가 비어 있음 (장 시작 전이거나 한투가 밤사이 집계를 비운 시간)"
    else:
        live_note = None
    snap = await _srun(_flow_snapshot, date, w, side, mk)
    if snap is None:
        return {**head, "items": [], "note": (live_note or f"{date} 저장분 없음") +
                "; 저장된 마감 순위도 없음. 저장은 매 거래일 스캔(16:45) 때 쌓인다"}
    d, items, why, kind = snap
    return {**head, "source": f"{d} 장 마감 후 저장분 ({kind})", "items": items[:n],
            **({"note": live_note + f" → 최근 저장분({d})으로 대신" if live_note else why} if (live_note or why) else {})}


def _flow_snapshot(date: str, who: str, side: str, market: str):
    """저장된 마감 순위. 없으면 None. market ALL·who both 는 저장 안 하므로 가까운 것으로 바꿔 알려 준다."""
    try:
        ds = scr.fetch("flows/dates.json")
    except (ValueError, requests.RequestException):
        return None
    if not ds:
        return None
    d = date or ds[0]
    if d not in ds:
        raise ValueError(f"{d} 저장분 없음. 가능한 날짜(최근): {', '.join(ds[:10])}")
    snap = scr.fetch(f"flows/{d}.json", ttl=3600)
    notes = []
    w = who if who in ("foreign", "inst") else "foreign"
    if w != who:
        notes.append("저장분은 외국인·기관 따로만 있어 외국인 목록을 줌")
    if market in ("KOSPI", "KOSDAQ"):
        items = snap["lists"].get(f"{w}_{side}_{market}", [])
    else:
        notes.append("저장분은 KOSPI·KOSDAQ 따로라 두 시장을 금액순으로 합침")
        key = "foreign_amt" if w == "foreign" else "inst_amt"
        items = sorted(snap["lists"].get(f"{w}_{side}_KOSPI", []) + snap["lists"].get(f"{w}_{side}_KOSDAQ", []),
                       key=lambda r: (r.get(key) or 0), reverse=(side == "buy"))
        items = [{**r, "rank": i + 1} for i, r in enumerate(items)]
    kind = "확정치. est=true 인 종목만 가집계" if snap.get("final") else "가집계"
    return d, items, "; ".join(notes) or None, kind


@mcp.tool()
async def kis_minute(code: str, day: str = "") -> str:
    """국내 종목 1분봉 (CSV). day 비우면 당일, YYYY-MM-DD면 그날(최근 1년)."""
    import datetime as dt
    c = _code(code)
    if day:
        d = dt.date.fromisoformat(day)
        df = await _run(lambda: _cached(3600, ("minute", c, day), lambda: _client().minute_day(c, d, pages=4)))
    else:
        df = await _run(lambda: _minute_today(c))
    return _csv(df, "%Y-%m-%d %H:%M")


GRID = [f"{h:02d}{m:02d}00" for h in range(9, 16) for m in (0, 30) if "0900" <= f"{h:02d}{m:02d}" <= "1530"]


def _minute_windows(now_hm: str) -> list[str]:
    """당일 1분봉 창의 끝 시각들. 고정 30분 눈금(09:00, 09:30 … 15:30) 중 지난 것 + 지금 시각.
    한 창 = 그 시각까지 30봉. 눈금이 고정이라 지난 창은 그날 내내 캐시로 다시 쓴다."""
    now = min(now_hm, "1530") + "00"
    out = [g for g in GRID if g <= now]
    if now not in out:
        out.append(now)
    return out


def _minute_today(c: str) -> pd.DataFrame:
    """당일 1분봉: 창들을 동시에 받는다. 끝난 창은 그날 내내 캐시, 지금 창만 30초."""
    from kis.client import _minute_frame
    cl = _client()
    now = pd.Timestamp.now(tz=KST)
    d, hm = now.strftime("%Y%m%d"), now.strftime("%H%M")
    if hm < "0900":
        return _minute_frame([])
    done = (now - pd.Timedelta(minutes=1)).strftime("%H%M00")

    def one(h):
        ttl = DAY if h <= done else 30
        return _cached(ttl, ("minute_win", c, d, h), lambda: cl.minute_window(c, h))
    with ThreadPoolExecutor(4) as ex:
        rows = [r for part in ex.map(one, _minute_windows(hm)) for r in part if r.get("stck_bsop_date") == d]
    return _minute_frame(rows)


@mcp.tool()
async def kis_analyze(code: str) -> dict:
    """국내 종목 한 번에 분석: 현재가·밸류 + 일봉(최근 300개, kis_daily와 공유)으로 계산한 이평(10/20/50/150/200)·추세 템플릿·ATR·ADR·52주 위치·
    거래량 배수·기간 수익률·소속 지수 대비 초과수익/RS선 + 최근 수급 5·20일 합계."""
    return await _run(_analyze_sync, _code(code))


def _analyze_sync(c: str) -> dict:
    cl = _client()
    with ThreadPoolExecutor(4) as ex:  # 호출 제한은 클라이언트가 공유해서 지킴
        f_price = ex.submit(_cached, PRICE_TTL, ("price", c), lambda: cl.price(c))
        f_df = ex.submit(_daily_live, cl, c, None)          # 과거분 (하루 한 번)
        f_inv = ex.submit(_cached, 300, ("investor", c), lambda: cl.investor(c))
        f_prog = ex.submit(_cached, 300, ("program", c), lambda: cl.program_daily(c))
        price = f_price.result()
        idx_name = market_index(price.get("market"))       # 필요한 지수 하나만
        f_idx = ex.submit(_index_live, cl, idx_name)
        f_df.result()
        df = _daily_live(cl, c, price)                       # 오늘 봉은 현재가로
        out = {"price": price, "technical": summarize(df, f_idx.result(), idx_name)}
    try:
        try:
            prog = f_prog.result()
        except KisError:
            prog = None
        out["flows"] = flow_summary(f_inv.result().dropna(subset=["foreign_amt"]), prog)
    except KisError as e:
        out["flows_warning"] = f"수급 조회 실패 {e.msg_cd}"
    return out


@mcp.tool()
async def kis_report(code: str, bars: int = 0, news: int = 10) -> dict:
    """국내 종목 분석에 필요한 것을 한 번에 (도구 여러 번 부르는 것보다 빠름 — "주식분석해줘"는 이것부터):
    screener(스캔 위치·근거·빠진 이유 = screener_stock) + regime(시장 국면·비중 = screener_today의 국면)
    + analysis(= kis_analyze) + flow(수급 상세 = kis_flow) + fundamentals(실적·투자의견 = kis_fundamentals)
    + news(뉴스·공시 제목). bars>0 이면 daily(일봉 CSV, 최대 300개)도 함께 — 가격 레벨 지도가 필요할 때 300.
    한 부분이 실패해도 나머지는 주고 그 부분에 error만 적는다."""
    c, nb, nn = _code(code), max(0, min(int(bars), HIST_BARS)), max(0, min(int(news), 40))

    def part(fn):
        try:
            return fn()
        except KisError as e:
            return {"error": f"한투 오류 {e.msg_cd}: {e.msg1}"}
        except requests.RequestException as e:
            return {"error": f"스캔 결과를 읽지 못함: {type(e).__name__}"}
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"[:200]}

    def work():
        jobs = {   # 스캔 결과(사이트)와 한투 조회는 동시에. 한투 쪽 초당 한도는 클라이언트가 지킴
            "screener": lambda: scr.stock(c, "", 5, 0, scr.COST_PCT),
            "regime": lambda: scr.regime_brief(scr.report()),
            "analysis": lambda: _analyze_sync(c),
        }
        if nn:
            jobs["news"] = lambda: _cached(120, ("news", c), lambda: _client().news(c))[:nn]
        with ThreadPoolExecutor(len(jobs)) as ex:
            fut = {k: ex.submit(part, f) for k, f in jobs.items()}
            out = {"code": c, **{k: f.result() for k, f in fut.items()}}
        out["fundamentals"] = part(lambda: _fund_sync(c))         # analysis 뒤에: 받아 둔 현재가를 그대로 씀
        out["flow"] = part(lambda: _flow_sync(c))                 # 받아 둔 수급·현재가를 그대로 씀
        if nb:
            out["daily"] = part(lambda: _csv(_daily_live(_client(), c, _cached(PRICE_TTL, ("price", c),
                                                                                lambda: _client().price(c))).iloc[-nb:]))
        return out

    return await anyio.to_thread.run_sync(work)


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


# ---------- 실적 추정·투자의견·뉴스·휴장일 ----------
@mcp.tool()
async def kis_fundamentals(code: str) -> dict:
    """국내 종목 연간 실적(과거 3년)과 추정(2년), 컨센서스 의견, 최근 120일 증권사 투자의견·목표가(평균·최고·최저, 현재가 대비 여력).
    분기 실적은 한투에서 제공 안 됨 → 스크리너의 분기 EPS(screener_stock의 fund)를 함께 본다."""
    return await _run(_fund_sync, _code(code))


def _fund_sync(c: str) -> dict:
    cl = _client()
    est = _cached(3600, ("estimate", c), lambda: cl.estimate(c))
    ops = _cached(3600, ("opinion", c), lambda: cl.invest_opinion(c))
    price = _cached(PRICE_TTL, ("price", c), lambda: cl.price(c))
    out = {"code": c, "name": est.get("name"), "price": price.get("price"), **label_estimate(est)}
    if not est.get("years"):
        out["note"] = "한투에 이 종목 추정실적이 없음 (증권사 커버리지 없는 종목). 분기 실적은 screener_stock의 fund 참고"
    tg = [o["target"] for o in ops if o.get("target")]
    out["opinions_120d"] = {"count": len(ops), "brokers": len({o["broker"] for o in ops}),
                            "target_avg": round(sum(tg) / len(tg)) if tg else None,
                            "target_high": max(tg) if tg else None, "target_low": min(tg) if tg else None,
                            "upside_pct": round((sum(tg) / len(tg) / price["price"] - 1) * 100, 1) if tg and price.get("price") else None,
                            "recent": ops[:8]}
    return out


def label_estimate(est: dict) -> dict:
    """추정실적 행에 이름을 붙인다 (한투 문서 순서). 이름을 확신 못 하는 행은 원본 번호로 둔다."""
    years = est.get("years") or []
    inc_names = ["매출액(억원)", "매출액 증가율(%)", "영업이익(억원)", "영업이익 증가율(%)", "순이익(억원)", "순이익 증가율(%)"]
    rat_names = ["EBITDA(억원)", "EPS(원)", "EPS 증가율(%)", "PER(배)", "EV/EBITDA(배)", "ROE(%)", "부채비율(%)", "이자보상배율(배)"]
    def table(rows, names, scale):
        return {(names[i] if i < len(names) else f"row{i}"): dict(zip(years, [None if v is None else round(v / scale[i], 2) if i < len(scale) else v for v in r]))
                for i, r in enumerate(rows)}
    return {"consensus": est.get("consensus"), "estimate_date": est.get("estimate_date"), "years": years,
            "note": "마지막 2개 연도는 추정치(E)",
            "income": table(est.get("income") or [], inc_names, INC_SCALE),
            "ratios": table(est.get("ratios") or [], rat_names, RAT_SCALE)}


INC_SCALE = [1, 10, 1, 10, 1, 10]          # 증가율은 0.1% 단위로 옴 (삼성전자 2023 매출 증가율 -143 → -14.3%)
RAT_SCALE = [1, 10, 10, 10, 10, 10, 10, 10]


@mcp.tool()
async def kis_news(code: str = "", limit: int = 20) -> dict:
    """뉴스·공시 제목 최근 순 (본문 없음). code 비우면 전체 시장 최신 제목. 원인 파악용; 본문이 필요하면 그때 TradingView 뉴스."""
    c = _code(code) if code else ""
    rows = await _run(lambda: _cached(120, ("news", c), lambda: _client().news(c)))
    return {"code": c or None, "items": rows[:max(1, min(int(limit), 40))]}


@mcp.tool()
async def kis_market_calendar() -> dict:
    """국내 증시 개장일 달력: 오늘 개장 여부, 다음 개장일, 앞으로 약 한 달 휴장일. (한투 권고대로 하루 한 번만 실제 조회)"""
    import datetime as dt
    rows = await _run(lambda: _cached(6 * 3600, ("holiday", dt.date.today().isoformat()), lambda: _client().holidays()))
    today = rows[0] if rows else {}
    nxt = next((r for r in rows[1:] if r["open"]), None)
    return {"today": today, "next_open": nxt, "closed_days": [r for r in rows if not r["open"] and r["weekday"] not in "토일"],
            "days": rows}


# ---------- 해외 지수·환율 ----------
GLOBAL = {"SPX": "S&P500", "COMP": "나스닥 종합", "NDX": "나스닥100", ".DJI": "다우", "FX@KRW": "원/달러"}


@mcp.tool()
async def kis_global(symbol: str = "", count: int = 0) -> dict:
    """해외 지수·환율. symbol 비우면 S&P500·나스닥 종합·나스닥100·다우·원/달러 요약(종가, 1일·1주·1개월·3개월 수익률, 50·200일선 대비).
    symbol(SPX/COMP/NDX/.DJI/FX@KRW)과 count를 주면 일봉 CSV."""
    if symbol:
        sym = symbol.strip().upper() if not symbol.strip().startswith(".") else symbol.strip().upper()
        if sym not in GLOBAL:
            raise ValueError("symbol: SPX / COMP / NDX / .DJI / FX@KRW")
        n = _count(count or 120, 500)
        df = await _run(lambda: _cached(600, ("global", sym, n), lambda: _client().global_daily(sym, n)))
        return {"symbol": sym, "name": GLOBAL[sym], "csv": _csv(df)}

    def work():
        cl = _client()
        out = []

        def get(sym):
            try:
                return _global_live(cl, sym)
            except KisError as e:
                return e
        with ThreadPoolExecutor(5) as ex:                    # 5개를 동시에
            got = dict(zip(GLOBAL, ex.map(get, GLOBAL)))
        for sym, name in GLOBAL.items():
            df = got[sym]
            if isinstance(df, KisError):
                out.append({"symbol": sym, "name": name, "error": df.msg_cd})
                continue
            c = df["close"]
            def r(n):
                return round((c.iloc[-1] / c.iloc[-n - 1] - 1) * 100, 2) if len(c) > n else None
            def ma(n):
                return round((c.iloc[-1] / c.rolling(n).mean().iloc[-1] - 1) * 100, 2) if len(c) >= n else None
            out.append({"symbol": sym, "name": name, "date": df.index[-1].strftime("%Y-%m-%d"), "close": float(c.iloc[-1]),
                        "r1d": r(1), "r1w": r(5), "r1m": r(21), "r3m": r(63), "vs_ma50_pct": ma(50), "vs_ma200_pct": ma(200)})
        return {"items": out, "note": "미국 지수는 한국 시간 새벽 마감분까지"}

    return await _run(work)


# ---------- 업종 ----------
@mcp.tool()
async def kis_sectors(market: str = "KOSPI", sort: str = "r1m", date: str = "", live: bool = False) -> dict:
    """업종 순위. 기본은 장 마감 후 저장분(매 거래일 스캔 때): 업종별 1일·1주·1개월·3개월 수익률, 50일선 대비, 시장 대비 초과수익,
    그날 픽·관심 종목이 속한 업종. sort: r1d/r1w/r1m/r3m/rel1m/rel3m. live=True면 지금 업종 등락률만 실시간.
    market: KOSPI / KOSDAQ."""
    m = market.upper()
    if m not in ("KOSPI", "KOSDAQ") or sort not in ("r1d", "r1w", "r1m", "r3m", "rel1m", "rel3m", "ma50_pct"):
        raise ValueError("market: KOSPI/KOSDAQ, sort: r1d/r1w/r1m/r3m/rel1m/rel3m/ma50_pct")
    if live:
        from kis.sectorsnap import is_industry
        rows = await _run(lambda: _cached(60, ("sectors_live", m), lambda: _client().sector_quotes(m)))
        rows = sorted([r for r in rows if is_industry(r["code"], r["name"], m)], key=lambda r: -(r["change_pct"] or 0))
        return {"market": m, "source": "실시간 (장 시작 전엔 0)", "items": rows}

    def snap():
        ds = scr.fetch("sectors/dates.json")
        d = date or ds[0]
        if d not in ds:
            raise ValueError(f"{d} 업종 저장분 없음. 가능한 날짜(최근): {', '.join(ds[:10])}")
        return scr.fetch(f"sectors/{d}.json", ttl=3600)
    try:
        sn = await _srun(snap)
    except ValueError as e:
        if "sectors/dates.json" in str(e) or "스캔 결과 없음" in str(e):
            return {"market": m, "items": [], "note": "업종 저장분이 아직 없음 (매 거래일 스캔 때 쌓임). live=True로 실시간 등락은 볼 수 있음"}
        raise
    mk = sn["markets"].get(m) or {}
    rows = sorted(mk.get("sectors") or [], key=lambda r: (r.get(sort) is None, -(r.get(sort) or 0)))
    picks = {}
    for code, s_ in (sn.get("stocks") or {}).items():
        if s_.get("market") == m and s_.get("sector"):
            picks.setdefault(s_["sector"], []).append(f'{s_["name"]}({s_["tier"]})')
    for r in rows:
        if r["name"] in picks:
            r["scan_stocks"] = picks[r["name"]]
    return {"market": m, "date": sn["date"], "sort": sort, "index_returns": mk.get("index"), "basis": sn.get("basis"),
            "items": rows}


# ---------- 스크리너 결과 (Claude판 국장 스캔) ----------
async def _srun(fn, *a):
    try:
        return await anyio.to_thread.run_sync(lambda: fn(*a))
    except requests.RequestException as e:
        raise ValueError(f"스캔 결과를 읽지 못함: {type(e).__name__}") from None


def _budget(loss_budget: float, cost_pct: float) -> tuple[float, float]:
    lb = float(loss_budget or 0)
    if lb < 0:
        raise ValueError("loss_budget은 0 이상 (원)")
    cp = float(cost_pct)
    if not 0 <= cp <= 5:
        raise ValueError("cost_pct는 0~5 (%)")
    return lb, cp


async def _live_breakouts(rep_date: str) -> dict | None:
    """최신 스캔의 돌파 종목이 오늘(다음 거래일) 지금 가격으로 기준선 위인지. 장 마감 확정 전이면 '확정 아님'."""
    import datetime as dt
    now = dt.datetime.now(KST)
    if rep_date >= now.date().isoformat():
        return None                                     # 스캔 당일: 다음 종가는 내일
    rep = await _srun(scr.report, rep_date)
    todo = scr.pending_breakouts(rep)
    if not todo:
        return None
    cal = await kis_market_calendar()
    if not (cal.get("today") or {}).get("open"):
        return {"note": "오늘 휴장이라 다음 개장일 종가로 확인", "items": []}
    hm = now.strftime("%H:%M")
    if hm < "09:00":
        return {"note": "장 시작 전", "items": []}
    basis = "장중 · 확정 아님" if hm < "15:30" else "오늘 종가 · 저녁 스캔에서 확정"
    items = []
    for b in todo:
        try:
            px = await _run(lambda c=b["code"]: _cached(60, ("price", c), lambda: _client().price(c)))
            price = px.get("price")
        except Exception as e:  # noqa: BLE001
            items.append({**b, "error": f"{type(e).__name__}"[:80]})
            continue
        items.append({**b, "price": price, "gap_pct": round((price / b["level"] - 1) * 100, 2) if price else None,
                      "status": None if not price else ("기준선 아래" if price < b["level"] else "기준선 위")})
    return {"from_date": rep_date, "basis": basis, "time": hm,
            "rule": "실패 판정은 확정 종가로만. 장중 값은 미리 보기", "items": items}


@mcp.tool()
async def screener_today(date: str = "", tier: str = "picks", limit: int = 10, loss_budget: float = 0,
                         cost_pct: float = 0.20) -> dict:
    """Claude판 국장 스캔 결과 목록. tier: picks(오늘 픽) / watch(관심) / near(다음 순위). date 비우면 최신 (YYYY-MM-DD).
    종목별 점수·등급·진입 종류(돌파·눌림·대기, 관심엔 눌림 대기 = 손절폭만 8% 초과 → pullback_wait에 눌림 진입 구간)·기법·한 줄 근거·진입/손절/청산(10일선, 2R·3R은 참고)·하락장 경고·전날 대비 + 시장 국면.
    checks: 조건 통과·실패·모름 개수와 실패·모름 조건. breakout: 돌파 기준선. breakout_check: 직전 스캔 돌파 픽이
    다음 확정 종가에서 기준선을 지켰는지(실패/유지). breakout_live: 최신 스캔 돌파 픽의 오늘 가격 대비 기준선(확정 전 미리 보기).
    loss_budget(원)을 주면 픽마다 주수(sizing) = floor(손실 한도 / (|진입−손절| + 진입가×cost_pct%))."""
    lb, cp = _budget(loss_budget, cost_pct)
    out = await _srun(scr.today, date, tier, limit, lb, cp)
    if not date and tier in ("picks", "watch", "픽", "관심"):
        try:
            out["breakout_live"] = await _live_breakouts(out["date"])
        except Exception as e:  # noqa: BLE001
            out["breakout_live"] = {"error": f"{type(e).__name__}"[:80]}
    return out


@mcp.tool()
async def screener_stock(code: str, date: str = "", loss_budget: float = 0, cost_pct: float = 0.20) -> dict:
    """한 종목이 스캔에서 어디(픽·관심·다음 순위)에 있는지, 픽이면 전체 근거·조건 체크표(통과·실패·모름)·점수 구성,
    픽에서 빠졌으면 이유, 이어지는 추세(trend)·지난 픽(past: 픽 뒤 등락률, 손절 자리를 지키는지), 돌파 다음 날 종가 확인, 최근 10회 스캔 이력, 실제 승률 기록. '왜 빠졌어', '이 종목 스캔에 있어?' 질문용.
    loss_budget(원)을 주면 주수(sizing)도 계산."""
    lb, cp = _budget(loss_budget, cost_pct)
    return await _srun(scr.stock, _code(code), date, 10, lb, cp)


@mcp.tool()
async def screener_trends(date: str = "", limit: int = 20) -> dict:
    """이어지는 추세 목록(오늘 시작·진행·쉬는 중·끝남)과 지난 픽(past). '추세 이어지는 종목', '오늘 돌파 시작한 종목' 질문용.
    한 종목만 볼 때는 screener_stock 의 trend·past·started_today."""
    return await _srun(scr.trends, date, max(1, min(int(limit), 100)))


@mcp.tool()
async def screener_changes(date: str = "") -> dict:
    """직전 스캔 대비 바뀐 것: 신규·상향·하향·유지 종목과 픽에서 빠진 종목·이유."""
    return await _srun(scr.changes, date)


@mcp.tool()
async def screener_performance() -> dict:
    """실제 승률(픽·관심, 기법·진입 종류별), 진행 중·대기 중 기록, 최근 종료 기록, 세 판 비교."""
    return await _srun(scr.performance)


# ---------- 시장 브리핑 (여러 도구 한 번에) ----------
@mcp.tool()
async def market_brief() -> dict:
    """장 전·장 후 시장 점검 한 번에: 오늘 개장 여부·다음 개장일, 미국 지수·환율, 시장 국면(스캔),
    주도·약세 업종(1·3개월 강도, 지난주 대비 순위 급상승), 외국인·기관 순매수 상위 5(장중엔 실시간 가집계, 아니면 최근 저장분),
    최근 스캔의 오늘 돌파 종목·오늘 픽·눌림 대기(손절폭만 8% 초과라 관심에 둔 종목과 눌림 진입 구간). 한 항목이 실패해도 나머지는 준다(errors에 이유)."""
    from kis import brief
    out: dict = {"errors": {}}

    async def part(name, coro):
        try:
            out[name] = await coro
        except Exception as e:  # noqa: BLE001
            out["errors"][name] = f"{type(e).__name__}: {e}"[:200]

    async def calendar():
        c = await kis_market_calendar()
        return {"today": c["today"], "next_open": c["next_open"], "closed_days": c["closed_days"][:3]}

    async def us():
        g = await kis_global()
        return [{k: x.get(k) for k in ("name", "date", "close", "r1d", "r1w", "r1m", "vs_ma50_pct", "error")} for x in g["items"]]

    async def scan():
        rep = await _srun(scr.report, "")
        return {"date": rep["date"], "regime": brief.regime(rep), "breakouts": brief.breakouts(rep), "picks": brief.picks(rep),
                "pullback_waits": brief.pullback_waits(rep)}

    async def sectors():
        def snap():
            ds = scr.fetch("sectors/dates.json")
            return scr.fetch(f"sectors/{ds[0]}.json", ttl=3600)
        sn = await _srun(snap)
        return {"date": sn["date"], **brief.sectors(sn)}

    async def flows():
        res = {}
        for who in ("foreign", "inst"):
            for m in ("KOSPI", "KOSDAQ"):
                r = await kis_flow_rank(who=who, side="buy", market=m, limit=5)
                res[f"{who}_{m}"] = {"source": r.get("source") or r.get("note"),
                                     "items": [{k: x.get(k) for k in ("code", "name", "change_pct", "foreign_amt", "inst_amt")}
                                               for x in r.get("items", [])]}
        return {"unit": "백만원", **res}

    async with anyio.create_task_group() as tg:
        for name, coro in (("calendar", calendar()), ("us_fx", us()), ("scan", scan()), ("sectors", sectors()), ("flows", flows())):
            tg.start_soon(part, name, coro)
    if not out["errors"]:
        out.pop("errors")
    out["note"] = "스캔·업종은 최근 거래일 장 마감 기준. 스캔은 차트 검토 순서용 참고 자료, 매수 추천 아님."
    return out


# ---------- 디스코드 포럼 게시 ----------
@mcp.tool()
async def discord_post(code: str, name: str, content: str, image_id: str = "", svg: str = "",
                       author: str = "Claude", new_post: bool = False, details: str = "") -> dict:
    """분석 글을 디스코드 포럼 채널에 올린다. 사용자가 "올려"라고 했을 때만 부른다.
    종목마다 포럼 글 하나: 그 종목 글이 있으면 새 메시지로 달아 포럼 맨 위로 올리고, 없으면 '종목명 (코드)' 글을 새로 세운다.
    code: 국내 6자리(005930) 또는 미국 티커(AAPL). name: 종목명(글 제목에 씀).
    content: 본문 마크다운. 2000자가 넘으면 줄 단위로 나눠 이어 올린다.
    details: 선택. 요약과 그림 뒤에 같은 종목 글의 별도 메시지로 세부 매매 조건을 이어 붙인다.
    그림(가격 레벨 지도)은 둘 중 하나로 붙인다:
      image_id = discord_image_slot로 받은 칸에 PNG/JPG를 올린 뒤 그 id (가볍다. 셸에서 서버 주소로 나갈 수 있을 때)
      svg = 레벨 지도 SVG 원문. 서버가 PNG(2배)로 바꿔 붙인다 (셸에서 서버로 못 올릴 때)
    author: 디스코드에 보일 작성자 이름. new_post=True면 기존 글이 있어도 새 글을 세운다.
    반환: action(appended=기존 글에 달림 / created=새 글), thread_id, url, notes(설정 안내가 있으면 꼭 사용자에게 전달)."""
    c = code.strip().upper()
    if not (CODE.match(c) or SYMBOL.match(c)):
        raise ValueError("code는 국내 6자리(005930) 또는 미국 티커(AAPL)")
    name = re.sub(r"\s+", " ", name or "").strip()
    if not name or len(name) > 80:
        raise ValueError("name(종목명)은 1~80자")
    if image_id and svg:
        raise ValueError("그림은 image_id와 svg 중 하나만")
    author = re.sub(r"\s+", " ", author or "").strip()[:80] or "Claude"

    def go():
        image = dc.take_slot(image_id.strip()) if image_id.strip() else (dc.render_svg(svg) if svg.strip() else None)
        return dc.poster.post(c, name, content, image=image, author=author, new_post=new_post, details=details)

    try:
        return await anyio.to_thread.run_sync(go)
    except dc.DiscordError as e:
        raise ValueError(str(e)) from None


@mcp.tool()
async def discord_image_slot() -> dict:
    """discord_post에 붙일 그림(PNG/JPG, 8MB 이하)을 올릴 1회용 칸을 만든다. 10분 안에 한 번 쓴다.
    셸에서 upload 명령으로 그림을 올린 뒤 discord_post(image_id=...)로 게시한다."""
    base = (os.environ.get("PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "").rstrip("/")
    if not base:
        raise ValueError("서버 공개 주소(RENDER_EXTERNAL_URL)를 몰라요. svg로 넘겨 주세요")
    sid = dc.new_slot()
    url = f"{base}/discord/upload/{sid}"
    return {"image_id": sid, "upload_url": url, "expires_in_sec": dc.SLOT_TTL,
            "upload": f"curl -fsS --max-time 120 --data-binary @level_map.png {url}",
            "note": "서버가 잠들어 있으면 첫 요청이 수십 초 걸릴 수 있음. 셸에서 이 주소로 못 나가면 svg로 게시"}


# ---------- Claude 전용 Slack 봇 ----------
@mcp.tool()
async def slack_bot_health() -> dict:
    """Claude 전용 Slack 봇 토큰이 살아 있는지 auth.test로 확인한다.
    반환: ok, team, team_id, url, bot_id, user_id(봇 사용자), allowed_channels(올려도 되는 채널 id).
    토큰 값은 돌려주지 않는다."""
    try:
        return await anyio.to_thread.run_sync(sb.bot.health)
    except sb.SlackError as e:
        raise ValueError(str(e)) from None


@mcp.tool()
async def slack_bot_post(channel_id: str, text: str, idempotency_key: str, thread_ts: str = "",
                         reply_broadcast: bool = False) -> dict:
    """Claude 전용 Slack 봇 명의로 글을 올리거나 기존 스레드에 댓글을 단다 (chat.postMessage).
    허용 목록(CLAUDE_SLACK_ALLOWED_CHANNELS)에 있는 채널만 올린다.
    channel_id: 채널 id (예: C0CTZ9HNN75). text: 본문 (Slack mrkdwn).
    idempotency_key: 글마다 새로 만드는 고유 키 (영문·숫자·_ . : -, 1~128자). 같은 키로 다시 부르면
      보내지 않고 처음 결과를 duplicate=true로 돌려준다 (서버가 재시작하면 기억이 지워짐).
    thread_ts: 댓글을 달 스레드의 첫 글 ts (예: 1797727045.882209). 비우면 채널에 새 글.
    reply_broadcast: 스레드 댓글을 채널에도 함께 보일지 (기본 false).
    반환: ok, channel, ts, thread_ts, bot_id, permalink(메시지 링크), duplicate.
    실패하면 오류를 그대로 돌려준다. 그때 Slack 커넥터(사용자 계정)로 대신 보내지 말 것.
    '발송 여부 불확실' 오류면 스레드를 먼저 읽어 확인한 뒤, 안 올라갔을 때만 새 키로 다시 보낸다."""
    def go():
        return sb.bot.post(channel_id, text, thread_ts=thread_ts, reply_broadcast=reply_broadcast,
                           idempotency_key=idempotency_key)

    try:
        return await anyio.to_thread.run_sync(go)
    except sb.SlackError as e:
        raise ValueError(str(e)) from None


UPLOAD_PREFIX = "/discord/upload/"


async def _upload(scope, receive, send):
    if scope.get("method") not in ("POST", "PUT"):
        return await _plain(send, 405, b"use POST")
    sid = scope["path"][len(UPLOAD_PREFIX):].strip("/")
    body, more = bytearray(), True
    while more:
        msg = await receive()
        body += msg.get("body", b"")
        more = msg.get("more_body", False)
        if len(body) > dc.MAX_IMAGE:
            return await _plain(send, 413, b"too large (max 8MB)")
    res = dc.fill_slot(sid, bytes(body))
    status = {"ok": 200, "unknown": 404, "size": 413, "type": 415}[res]
    text = {"ok": b"ok", "unknown": b"not found", "size": b"too large or empty", "type": b"png/jpg/webp only"}[res]
    return await _plain(send, status, text)


# ---------- 지금까지의 시장 수급 (GET /market) ----------
# 알림 Worker 가 장중 3분마다 부른다. 사이트에 그대로 보이는 시장 합계뿐이라 비밀값 없이 열어 두고,
# 대신 평일 9:00~15:59 에만, 아무리 불러도 1분에 한 번만 한투에 묻는다. 실패도 1분 기억한다.
MARKET_GAP = 60.0
_market: list = [0.0, None]
_market_lock = threading.Lock()


def _market_now() -> bytes | None:
    n = datetime.now(KST)
    if n.weekday() > 4 or not 9 <= n.hour < 16:
        return None
    if not _market_lock.acquire(timeout=20):       # 앞 요청이 한투를 오래 기다리는 중
        return None
    try:
        if time.time() - _market[0] >= MARKET_GAP:
            try:
                val = json.dumps(marketnow.snap(_client()), ensure_ascii=False).encode()
            except Exception as e:  # noqa: BLE001
                print("[시장 수급] 못 받음", type(e).__name__, getattr(e, "msg_cd", ""), flush=True)
                val = None
            _market[:] = [time.time(), val]
        return _market[1]
    finally:
        _market_lock.release()


# ---------- 접속 비밀값 확인 ----------
class TokenGate:
    """/mcp/<token> 또는 Authorization: Bearer <token> 만 통과. 그 밖은 404. /healthz 와 /market 은 열어 둠."""

    def __init__(self, app, token: str):
        self.app, self.token = app, token.encode()
        self.safe = token.replace("+", "-").replace("/", "_").rstrip("=").encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        if path == "/healthz":
            return await _plain(send, 200, b"ok")
        if path == "/market" and scope.get("method") == "GET":
            body = await anyio.to_thread.run_sync(_market_now)
            return await _plain(send, 200 if body else 503, body or b"no data")
        if path.startswith(UPLOAD_PREFIX):   # 1회용 칸 id가 곧 비밀값 (10분, 한 번)
            return await _upload(scope, receive, send)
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
