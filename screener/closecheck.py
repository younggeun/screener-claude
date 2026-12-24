"""스캔 전에 '오늘 종가'가 KRX 확정 종가(15:30)인지 확인한다.

장 마감 뒤 시간외 거래 동안(~18:00) 한투 일봉의 오늘 종가 자리에 시간외 가격이 온다
(2026-12-23 17:10 스캔: 2,313종목 중 1,629종목이 확정 종가와 다름, 핑거스토리 3,495 / 확정 3,260).
그래서 거래가 많은 종목 몇 개를 15:30 분봉과 맞춰 보고, 다르면 기다렸다가 다시 본다.
"""
from __future__ import annotations

import time

# 시간외에도 거의 매일 거래되는 종목들 (코스피 6 · 코스닥 4)
CODES = ("005930", "000660", "373220", "005380", "035420", "042700", "247540", "196170", "086520", "028300")
NEED = 5                # 이만큼은 비교돼야 확인된 것으로 본다
EVERY, LIMIT = 300, 45 * 60


class NotFinal(RuntimeError):
    """기다려도 오늘 종가가 확정 종가로 바뀌지 않음 → 스캔하지 않고 예비 실행에 맡긴다."""


def compare(client, session) -> tuple[int, list[str]]:
    """(비교한 종목 수, 다른 종목 설명들). 한 종목 조회 실패는 건너뛴다."""
    n, bad = 0, []
    for c in CODES:
        try:
            d = client.daily(c, 2)
            m = client.minute_day(c, session.date(), pages=1)
            if d.empty or d.index[-1].date() != session.date() or m.empty or m.index[-1].strftime("%H:%M") != "15:30":
                continue
            a, b = float(d["close"].iloc[-1]), float(m["close"].iloc[-1])
        except Exception as e:  # noqa: BLE001
            print(f"[종가 확인] {c} 조회 실패: {e}")
            continue
        n += 1
        if a != b:
            bad.append(f"{c} 일봉 {a:,.0f} / 15:30 {b:,.0f}")
    return n, bad


def wait_final(client, session, sleep=time.sleep, limit: int = LIMIT) -> dict:
    """확정 종가가 될 때까지 기다린다. 비교할 자료가 모자라면 확인 못 함으로 적고 진행한다."""
    waited = 0
    while True:
        n, bad = compare(client, session)
        print(f"[종가 확인] {n}종목 비교 · 다름 {len(bad)}" + (f" ({', '.join(bad[:3])})" if bad else ""), flush=True)
        if not bad:
            return {"ok": n >= NEED, "n": n, "waited_min": waited // 60}
        if waited >= limit:
            raise NotFinal(f"{waited // 60}분 기다려도 오늘 종가가 15:30 종가와 달라요: {', '.join(bad[:3])}")
        sleep(EVERY)
        waited += EVERY
