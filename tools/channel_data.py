"""장기 추세 채널 페이지(docs/channel/)용 데이터: 다섯 종목의 월봉·주봉 종가.

python -m tools.channel_data --out site   →  site/channel/data.json

출처마다 받아 보고, 빠진 달이 없고 마지막 봉이 최근인 것 중 가장 오래된 기록부터 있는 월봉을 고른다.
전체 채널은 첫 월봉부터 계산하므로, 아티팩트(트레이딩뷰)의 첫 달("start")보다 앞선 달은 잘라 같은 구간으로 맞춘다.
주봉은 정해 둔 순서대로 처음 되는 출처를 쓴다. 한 종목이 모든 출처에서 실패하면 이전 값을 그대로 둔다.
채널 계산은 하지 않는다. 페이지가 아티팩트와 같은 코드로 브라우저에서 계산한다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from pathlib import Path

import requests

KST = dt.timezone(dt.timedelta(hours=9))
UA = {"User-Agent": "Mozilla/5.0 (compatible; claude-screener/1.0)"}

# key: 페이지 버튼과 주소(#key)에 쓰는 이름
SYMBOLS = [
    {"key": "nasdaq", "tv": "NASDAQ:IXIC", "name": "나스닥 종합지수", "short": "나스닥",
     "yahoo": "^IXIC", "kis": ("index_us", "COMP"), "start": "1971-02"},
    {"key": "spy", "tv": "AMEX:SPY", "name": "SPY", "short": "SPY",
     "yahoo": "SPY", "kis": ("us", "SPY", "AMS"), "start": "1993-01"},
    {"key": "soxx", "tv": "NASDAQ:SOXX", "name": "SOXX", "short": "SOXX",
     "yahoo": "SOXX", "kis": ("us", "SOXX", "NAS"), "start": "2001-07"},
    {"key": "kospi", "tv": "KRX:KOSPI", "name": "코스피", "short": "코스피",
     "yahoo": "^KS11", "kis": ("index_kr", "0001"), "naver": "KOSPI", "start": "1980-01"},
    {"key": "kosdaq", "tv": "KRX:KOSDAQ", "name": "코스닥", "short": "코스닥",
     "yahoo": "^KQ11", "kis": ("index_kr", "1001"), "naver": "KOSDAQ", "start": "2004-02"},
]
WEEKS = 156


def _get(url: str, params: dict, tries: int = 3) -> requests.Response:
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=20)
            if r.status_code == 200:
                return r
            last = RuntimeError(f"HTTP {r.status_code}")
        except requests.RequestException as e:
            last = e
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"{url} 실패: {last}")


def _monthly(pairs) -> list[tuple[str, float]]:
    """(날짜, 종가) → 달마다 마지막 값 하나, 'YYYY-MM' 오름차순."""
    out: dict[str, tuple[dt.date, float]] = {}
    for d, c in pairs:
        if c is None or not c > 0:
            continue
        k = d.strftime("%Y-%m")
        if k not in out or d >= out[k][0]:
            out[k] = (d, float(c))
    return [(k, out[k][1]) for k in sorted(out)]


def _weekly(pairs) -> list[tuple[str, float]]:
    """(날짜, 종가) → 주마다 마지막 값 하나, 날짜는 그 주 월요일(트레이딩뷰 주봉과 같게)."""
    out: dict[dt.date, tuple[dt.date, float]] = {}
    for d, c in pairs:
        if c is None or not c > 0:
            continue
        mon = d - dt.timedelta(days=d.weekday())
        if mon not in out or d >= out[mon][0]:
            out[mon] = (d, float(c))
    return [(k.isoformat(), out[k][1]) for k in sorted(out)][-WEEKS:]


# ---------- 출처: 야후 ----------
def yahoo(sym: str, interval: str) -> list[tuple[dt.date, float]]:
    """일봉을 받아 월봉·주봉으로 묶는다 (야후 월봉은 오래된 구간에 빠진 달이 있다)."""
    first = 0 if interval == "1mo" else int(time.time()) - (WEEKS * 7 + 60) * 86400
    j, err = None, None
    for host in ("query1", "query2"):
        try:
            j = _get(f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}",
                     {"interval": "1d", "period1": first, "period2": int(time.time()) + 86400,
                      "includePrePost": "false"}).json()
            break
        except Exception as e:  # noqa: BLE001
            err = e
    if j is None:
        raise err
    res = j["chart"]["result"][0]
    ts, cl = res["timestamp"], res["indicators"]["quote"][0]["close"]
    off = res.get("meta", {}).get("gmtoffset", 0)
    return [(dt.datetime.fromtimestamp(t + off, dt.timezone.utc).date(), c) for t, c in zip(ts, cl)]


# ---------- 출처: 네이버 (국내 지수) ----------
def naver(sym: str, timeframe: str) -> list[tuple[dt.date, float]]:
    r = _get("https://fchart.stock.naver.com/sise.nhn",
             {"symbol": sym, "timeframe": timeframe, "count": 1200, "requestType": 0})
    import re
    rows = []
    for item in re.findall(r'data="([^"]+)"', r.text):
        p = item.split("|")
        rows.append((dt.datetime.strptime(p[0], "%Y%m%d").date(), float(p[4])))
    return rows


# ---------- 출처: 한투 ----------
def kis(spec: tuple, period: str) -> list[tuple[dt.date, float]]:
    from kis import client as kc
    c = kc.get_client()
    kind = spec[0]
    end = dt.datetime.now(KST).date()
    if kind == "index_kr":
        rows = c._paged("/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice", {
            "FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": spec[1], "FID_PERIOD_DIV_CODE": period},
            dt.date(1975, 1, 1) if period == "M" else end - dt.timedelta(days=WEEKS * 7 + 60), end,
            max_pages=40, page_size=50)
        return [(dt.datetime.strptime(b["stck_bsop_date"], "%Y%m%d").date(), kc._num(b.get("bstp_nmix_prpr")))
                for b in rows]
    if kind == "index_us":
        start = dt.date(1970, 1, 1) if period == "M" else end - dt.timedelta(days=WEEKS * 7 + 60)
        rows, cursor = [], end
        for _ in range(30):
            j, _ = c.get("/uapi/overseas-price/v1/quotations/inquire-daily-chartprice", {
                "FID_COND_MRKT_DIV_CODE": "N", "FID_INPUT_ISCD": spec[1], "FID_INPUT_DATE_1": start.strftime("%Y%m%d"),
                "FID_INPUT_DATE_2": cursor.strftime("%Y%m%d"), "FID_PERIOD_DIV_CODE": period})
            got = [b for b in (j.get("output2") or []) if b.get("stck_bsop_date")]
            if not got:
                break
            rows += got
            earliest = min(b["stck_bsop_date"] for b in got)
            nxt = dt.datetime.strptime(earliest, "%Y%m%d").date() - dt.timedelta(days=1)
            if earliest <= start.strftime("%Y%m%d") or nxt >= cursor:
                break
            cursor = nxt
        return [(dt.datetime.strptime(b["stck_bsop_date"], "%Y%m%d").date(), kc._num(b.get("ovrs_nmix_prpr")))
                for b in rows]
    if kind == "us":
        df = c.us_daily(spec[1], spec[2], count=1000 if period == "M" else WEEKS + 10, period=period)
        return [(d.date(), float(v)) for d, v in df["close"].items()]
    raise ValueError(kind)


def _span(a: str, b: str) -> int:
    ya, ma = map(int, a.split("-"))
    yb, mb = map(int, b.split("-"))
    return (yb - ya) * 12 + (mb - ma) + 1


def collect(s: dict, log: list[str]) -> dict | None:
    have_kis = bool(os.environ.get("KIS_APP_KEY") and os.environ.get("KIS_APP_SECRET"))
    today = dt.datetime.now(KST).date()
    fresh = (today - dt.timedelta(days=45)).strftime("%Y-%m")

    monthly_cands = []
    # 같은 시작이면 앞 순서: 국내는 KRX 종가인 한투 → 네이버 → 야후, 미국은 야후 → 한투
    if "naver" in s:
        tries = ([("kis", lambda: kis(s["kis"], "M"))] if have_kis else []) + [
            ("naver", lambda: naver(s["naver"], "month")), ("yahoo", lambda: yahoo(s["yahoo"], "1mo"))]
    else:
        tries = [("yahoo", lambda: yahoo(s["yahoo"], "1mo"))] + (
            [("kis", lambda: kis(s["kis"], "M"))] if have_kis else [])
    for name, fn in tries:
        try:
            m = [x for x in _monthly(fn()) if x[0] >= s["start"]]
            span = _span(m[0][0], m[-1][0]) if m else 0
            ok = len(m) > 24 and m[-1][0] >= fresh and len(m) >= 0.97 * span
            log.append(f"{s['key']} 월봉 {name}: {len(m)}개/{span}달 {m[0][0] if m else '-'}~{m[-1][0] if m else '-'}"
                       f"{'' if ok else ' (안 씀)'}")
            if ok:
                monthly_cands.append((name, m))
        except Exception as e:  # noqa: BLE001
            log.append(f"{s['key']} 월봉 {name} 실패: {str(e)[:160]}")
    if not monthly_cands:
        return None
    # 가장 오래된 기록부터 있는 것 (min은 같으면 앞 순서를 고른다)
    mname, monthly = min(monthly_cands, key=lambda x: x[1][0][0])
    if monthly[0][0] != s["start"]:
        log.append(f"{s['key']} 월봉 시작 {monthly[0][0]} (아티팩트는 {s['start']})")

    # 주봉: 국내는 KRX 종가인 한투 → 네이버 → 야후, 미국은 야후 → 한투
    wtries = []
    if "naver" in s:
        if have_kis:
            wtries.append(("kis", lambda: kis(s["kis"], "W")))
        wtries += [("naver", lambda: naver(s["naver"], "week")), ("yahoo", lambda: yahoo(s["yahoo"], "1wk"))]
    else:
        wtries.append(("yahoo", lambda: yahoo(s["yahoo"], "1wk")))
        if have_kis:
            wtries.append(("kis", lambda: kis(s["kis"], "W")))
    wname, weekly = None, None
    for name, fn in wtries:
        try:
            w = _weekly(fn())
            log.append(f"{s['key']} 주봉 {name}: {len(w)}개 {w[0][0] if w else '-'}~{w[-1][0] if w else '-'}")
            if len(w) >= 100 and w[-1][0] >= (today - dt.timedelta(days=21)).isoformat():
                wname, weekly = name, w
                break
        except Exception as e:  # noqa: BLE001
            log.append(f"{s['key']} 주봉 {name} 실패: {str(e)[:160]}")
    out = {"key": s["key"], "tv": s["tv"], "name": s["name"], "short": s["short"],
           "monthly": {"source": mname, "date": [k for k, _ in monthly], "close": [round(v, 4) for _, v in monthly]}}
    if weekly:
        out["weekly"] = {"source": wname, "date": [k for k, _ in weekly], "close": [round(v, 4) for _, v in weekly]}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    a = ap.parse_args()
    path = Path(a.out) / "channel" / "data.json"
    old = {}
    if path.exists():
        try:
            old = {x["key"]: x for x in json.loads(path.read_text())["symbols"]}
        except Exception:  # noqa: BLE001
            old = {}
    log: list[str] = []
    now = dt.datetime.now(KST).isoformat(timespec="minutes")
    syms, fresh_n = [], 0
    for s in SYMBOLS:
        got = collect(s, log)
        if got:
            got["updated"] = now
            fresh_n += 1
            if "weekly" not in got and s["key"] in old and "weekly" in old[s["key"]]:
                got["weekly"] = old[s["key"]]["weekly"]
                log.append(f"{s['key']} 주봉 실패 → 이전 값 유지")
            syms.append(got)
        elif s["key"] in old:
            syms.append(old[s["key"]])
            log.append(f"{s['key']} 모두 실패 → 이전 값 유지 ({old[s['key']].get('updated')})")
        else:
            log.append(f"{s['key']} 모두 실패, 이전 값도 없음")
    print("\n".join(log))
    if not syms:
        print("받은 종목이 없어 저장하지 않음")
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"generated": now, "symbols": syms}, ensure_ascii=False, separators=(",", ":")))
    print(f"저장: {path} ({fresh_n}/{len(SYMBOLS)} 새로 받음)")
    return 0 if fresh_n else 1


if __name__ == "__main__":
    raise SystemExit(main())
