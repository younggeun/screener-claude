"""지금까지의 시장 수급 한 장: 코스피·코스닥 현물과 선물의 외국인·기관·개인 순매수(억원)와 지수. 한투를 7번 부른다.

한투는 '지금까지 합계'만 주므로 그래프는 cloudflare/alert 의 src/market.js 가 3분마다 받아 모아서 만든다. 고르는 데는 안 쓴다.
쉬는 날에도 마지막 장날 값이 그대로 오므로, 지수 분봉의 날짜를 day 로 함께 준다 (오늘이 아니면 받는 쪽이 버린다).
"""
from __future__ import annotations

WHO = ("frgn", "orgn", "prsn")          # 외국인 · 기관 · 개인 순서
MARKETS = {
    "KOSPI": (("KSP", "0001"), (("코스피200 선물", "K2I", "F001"), ("주식선물 전체", "999", "S001"))),
    "KOSDAQ": (("KSQ", "1001"), (("코스닥150 선물", "KQI", "F002"),)),
}


def _eok(row: dict) -> list[int]:
    return [round(float(row[f"{w}_ntby_tr_pbmn"]) / 100) for w in WHO]     # 백만원 → 억원


def snap(c) -> dict:
    """{day, m: {KOSPI: {ix, pre, spot: [외국인, 기관, 개인], fut: [[이름, [..] 또는 None]]}}}. 현물·지수를 못 받으면 예외, 선물만 못 받으면 None."""
    out, days = {}, set()
    for m, (spot, futs) in MARKETS.items():
        ix = c.index_now(m)
        days.add(ix["day"])
        fut = []
        for name, *code in futs:
            try:
                fut.append([name, _eok(c.market_investor_now(*code))])
            except Exception:  # noqa: BLE001  선물은 덤이라 없어도 현물은 남긴다
                fut.append([name, None])
        out[m] = {"ix": ix["close"], "pre": ix["prev_close"], "spot": _eok(c.market_investor_now(*spot)), "fut": fut}
    return {"day": min(days), "m": out}
