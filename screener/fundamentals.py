"""오닐 CAN SLIM의 C·A(실적)와 I(기관·외국인 수급).

전 종목이 아니라 기술적 후보(하루 수십 개)에만 조회한다. 실패하면 '미확인'으로 두고
점수는 중립값을 준다 (확인 안 된 데이터를 채우지 않는다는 프로토콜 원칙).
출처: 네이버 모바일 증권 JSON API (finance/quarter·annual, trend).
"""
from __future__ import annotations

import requests

from .data import UA

API = "https://m.stock.naver.com/api/stock/{code}/{path}"
# 예전 finance.naver.com 종목 페이지는 Npay 증권 앱 화면으로 바뀌어 표가 없다 (2026-12 확인).
# 같은 네이버 모바일 JSON API를 쓴다: finance/quarter·annual(실적), trend(투자자별 매매).


def _json(code: str, path: str):
    r = requests.get(API.format(code=code, path=path), headers=UA, timeout=15)
    r.raise_for_status()
    return r.json()


def _num(x) -> float | None:
    try:
        return float(str(x).replace(",", "").replace("+", ""))
    except (TypeError, ValueError):
        return None


def _growth(new, old) -> float | None:
    if new is None or old is None or old <= 0:
        return None   # 적자→흑자 전환 등은 성장률로 표시하지 않음
    return round((new / old - 1) * 100, 1)


def _series(fin: dict, prefix: str) -> tuple[list[str], dict | None]:
    """발표치(컨센서스 제외) 기간 키 목록과 prefix로 시작하는 행의 {키: 값}."""
    info = fin.get("financeInfo") or {}
    keys = [t["key"] for t in info.get("trTitleList", []) if t.get("isConsensus") != "Y"]
    row = next((r for r in info.get("rowList", []) if str(r.get("title", "")).startswith(prefix)), None)
    vals = {k: _num(v.get("value")) for k, v in row["columns"].items()} if row else None
    return keys, vals


def parse_earnings(quarter: dict | None, annual: dict | None) -> dict:
    out = {"eps_q_yoy": None, "sales_q_yoy": None, "eps_a_yoy": None, "quarter": None}
    if quarter:
        keys, eps = _series(quarter, "EPS")
        _, sales = _series(quarter, "매출액")
        if len(keys) >= 5:
            last, ago = keys[-1], keys[-5]        # 같은 분기 전년 대비
            out["quarter"] = f"{last[:4]}.{last[4:]}"
            if eps:
                out["eps_q_yoy"] = _growth(eps.get(last), eps.get(ago))
            if sales:
                out["sales_q_yoy"] = _growth(sales.get(last), sales.get(ago))
    if annual:
        keys, eps = _series(annual, "EPS")
        if eps and len(keys) >= 2:
            out["eps_a_yoy"] = _growth(eps.get(keys[-1]), eps.get(keys[-2]))
    return out


def earnings(code: str) -> dict:
    """{'eps_q_yoy','sales_q_yoy','eps_a_yoy','quarter'} — 실적 발표치만, 추정치 제외."""
    try:
        q = _json(code, "finance/quarter")
    except Exception:  # noqa: BLE001
        q = None
    try:
        a = _json(code, "finance/annual")
    except Exception:  # noqa: BLE001
        a = None
    return parse_earnings(q, a)


def parse_trend(rows: list | None) -> dict:
    out = {"inst_20d": None, "foreign_20d": None}
    if not rows:
        return out
    org = [_num(r.get("organPureBuyQuant")) for r in rows[:20]]
    frn = [_num(r.get("foreignerPureBuyQuant")) for r in rows[:20]]
    if all(v is not None for v in org):
        out["inst_20d"] = sum(org)
    if all(v is not None for v in frn):
        out["foreign_20d"] = sum(frn)
    return out


def institutions(code: str) -> dict:
    """최근 20거래일 기관·외국인 순매매량 합 (주)."""
    try:
        return parse_trend(_json(code, "trend?pageSize=20"))
    except Exception:  # noqa: BLE001
        return {"inst_20d": None, "foreign_20d": None}
