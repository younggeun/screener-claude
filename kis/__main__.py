"""한투 조회 CLI (조회 전용).

  python -m kis price 005930
  python -m kis daily 005930 --count 300 [--period W] [--raw]   # --raw: 수정주가 아님
  python -m kis index KOSDAQ --count 120
  python -m kis investor 005930
  python -m kis minute 005930 [--day 2026-12-15]
  python -m kis us-price AAPL [--exchange NAS]
  python -m kis us-daily NVDA --count 200
  python -m kis selftest            # 엔드포인트마다 1회 호출해 되는지 표로 출력 (키·토큰 출력 없음)
출력: 표는 CSV, 현재가는 JSON. --tail N 으로 마지막 N줄만.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time

from .client import KisClient, KisError


def _print_df(df, tail: int | None) -> None:
    (df.tail(tail) if tail else df).to_csv(sys.stdout, float_format="%.4g")


def selftest(c: KisClient) -> int:
    yday = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date() - dt.timedelta(days=1)
    while yday.weekday() >= 5:
        yday -= dt.timedelta(days=1)
    tests = [
        ("국내 현재가", lambda: c.price("005930")),
        ("국내 일봉 300(페이지 이어받기)", lambda: c.daily("005930", 300)),
        ("국내 주봉", lambda: c.daily("005930", 60, period="W")),
        ("국내 월봉", lambda: c.daily("005930", 24, period="M")),
        ("지수 KOSPI 일봉", lambda: c.index_daily("KOSPI", 120)),
        ("지수 KOSDAQ 일봉", lambda: c.index_daily("KOSDAQ", 120)),
        ("투자자 수급", lambda: c.investor("005930")),
        ("당일 분봉", lambda: c.minute_today("005930", pages=2)),
        (f"과거 분봉 {yday}", lambda: c.minute_day("005930", yday, pages=1)),
        ("미국 현재가 AAPL", lambda: c.us_price("AAPL", "NAS")),
        ("미국 일봉 NVDA 200", lambda: c.us_daily("NVDA", "NAS", 200)),
    ]
    fails = 0
    print("item,ok,rows,first,last,sec,error")
    for name, fn in tests:
        t0 = time.monotonic()
        try:
            r = fn()
            sec = f"{time.monotonic() - t0:.2f}"
            if isinstance(r, dict):
                filled = sum(v is not None for v in r.values())
                print(f"{name},True,{filled}/{len(r)} fields,,price={r.get('price')},{sec},")
            else:
                first = r.index[0].strftime("%Y-%m-%d %H:%M") if len(r) else ""
                last = r.index[-1].strftime("%Y-%m-%d %H:%M") if len(r) else ""
                print(f"{name},{len(r) > 0},{len(r)},{first},{last},{sec},")
                fails += len(r) == 0
        except KisError as e:
            fails += 1
            print(f"{name},False,,,,{time.monotonic() - t0:.2f},{e.msg_cd} {e.msg1}".replace("\n", " "))
    print(f"# calls={c.calls} env={c.env}")
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m kis", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("price"); p.add_argument("code")
    p = sub.add_parser("daily"); p.add_argument("code"); p.add_argument("--count", type=int, default=300)
    p.add_argument("--period", default="D", choices="DWM"); p.add_argument("--raw", action="store_true")
    p = sub.add_parser("index"); p.add_argument("index"); p.add_argument("--count", type=int, default=300)
    p.add_argument("--period", default="D", choices="DWM")
    p = sub.add_parser("investor"); p.add_argument("code")
    p = sub.add_parser("minute"); p.add_argument("code"); p.add_argument("--day")
    p = sub.add_parser("us-price"); p.add_argument("symbol"); p.add_argument("--exchange", default="NAS")
    p = sub.add_parser("us-daily"); p.add_argument("symbol"); p.add_argument("--exchange", default="NAS")
    p.add_argument("--count", type=int, default=300); p.add_argument("--period", default="D", choices="DWM")
    sub.add_parser("selftest")
    sub.add_parser("rawkeys")  # 새 엔드포인트 응답 필드 확인용 (시세 숫자만, 비밀값 없음)
    for s in sub.choices.values():
        s.add_argument("--tail", type=int)
    a = ap.parse_args(argv)

    try:
        c = KisClient()
        if a.cmd == "selftest":
            return selftest(c)
        if a.cmd == "rawkeys":
            today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
            d1, d0 = today.strftime("%Y%m%d"), (today - dt.timedelta(days=40)).strftime("%Y%m%d")
            P = "/uapi/domestic-stock/v1"
            cases = [
                ("fin_ratio_q", P + "/finance/financial-ratio", {"FID_DIV_CLS_CODE": "1", "fid_cond_mrkt_div_code": "J", "fid_input_iscd": "005930"}),
                ("income_q", P + "/finance/income-statement", {"FID_DIV_CLS_CODE": "1", "fid_cond_mrkt_div_code": "J", "fid_input_iscd": "005930"}),
                ("estimate", P + "/quotations/estimate-perform", {"SHT_CD": "005930"}),
                ("opinion", P + "/quotations/invest-opinion", {"FID_COND_MRKT_DIV_CODE": "J", "FID_COND_SCR_DIV_CODE": "16633",
                                                               "FID_INPUT_ISCD": "005930", "FID_INPUT_DATE_1": d0, "FID_INPUT_DATE_2": d1}),
                ("news", P + "/quotations/news-title", {"FID_NEWS_OFER_ENTP_CODE": "", "FID_COND_MRKT_CLS_CODE": "", "FID_INPUT_ISCD": "005930",
                                                        "FID_TITL_CNTT": "", "FID_INPUT_DATE_1": "", "FID_INPUT_HOUR_1": "",
                                                        "FID_RANK_SORT_CLS_CODE": "", "FID_INPUT_SRNO": ""}),
                ("holiday", P + "/quotations/chk-holiday", {"BASS_DT": d1, "CTX_AREA_NK": "", "CTX_AREA_FK": ""}),
                ("index_price", P + "/quotations/inquire-index-price", {"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": "0001"}),
                ("sector_kospi", P + "/quotations/inquire-index-category-price", {"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": "0001",
                    "FID_COND_SCR_DIV_CODE": "20214", "FID_MRKT_CLS_CODE": "K", "FID_BLNG_CLS_CODE": "0"}),
                ("sector_kosdaq", P + "/quotations/inquire-index-category-price", {"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": "1001",
                    "FID_COND_SCR_DIV_CODE": "20214", "FID_MRKT_CLS_CODE": "Q", "FID_BLNG_CLS_CODE": "0"}),
            ]
            for code, mk in (("SPX", "N"), ("COMP", "N"), (".DJI", "N"), ("NDX", "N"), ("FX@KRW", "X")):
                cases.append((f"ovs_{code}", "/uapi/overseas-price/v1/quotations/inquire-daily-chartprice", {
                    "FID_COND_MRKT_DIV_CODE": mk, "FID_INPUT_ISCD": code, "FID_INPUT_DATE_1": d0, "FID_INPUT_DATE_2": d1,
                    "FID_PERIOD_DIV_CODE": "D"}))
            for name, path, params in cases:
                try:
                    j, _ = c.get(path, params)
                    for k in ("output", "output1", "output2"):
                        v = j.get(k)
                        if v is None:
                            continue
                        rows = v if isinstance(v, list) else [v]
                        print(f"## {name} {k} rows={len(rows)}")
                        for r in rows[:2]:
                            print(json.dumps(r, ensure_ascii=False)[:1500])
                except KisError as e:
                    print(f"## {name} ERROR {e.http} {e.msg_cd} {e.msg1}")
            return 0
        if a.cmd == "price":
            print(json.dumps(c.price(a.code), ensure_ascii=False))
        elif a.cmd == "us-price":
            print(json.dumps(c.us_price(a.symbol, a.exchange), ensure_ascii=False))
        elif a.cmd == "daily":
            _print_df(c.daily(a.code, a.count, a.period, adjusted=not a.raw), a.tail)
        elif a.cmd == "index":
            _print_df(c.index_daily(a.index, a.count, a.period), a.tail)
        elif a.cmd == "investor":
            _print_df(c.investor(a.code), a.tail)
        elif a.cmd == "minute":
            df = c.minute_day(a.code, dt.date.fromisoformat(a.day)) if a.day else c.minute_today(a.code)
            _print_df(df, a.tail)
        elif a.cmd == "us-daily":
            _print_df(c.us_daily(a.symbol, a.exchange, a.count, a.period), a.tail)
    except KisError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
