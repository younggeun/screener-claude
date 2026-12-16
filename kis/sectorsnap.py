"""장 마감 후 업종 지수 순위를 날짜별 JSON으로 저장 (사이트 '업종' 탭, MCP kis_sectors).

  python -m kis.sectorsnap --out site   → site/sectors/YYYY-MM-DD.json, site/sectors/dates.json
업종마다 1일·1주·1개월·3개월 수익률, 50일선 대비, 시장 지수 대비 초과수익을 계산하고
그날 스캔의 픽·관심 종목이 어느 업종인지 붙인다. 오늘 스캔이 있을 때만 저장.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from .client import KST, KisClient, KisError

MARKET_INDEX = {"KOSPI": "KOSPI", "KOSDAQ": "KOSDAQ"}
# 업종이 아닌 지수(규모별·KRX·코스피200 계열 등)는 뺀다
SIZE_WORDS = ("대형", "중형", "소형", "종합", "KRX", "코스피", "코스닥", "KOSPI", "KOSDAQ", "150", "200", "100", "50", "우량", "벤처", "기술성장", "글로벌")


def is_industry(code: str, name: str, market: str) -> bool:
    if not code or not re.fullmatch(r"\d{4}", code):
        return False
    n = int(code)
    in_range = (5 <= n < 1000) if market == "KOSPI" else (1005 <= n < 2000)
    return in_range and not any(w in (name or "") for w in SIZE_WORDS)


def ret(c: pd.Series, n: int):
    return round((c.iloc[-1] / c.iloc[-n - 1] - 1) * 100, 2) if len(c) > n else None


def sector_rows(c: KisClient, market: str) -> dict:
    quotes = [q for q in c.sector_quotes(market) if is_industry(q["code"], q["name"], market)]
    idx = c.index_daily(MARKET_INDEX[market], 130)["close"]
    base = {k: ret(idx, n) for k, n in (("r1d", 1), ("r1w", 5), ("r1m", 21), ("r3m", 63))}

    def one(q):
        try:
            cl = c.index_daily(q["code"], 130)["close"]
        except KisError:
            return None
        if len(cl) < 22:
            return None
        r = {k: ret(cl, n) for k, n in (("r1d", 1), ("r1w", 5), ("r1m", 21), ("r3m", 63))}
        ma50 = cl.rolling(50).mean().iloc[-1] if len(cl) >= 50 else None
        return {**q, "close": round(float(cl.iloc[-1]), 2), **r,
                "ma50_pct": round((cl.iloc[-1] / ma50 - 1) * 100, 2) if ma50 else None,
                "rel1m": round(r["r1m"] - base["r1m"], 2) if r["r1m"] is not None and base["r1m"] is not None else None,
                "rel3m": round(r["r3m"] - base["r3m"], 2) if r["r3m"] is not None and base["r3m"] is not None else None}

    with ThreadPoolExecutor(4) as ex:
        rows = [x for x in ex.map(one, quotes) if x]
    rows.sort(key=lambda x: (x["r1m"] is None, -(x["r1m"] or 0)))
    return {"index": base, "sectors": rows}


def stock_sectors(c: KisClient, site: Path, date: str) -> dict:
    try:
        rep = json.loads((site / "reports" / f"{date}.json").read_text())
    except (OSError, ValueError):
        return {}
    codes = {p["code"]: (p.get("name"), t) for t in ("picks", "watch") for p in rep.get(t) or []}
    out = {}
    for i, p in enumerate(rep.get("picks") or []):
        codes[p["code"]] = (p.get("name"), f"픽 {i + 1}위")
    for code, (name, tier) in codes.items():
        try:
            pr = c.price(code)
        except KisError:
            continue
        out[code] = {"name": name, "tier": "관심" if tier == "watch" else tier, "sector": pr.get("sector"),
                     "market": "KOSDAQ" if "KOSDAQ" in (pr.get("market") or "").upper() or (pr.get("market") or "").startswith("KSQ") else "KOSPI"}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry", action="store_true", help="저장하지 않고 업종 이름만 출력")
    a = ap.parse_args(argv)
    out = Path(a.out)
    today = dt.datetime.now(KST).date().isoformat()
    try:
        latest = json.loads((out / "dates.json").read_text())[0]
    except (OSError, ValueError, IndexError):
        latest = None
    if latest != today and not (a.force or a.dry):
        print(f"[sectorsnap] 오늘({today}) 스캔 없음 (최신 {latest}) → 건너뜀")
        return 0
    try:
        c = KisClient()
    except KisError as e:
        print(f"[sectorsnap] 키 없음 → 건너뜀 ({e.msg_cd})")
        return 0
    if a.dry:
        for blng in ("0", "1", "2", "3"):
            try:
                j, h = c.get("/uapi/domestic-stock/v1/quotations/inquire-index-category-price", {
                    "FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": "1001", "FID_COND_SCR_DIV_CODE": "20214",
                    "FID_MRKT_CLS_CODE": "Q", "FID_BLNG_CLS_CODE": blng})
                rows = j.get("output2") or []
                print(f"## KOSDAQ blng={blng} rows={len(rows)} tr_cont={h.get('tr_cont')!r}: " +
                      ", ".join(f"{r['bstp_cls_code']}:{r['hts_kor_isnm']}" for r in rows[:45]))
            except KisError as e:
                print(f"## KOSDAQ blng={blng} ERROR {e.msg_cd} {e.msg1}")
        for code in ("1012", "1015", "1024", "1026", "1006"):
            try:
                df = c.index_daily(code, 30)
                print(f"## index_daily {code} rows={len(df)} last={df.index[-1] if len(df) else None}")
            except KisError as e:
                print(f"## index_daily {code} ERROR {e.msg_cd} {e.msg1}")
        for m in ("KOSPI", "KOSDAQ"):
            qs = c.sector_quotes(m)
            keep = [q["name"] for q in qs if is_industry(q["code"], q["name"], m)]
            drop = [f'{q["code"]}:{q["name"]}' for q in qs if not is_industry(q["code"], q["name"], m)]
            print(f"## {m} keep {len(keep)}: {', '.join(keep)}")
            print(f"## {m} drop {len(drop)}: {', '.join(drop)}")
        return 0
    markets, errors = {}, {}
    for m in ("KOSPI", "KOSDAQ"):
        try:
            markets[m] = sector_rows(c, m)
        except KisError as e:
            errors[m] = f"{e.msg_cd} {e.msg1}"
    if not markets:
        print(f"[sectorsnap] 업종을 못 받음 → 저장 안 함 {errors}")
        return 0
    snap = {"date": today, "captured_at": dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
            "basis": "업종 지수 종가 기준, 수익률 %, 초과수익 = 업종 − 시장 지수 (%p)",
            "markets": markets, "stocks": stock_sectors(c, out, today), "errors": errors}
    d = out / "sectors"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{today}.json").write_text(json.dumps(snap, ensure_ascii=False))
    try:
        ds = json.loads((d / "dates.json").read_text())
    except (OSError, ValueError):
        ds = []
    (d / "dates.json").write_text(json.dumps(sorted(set(ds) | {today}, reverse=True)))
    print(f"[sectorsnap] {today} 저장: " + ", ".join(f"{m} {len(v['sectors'])}업종" for m, v in markets.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
