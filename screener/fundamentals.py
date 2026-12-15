"""오닐 CAN SLIM의 C·A(실적)와 I(기관·외국인 수급).

전 종목이 아니라 기술적 후보(하루 수십 개)에만 조회한다. 실패하면 '미확인'으로 두고
점수는 중립값을 준다 (확인 안 된 데이터를 채우지 않는다는 프로토콜 원칙).
출처: 네이버 금융 종목 메인의 '기업실적분석' 표, 외국인·기관 매매 표. 첫 실행 때 표 구조를 검증할 것.
"""
from __future__ import annotations

import io
import re

import pandas as pd
import requests

from .data import UA

MAIN = "https://finance.naver.com/item/main.naver"
FRGN = "https://finance.naver.com/item/frgn.naver"


def _html(url: str, code: str) -> str:
    r = requests.get(url, params={"code": code}, headers=UA, timeout=15)
    r.raise_for_status()
    # 네이버는 페이지마다 utf-8 / euc-kr 이 섞여 있다. 헤더에 charset이 있으면 그대로 따른다.
    if "charset" not in r.headers.get("content-type", "").lower():
        r.encoding = "euc-kr"
    return r.text


def _num(x) -> float | None:
    try:
        return float(str(x).replace(",", ""))
    except ValueError:
        return None


def _growth(new, old) -> float | None:
    if new is None or old is None or old <= 0:
        return None   # 적자→흑자 전환 등은 성장률로 표시하지 않음
    return round((new / old - 1) * 100, 1)


def earnings(code: str) -> dict:
    """{'eps_q_yoy','sales_q_yoy','eps_a_yoy','quarter'} — 실적 발표치만, 추정치(E) 제외."""
    out = {"eps_q_yoy": None, "sales_q_yoy": None, "eps_a_yoy": None, "quarter": None}
    try:
        tables = pd.read_html(io.StringIO(_html(MAIN, code)), match="매출액", flavor="lxml")
    except Exception:  # noqa: BLE001
        return out
    for t in tables:
        if not isinstance(t.columns, pd.MultiIndex):
            continue
        tops = [str(c[0]) for c in t.columns]
        if not any("연간" in x for x in tops):
            continue
        label = t.iloc[:, 0].astype(str)

        def row(prefix):
            m = label.str.startswith(prefix)
            return t[m].iloc[0] if m.any() else None

        sales, eps = row("매출액"), row("EPS")
        cols = list(t.columns)
        ann = [c for c in cols[1:] if "연간" in str(c[0]) and "(E)" not in str(c[1])]
        qtr = [c for c in cols[1:] if "분기" in str(c[0]) and "(E)" not in str(c[1])]
        if eps is not None and len(ann) >= 2:
            out["eps_a_yoy"] = _growth(_num(eps[ann[-1]]), _num(eps[ann[-2]]))
        if len(qtr) >= 5:
            last, ago = qtr[-1], qtr[-5]           # 같은 분기 전년 대비
            out["quarter"] = re.sub(r"\s.*", "", str(last[1]))
            if eps is not None:
                out["eps_q_yoy"] = _growth(_num(eps[last]), _num(eps[ago]))
            if sales is not None:
                out["sales_q_yoy"] = _growth(_num(sales[last]), _num(sales[ago]))
        break
    return out


def institutions(code: str) -> dict:
    """최근 20거래일 기관·외국인 순매매량 합 (주). 네이버 표 1쪽 = 약 20거래일."""
    out = {"inst_20d": None, "foreign_20d": None}
    try:
        tables = pd.read_html(io.StringIO(_html(FRGN, code)), match="기관", flavor="lxml")
    except Exception:  # noqa: BLE001
        return out
    for t in tables:
        flat = [" ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in t.columns]
        ii = next((i for i, c in enumerate(flat) if "기관" in c), None)
        fi = next((i for i, c in enumerate(flat) if "외국인" in c and "순매매" in c), None)
        if ii is None or fi is None:
            continue
        body = t.dropna(how="all")
        out["inst_20d"] = float(pd.to_numeric(body.iloc[:, ii].astype(str).str.replace(",", ""), errors="coerce").sum())
        out["foreign_20d"] = float(pd.to_numeric(body.iloc[:, fi].astype(str).str.replace(",", ""), errors="coerce").sum())
        break
    return out
