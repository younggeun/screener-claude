"""오늘 봉이 정규장(15:30) 값인지 확인한다.

KRX 애프터마켓(2026-09-14 시작, 16:00~20:00) 뒤 한투 일봉의 오늘 종가 자리에 애프터마켓 가격이 온다
(2026-12-23 17:10 스캔: 2,313종목 중 1,629종목이 확정 종가와 다름, 핑거스토리 3,495 / 확정 3,260).
기다려도 그날 저녁에는 돌아오지 않아(2026-12-28 두 번 45분씩 기다리고 실패), 다르면 `regular.fix` 로 고친 뒤 다시 맞춰 본다.
"""
from __future__ import annotations

from datetime import datetime

from .day import KST

# 시간외에도 거의 매일 거래되는 종목들 (코스피 6 · 코스닥 4)
CODES = ("005930", "000660", "373220", "005380", "035420", "042700", "247540", "196170", "086520", "028300")
NEED = 5                # 이만큼은 비교돼야 확인된 것으로 본다


class NotFinal(RuntimeError):
    """오늘 종가가 15:30 종가와 다름 → 스캔하지 않고 예비 실행에 맡긴다."""


def _bars(client, code: str, day):
    """그날 15:30 까지의 분봉. 지난 날짜용 조회는 장이 끝난 직후엔 오늘 값을 안 줄 때가 있어(2026-12-29 15:40·15:50 저장 실패) 당일 분봉을 이어서 본다."""
    m = client.minute_day(code, day, pages=1)
    if (m.empty or m.index[-1].strftime("%H:%M") != "15:30") and day == datetime.now(KST).date():
        t = client.minute_today(code, until="153000", pages=1)
        m = real(t[t.index.date == day]) if len(t) else t
    return m


def real(m):
    """거래가 있는 봉만. 당일 분봉은 종가 단일가가 들어오기 전(2026-12-30 15:59 에도) 15:20 뒤를 15:19 가격·거래량 0 인 봉으로 채워 준다."""
    return m[m["volume"] > 0] if "volume" in m.columns else m


def against(client, day, closes: dict[str, float]) -> tuple[int, list[str]]:
    """closes 를 15:30 분봉과 비교: (비교한 종목 수, 다른 종목 설명들). 한 종목 조회 실패는 건너뛴다."""
    n, bad = 0, []
    for c in CODES:
        if c not in closes:
            continue
        try:
            m = _bars(client, c, day)
        except Exception as e:  # noqa: BLE001
            print(f"[종가 확인] {c} 분봉 조회 실패: {e}")
            continue
        if m.empty or m.index[-1].strftime("%H:%M") != "15:30":
            continue
        a, b = float(closes[c]), float(m["close"].iloc[-1])
        n += 1
        if a != b:
            bad.append(f"{c} {a:,.0f} / 15:30 {b:,.0f}")
    print(f"[종가 확인] {n}종목 비교 · 다름 {len(bad)}" + (f" ({', '.join(bad[:3])})" if bad else ""), flush=True)
    return n, bad


def compare(client, session) -> tuple[int, list[str]]:
    """한투 일봉의 오늘 종가를 15:30 분봉과 비교."""
    closes = {}
    for c in CODES:
        try:
            d = client.daily(c, 2)
        except Exception as e:  # noqa: BLE001
            print(f"[종가 확인] {c} 일봉 조회 실패: {e}")
            continue
        if not d.empty and d.index[-1].date() == session.date():
            closes[c] = float(d["close"].iloc[-1])
    return against(client, session.date(), closes)
