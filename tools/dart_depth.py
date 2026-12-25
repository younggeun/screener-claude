"""DART 분기 실적이 시험에 쓸 만한지 확인 (연구용, 저장 안 함).  python -m tools.dart_depth

키는 환경변수 DART_API_KEY 로만. 주소에 키가 들어가므로 예외 내용은 찍지 않고 종류만 찍는다.
"""
from __future__ import annotations

import io
import os
import random
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree

import numpy as np
import pandas as pd
import requests

BASE = "https://opendart.fss.or.kr/api/"
REP = {"1Q": "11013", "2Q": "11012", "3Q": "11014", "4Q": "11011"}
END = {"1Q": "03-31", "2Q": "06-30", "3Q": "09-30", "4Q": "12-31"}


def call(path: str, **p) -> requests.Response | None:
    try:
        return requests.get(BASE + path, params={"crtfc_key": os.environ["DART_API_KEY"].strip(), **p}, timeout=60)
    except requests.RequestException as e:
        print("DART| 연결 실패", type(e).__name__)
        return None


def corp_map() -> dict[str, str]:
    r = call("corpCode.xml")
    if r is None or r.content[:2] != b"PK":
        t = "" if r is None else r.content[:300].decode("utf-8", "replace")
        s = t.split("<status>")[-1][:3] if "<status>" in t else "?"
        raise SystemExit(f"DART| 회사 목록 실패 상태 {s} (010 등록 안 된 키, 011 쓸 수 없는 키, 020 한도 초과)")
    root = ElementTree.fromstring(zipfile.ZipFile(io.BytesIO(r.content)).read("CORPCODE.xml"))
    return {x.findtext("stock_code").strip(): x.findtext("corp_code") for x in root.iter("list") if (x.findtext("stock_code") or "").strip()}


def multi(corps: list[str], year: int, q: str) -> tuple[str, pd.DataFrame]:
    r = call("fnlttMultiAcnt.json", corp_code=",".join(corps), bsns_year=str(year), reprt_code=REP[q])
    if r is None:
        return "연결", pd.DataFrame()
    try:
        d = r.json()
    except ValueError:
        return f"http{r.status_code}", pd.DataFrame()
    return d.get("status", "?"), pd.DataFrame(d.get("list") or [])


def main() -> None:
    from screener import data
    cm = corp_map()
    uni = data.universe()
    codes = [c for c in uni["code"] if c in cm]
    print(f"DART| 회사 목록 {len(cm)}, 우리 종목 {len(uni)} 중 찾은 것 {len(codes)}")
    pick = random.Random(1).sample(codes, 100)
    corps = [cm[c] for c in pick]
    jobs = [(y, q) for y, q in ((2014, "4Q"), (2015, "1Q"), (2015, "2Q"), (2015, "3Q"), (2015, "4Q"), (2016, "1Q"), (2018, "3Q"), (2020, "2Q"), (2022, "3Q"),
                                (2024, "1Q"), (2025, "4Q"), (2026, "3Q"))]
    t = time.time()
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(lambda j: multi(corps, *j), jobs))
    print(f"DART| 요청 {len(jobs)}번 {time.time() - t:.0f}초 (한 번에 100회사)")
    for (y, q), (st, d) in zip(jobs, res):
        if d.empty:
            print(f"DART| {y} {q} 상태 {st} 줄 0")
            continue
        got = d["stock_code"].nunique()
        inc = d[d["account_nm"].str.contains("순이익", na=False)]
        one = d.drop_duplicates("stock_code")
        lag = (pd.to_datetime(one["rcept_no"].str[:8]) - pd.Timestamp(f"{y}-{END[q]}")).dt.days
        print(f"DART| {y} {q} 상태 {st} 회사 {got} 순이익 있는 회사 {inc['stock_code'].nunique()} 접수까지 날 {np.percentile(lag, [5, 50, 90, 100]).round().tolist()} "
              f"100일 넘은 비율 {(lag > 100).mean():.2f} 구분 {dict(Counter(d['fs_div']))}")
    print("DART| 항목", sorted(set(res[-1][1].get("account_nm", []))), "칸", list(res[-1][1].columns))
    for c in ("005930", "000990", "138080"):
        for y, q in ((2025, "3Q"), (2025, "4Q"), (2026, "2Q"), (2026, "3Q")):
            st, d = multi([cm[c]], y, q)
            if d.empty:
                print("DART|", c, y, q, "상태", st)
                continue
            for _, r in d[(d["fs_div"] == "CFS") & d["account_nm"].isin(["매출액", "영업이익"])].iterrows():
                print("DART|", c, y, q, r["account_nm"], "당기", r.get("thstrm_amount"), "누적", r.get("thstrm_add_amount"), "전기", r.get("frmtrm_amount"),
                      "전기누적", r.get("frmtrm_add_amount"), "접수", r["rcept_no"][:8])
        r = requests.get(f"https://m.stock.naver.com/api/stock/{c}/finance/quarter", headers={"User-Agent": "Mozilla/5.0"}, timeout=15).json()["financeInfo"]
        for x in r["rowList"][:2]:
            print("DART| 네이버", c, x["title"], {k: v["value"] for k, v in x["columns"].items()})


if __name__ == "__main__":
    main()
