"""오늘 봉을 정규장(09:00~15:30) 값으로 맞춘다.

KRX 애프터마켓(2026-09-14 시작, 16:00~20:00) 거래가 한투 일봉·현재가·묶음 시세의 오늘 종가·고가·저가에 그대로 들어간다.
20:00이 지나도 바로 돌아오지 않고(2026-12-28 20:04, 12-18 20:19 확인), 다음 날 아침에는 정규장 값이다(12-22 08:47 확인).
1. 15:40~15:59 에 묶음 시세를 저장해 두면(`snap`, close-snap.yml) 저녁 스캔이 그 값을 쓴다. 이때는 종가 거래뿐이라 시·고·저·종이 정규장 값이다.
2. 저장분이 없는 종목은 1분봉으로 되살린다. 정규장 분봉만 훑으므로 정확하지만 종목당 1~4번 불러 오래 걸린다.
거래량은 손대지 않는다 (한투 지난 날 거래량에도 애프터마켓이 들어 있다).
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from datetime import time as clock
from pathlib import Path

import pandas as pd

from . import closecheck
from . import config as C
from .day import KST

FROM, UNTIL = clock(15, 40), clock(15, 59)   # 저장해도 되는 시각 (16:00부터 애프터마켓)
PAGE = 120                                   # 분봉 한 번에 오는 개수. 이보다 적으면 장 시작까지 다 받은 것
BUDGET = 90 * 60                             # 분봉으로 되살리는 최대 시간 (초)
MAX_FAIL = 0.02                              # 이보다 많이 못 고치면 스캔하지 않는다


def snap(client, codes: list[str], now: datetime | None = None) -> dict:
    """지금 묶음 시세를 오늘 정규장 봉으로. 시각이 안 맞거나 15:30 분봉과 다르면 ValueError."""
    clocked = now is not None
    now = (now or datetime.now(KST)).astimezone(KST)
    if not FROM <= now.time() < UNTIL:
        raise ValueError(f"{now:%H:%M} — 정규장 봉은 15:40~15:59 에만 저장")
    q = client.multi_price(codes)
    bars = {c: [r[k] for k in ("open", "high", "low", "close")] for c, r in q.items()
            if r.get("volume") and None not in (r["open"], r["high"], r["low"], r["close"])}
    end = now if clocked else datetime.now(KST)
    if end.time() >= UNTIL:
        raise ValueError(f"받는 사이 {end:%H:%M} 이 됨 — 애프터마켓이 섞일 수 있어 버림")
    n, bad = closecheck.against(client, now.date(), {c: b[3] for c, b in bars.items()})
    if bad:
        raise ValueError(f"15:30 분봉과 {n}종목 비교 · 다름 {len(bad)} {bad[:3]}")
    if n < closecheck.NEED:                      # 분봉이 아직 안 나옴. 시각은 맞으니 저장하고, 저녁 스캔이 쓰기 전에 다시 본다 (trusted)
        print(f"[정규장 봉] 15:30 분봉을 {n}종목만 비교함 → 저장하고 저녁에 확인")
    return {"date": now.date().isoformat(), "at": now.isoformat(timespec="seconds"), "bars": bars}


def load(path: Path, session: pd.Timestamp) -> dict[str, list[float]]:
    """그 장 날짜의 저장분만. 없거나 다른 날이면 빈 것. 자동 저장이 실패한 날은 옆에 둔 `날짜.json` (같은 시각에 따로 받은 것)."""
    d = session.date().isoformat()
    for p in (Path(path), Path(path).with_name(f"{d}.json")):
        try:
            j = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if j.get("date") == d and j.get("bars"):
            return j["bars"]
    return {}


def trusted(client, saved: dict[str, list[float]], session: pd.Timestamp) -> dict[str, list[float]]:
    """저장분의 종가가 15:30 분봉과 다르면 빈 것 → 분봉으로 되살린다.

    15:30 분봉이 아직 없어 확인할 수 없으면 저장분을 쓴다: 저장 시각(15:40~15:59)이 이미 정규장 값임을 보장하고, 분봉으로 되살리면 15:19 가격이 종가가 된다."""
    if not saved:
        return {}
    n, bad = closecheck.against(client, session.date(), {c: b[3] for c, b in saved.items()})
    if bad:
        print(f"[정규장 봉] 저장분을 쓰지 않음 (비교 {n} · 다름 {len(bad)}) → 분봉으로", flush=True)
        return {}
    return saved


def _with_auction(client, code: str, day, m: pd.DataFrame) -> pd.DataFrame:
    """분봉이 15:30 전에 끝나면 당일 분봉으로 한 번 더 본다. 지난 날짜용 조회에 종가 단일가가 빠져 올 때가 있다
    (2026-12-29 저녁: 161종목이 15:19 가격을 종가로 저장함, 카페24 24,600 / 확정 24,900). 거기에도 없으면 단일가 거래가 정말 없던 것."""
    if m.index[-1].time() >= clock(15, 30) or day != datetime.now(KST).date():
        return m
    t = client.minute_today(code, until="153900", pages=1)
    t = t[(t.index.date == day) & (t.index > m.index[-1]) & (t.index.time < clock(15, 40))] if len(t) else t
    t = closecheck.real(t)
    return pd.concat([m, t]) if len(t) else m


def from_minutes(client, code: str, day, high: float, low: float) -> tuple[float, float, float] | None:
    """정규장 1분봉에서 (고가, 저가, 종가). 정규장 거래가 없으면 None.

    종가 단일가는 15:30~15:32 에 끝나고 15:40 까지 다른 거래가 없어 15:39 부터 뒤로 받는다. 뒤에서부터 받으며, 일봉 고가·저가(high, low)가 정규장에서 이미 나왔으면 거기서 멈춘다 (정규장 값은 그 밖으로 못 나간다)."""
    until, close, hi, lo = "153900", None, float("-inf"), float("inf")
    for _ in range(5):
        m = client.minute_day(code, day, until=until, pages=1)
        if m.empty:
            break
        if close is None:
            m = _with_auction(client, code, day, m)
            close = float(m["close"].iloc[-1])
        hi, lo = max(hi, float(m["high"].max())), min(lo, float(m["low"].min()))
        first = m.index[0]
        if (hi >= high and lo <= low) or len(m) < PAGE or first.time() <= clock(9, 0):
            break
        until = (first - pd.Timedelta(minutes=1)).strftime("%H%M%S")
    return None if close is None else (hi, lo, close)


def fix(prices: dict[str, pd.DataFrame], session: pd.Timestamp, client, saved: dict[str, list[float]],
        budget: float = BUDGET) -> dict:
    """prices 의 오늘 봉 시·고·저·종을 정규장 값으로 바꾼다 (제자리). 못 고친 종목은 prices 에서 뺀다."""
    today = [c for c, d in prices.items() if len(d) and d.index[-1] == session]
    out = {"saved": 0, "minutes": 0, "no_trade": 0, "changed": 0, "failed": []}
    end = time.monotonic() + budget

    def put(code: str, vals: dict) -> None:
        df = prices[code].copy()
        out["changed"] += any(float(df.at[session, k]) != float(v) for k, v in vals.items())
        for k, v in vals.items():
            df.at[session, k] = float(v)
        prices[code] = df

    rest = []
    for c in today:
        if c in saved:
            put(c, dict(zip(("open", "high", "low", "close"), saved[c])))
            out["saved"] += 1
        else:
            rest.append(c)

    def job(code: str):
        if time.monotonic() > end:
            return code, None, "시간 초과"
        bar = prices[code].iloc[-1]
        try:
            return code, from_minutes(client, code, session.date(), float(bar["high"]), float(bar["low"])), None
        except Exception as e:  # noqa: BLE001
            return code, None, repr(e)[:120]

    def sweep(codes: list[str]) -> list[str]:
        bad = []
        with ThreadPoolExecutor(C.WORKERS) as ex:
            for i, (code, got, err) in enumerate(ex.map(job, codes), 1):
                if err:
                    bad.append(code)
                elif got is None:                      # 정규장 거래 없이 애프터마켓에서만 거래됨 → 오늘 봉 없음
                    prices[code] = prices[code].iloc[:-1]
                    out["no_trade"] += 1
                else:
                    put(code, dict(zip(("high", "low", "close"), got)))
                    out["minutes"] += 1
                if i % 300 == 0:
                    print(f"[정규장 봉] 분봉으로 {i}/{len(codes)}", flush=True)
        return bad

    if rest:
        print(f"[정규장 봉] 저장분 {out['saved']}종목 · 분봉으로 되살릴 {len(rest)}종목", flush=True)
        bad = sweep(rest)
        out["failed"] = sweep(bad) if bad else []
    if len(out["failed"]) > max(3, MAX_FAIL * len(today)):
        raise closecheck.NotFinal(f"정규장 봉을 {len(out['failed'])}/{len(today)}종목 못 구함")
    for c in out["failed"]:
        prices.pop(c)
    print(f"[정규장 봉] 저장분 {out['saved']} · 분봉 {out['minutes']} · 정규장 거래 없음 {out['no_trade']}"
          f" · 값이 바뀐 종목 {out['changed']} · 못 구함 {len(out['failed'])}", flush=True)
    return out


def refresh(codes: list[str], cache: Path, today: pd.Timestamp) -> tuple[int, int]:
    """일봉 캐시를 어제까지로 새로 맞춘다 (지난 날 봉은 이제 안 바뀜). 그러면 저녁 스캔은 오늘 봉만 붙이면 된다.

    어제 저녁에 받은 거래량은 애프터마켓이 끝나기 전 값이라, 다시 받지 않으면 그대로 남는다. → (맞춘 종목 수, 실패 수)"""
    from . import data
    prices, failed = data.load_all(codes, cache)         # days 를 안 주면 종목마다 최근 10봉을 받아 붙임
    prices = {c: p for c, d in prices.items() if len(p := d[d.index < today])}
    data.save_cache(prices, cache)
    data.save_no_bars(cache, [c for c in failed if c in data.NO_BARS], today)
    return len(prices), len(failed)


def main(argv=None) -> int:
    import argparse

    import kis

    from . import data
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="regular/bars.json")
    ap.add_argument("--refresh", metavar="CACHE", help="정규장 봉 대신 이 일봉 캐시를 어제까지로 새로 맞춤")
    a = ap.parse_args(argv)
    c, today = kis.get_client(), datetime.now(KST).date()
    if c.index_daily("KOSPI", 1).index[-1].date() != today:
        print(f"{today} 봉 없음 → 휴장일로 보고 건너뜀")
        return 0
    codes = list(data.universe()["code"])
    if a.refresh:
        n, bad = refresh(codes, Path(a.refresh), pd.Timestamp(today))
        print(f"[일봉] 어제까지 새로 맞춤 {n}종목 · 실패 {bad} · 출처 {dict(data.SERVED)}")
        try:                                             # 일주일에 한 번 새로 받는 테마(50초쯤)를 저녁보다 먼저
            from . import heat
            print(f"[테마] {len(heat.load_themes(Path(a.refresh).with_name('theme_map.json'), heat.DAYS - 1))}개")
        except Exception as e:  # noqa: BLE001
            print(f"[테마] 건너뜀 (저녁 스캔이 받음): {e!r}")
        return 0
    j = snap(c, codes)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(j, separators=(",", ":")))
    print(f"[정규장 봉] {j['at']} 저장 {len(j['bars'])}종목")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
