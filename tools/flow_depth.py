"""네이버 과거 외국인·기관 수급이 어디까지 오는지 확인 (연구용, 저장 안 함, 한투 호출 없음).  python -m tools.flow_depth"""
from __future__ import annotations

import io
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from screener import data

CODES = ["005930", "000990", "006800", "033270", "138080", "257720", "177350", "064400"]
WEB = "https://finance.naver.com/item/frgn.naver"
API = "https://m.stock.naver.com/api/stock/{}/trend"


def web(code: str, page: int) -> tuple[pd.DataFrame, int]:
    t = data._get(WEB, {"code": code, "page": page}).content.decode("euc-kr", "replace")
    last = max([int(x) for x in re.findall(r"frgn\.naver\?code=\d+&(?:amp;)?page=(\d+)", t)] or [1])
    for d in pd.read_html(io.StringIO(t)):
        if d.shape[1] == 9:
            d.columns = ["date", "close", "diff", "chg", "volume", "inst", "frgn", "hold", "ratio"]
            return d[d["date"].astype(str).str.match(r"\d{4}\.\d\d\.\d\d")].reset_index(drop=True), last
    return pd.DataFrame(), last


def main() -> None:
    for c in CODES:
        try:
            t0 = time.time()
            a, last = web(c, 1)
            z, _ = web(c, last)
            print("FLOW|", c, "쪽수", last, "최근", a["date"].iloc[0], "가장 옛날", z["date"].iloc[-1], f"{time.time() - t0:.1f}초",
                  "| 최근 줄", a.iloc[0][["date", "volume", "inst", "frgn", "ratio"]].tolist(), "| 옛날 줄", z.iloc[-1][["date", "volume", "inst", "frgn", "ratio"]].tolist())
        except Exception as e:  # noqa: BLE001
            print("FLOW|", c, "웹 실패", repr(e)[:200])
    for c in ("005930", "000990", "138080"):
        for d in ("", "20261224", "20221031", "20201217", "20190429", "20160720", "20151221", "20100104"):
            try:
                r = data._get(API.format(c), {"pageSize": 20} | ({"bizdate": d} if d else {}), tries=1).json()
                r = r if isinstance(r, list) else r.get("list") or r
                print("FLOW|", c, "API", d or "최근", len(r), json.dumps(r[0], ensure_ascii=False)[:420] if r else "없음", "...", r[-1].get("bizdate") if r else "")
            except Exception as e:  # noqa: BLE001
                print("FLOW|", c, "API", d, "실패", repr(e)[:140])
    for page in (50, 100, 150, 200):                          # 옛날 쪽을 바로 열 수 있나 + 날짜가 빠지지 않나
        try:
            d, _ = web("000990", page)
            v = d[["inst", "frgn"]].astype(str)
            print("FLOW|", "000990 쪽", page, d["date"].iloc[0], "~", d["date"].iloc[-1], len(d), "줄, 0 또는 빈 줄", int((v.isin(["0", "0.0", "nan"])).all(axis=1).sum()))
        except Exception as e:  # noqa: BLE001
            print("FLOW| 쪽", page, repr(e)[:140])
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        ok = sum(len(x[0]) > 0 for x in ex.map(lambda p: web("005930", p), range(10, 58)))
    print("FLOW| 속도: 48쪽 중", ok, "성공", f"{time.time() - t0:.1f}초")


if __name__ == "__main__":
    main()
