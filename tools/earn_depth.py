"""네이버가 과거 분기 실적을 몇 년 전까지 주는지 확인 (연구용, 저장 안 함).  python -m tools.earn_depth"""
from __future__ import annotations

import json
import re

import requests

UA = {"User-Agent": "Mozilla/5.0"}
S = requests.Session()
S.headers.update(UA)
W = "https://navercomp.wisereport.co.kr"
CODES = ["005930", "000990", "138080"]


def show(name: str, fn) -> None:
    try:
        print("EARN|", name, str(fn())[:1500])
    except Exception as e:  # noqa: BLE001
        print("EARN|", name, "실패", repr(e)[:160])


def mobile(code, kind, q=""):
    r = S.get(f"https://m.stock.naver.com/api/stock/{code}/finance/{kind}{q}", timeout=15)
    if r.status_code != 200:
        return r.status_code
    f = r.json().get("financeInfo") or {}
    return [(t["key"], t.get("isConsensus")) for t in f.get("trTitleList", [])], [x["title"] for x in f.get("rowList", [])][:8]


def main_page(code):
    r = S.get(f"https://finance.naver.com/item/main.naver?code={code}", timeout=15)
    return r.status_code, sorted(set(re.findall(r"20\d\d\.\d\d", r.text)))


def wise(code, page, path, extra, ref_page):
    ref = f"{W}/v2/company/{ref_page}.aspx?cmp_cd={code}"
    t = S.get(ref, timeout=20).text
    enc = re.search(r"encparam\s*[:=]\s*'([^']+)'", t)
    i = re.search(r"\bid\s*[:=]\s*'([^']+)'", t)
    p = {"cmp_cd": code, **extra} | ({"encparam": enc[1]} if enc else {}) | ({"id": i[1]} if i else {})
    r = S.get(f"{W}/{path}", params=p, headers={"Referer": ref, "X-Requested-With": "XMLHttpRequest"}, timeout=20)
    b = r.text
    try:
        d = json.loads(b)
        rows = d.get("DATA") or []
        return r.status_code, "encparam", bool(enc), "기간", d.get("YYMM"), "항목", len(rows), json.dumps(rows[:1], ensure_ascii=False)[:500]
    except ValueError:
        return r.status_code, "encparam", bool(enc), "html", len(b), sorted(set(re.findall(r"20\d\d[/.]\d\d", b)))


def main() -> None:
    for c in CODES:
        show(f"{c} 모바일 분기", lambda: mobile(c, "quarter"))
        show(f"{c} 모바일 연간", lambda: mobile(c, "annual"))
        show(f"{c} PC 메인", lambda: main_page(c))
        for ft, fq in (("0", "Q"), ("4", "Q"), ("0", "Y")):
            show(f"{c} 기업현황 fin{ft} {fq}", lambda: wise(c, "", "v2/company/ajax/cF1001.aspx", {"fin_typ": ft, "freq_typ": fq}, "c1010001"))
        for frq in ("0", "1"):
            show(f"{c} 손익 frq{frq}", lambda: wise(c, "", "v2/company/cF3002.aspx", {"frq": frq, "rpt": "0", "finGubun": "MAIN", "frqTyp": frq, "cn": ""}, "c1030001"))
            show(f"{c} 지표 frq{frq}", lambda: wise(c, "", "v2/company/cF4002.aspx", {"frq": frq, "rpt": "1", "finGubun": "MAIN", "frqTyp": frq, "cn": ""}, "c1040001"))
    c = CODES[0]
    for q in ("?pageSize=20", "?count=20", "?bizdate=20230101", "?page=2"):
        show(f"{c} 모바일 분기 {q}", lambda: mobile(c, "quarter", q))


if __name__ == "__main__":
    main()
