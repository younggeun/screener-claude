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
    for c in []:                                          # 웹 화면은 읽을 도구(html5lib)가 없고 API 로 충분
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
    ds = pd.bdate_range("2016-01-04", "2026-12-01", periods=300).strftime("%Y%m%d")
    jobs = [(c, d) for c in ("000990", "138080", "033270") for d in ds]
    f = lambda q: data._get(API.format(q[0]), {"pageSize": 20, "bizdate": q[1]}).json()  # noqa: E731
    t0 = time.time()
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(f, jobs))
    n = [len(r) for r in res]
    print("FLOW| 속도:", len(jobs), "번", f"{time.time() - t0:.0f}초, 20줄 다 온 비율", round(sum(x == 20 for x in n) / len(n), 3), "빈 답", n.count(0))
    zero = sum(x["foreignerPureBuyQuant"] == "0" and x["organPureBuyQuant"] == "0" for r in res for x in r)
    print("FLOW| 외국인·기관 둘 다 0 인 줄", round(zero / sum(n), 4))
    r = data._get(API.format("000990"), {"pageSize": 60, "bizdate": "20201217"}).json()
    print("FLOW| 60줄 요청하면", len(r))

if __name__ == "__main__":
    main()
