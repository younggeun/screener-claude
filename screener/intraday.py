"""장중 화면(시장 탭의 '장중'): 지금 시장이 어떤지 느낌만 본다. 픽·관심·흐름·승률·일봉 캐시는 읽기만 하고 아무것도 바꾸지 않는다.

어제까지의 일봉 캐시 + 묶음 시세(한투 80번쯤)로 전 종목의 지금 봉을 붙여 계산한다. 결과는 파일 둘(intraday/now.json · 흐름과 MY 의
'현재가로 보기' 가 켤 때만 받는 flow.json)을 덮어쓰므로 쌓이지 않는다 (.github/workflows/intraday.yml, 평일 10:30·13:00·14:50 KST). 저녁 스캔이 올라오면 화면에서 사라진다.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, time
from pathlib import Path

import pandas as pd

from . import data, movers, wide
from .day import KST

FROM, TO = time(9, 5), time(15, 40)      # 이 밖이면 하지 않음 (늦게 온 예약)
TOP, SEC_TOP, SEC_MIN = 20, 5, 5         # 거래대금 상위 개수 (급등주는 모두) · 강한/약한 업종 개수 · 업종으로 치는 최소 종목 수
COLS = ("open", "high", "low", "close", "volume")


def attach(cache: dict[str, pd.DataFrame], quotes: dict[str, dict], day: pd.Timestamp, prev: pd.Timestamp) -> dict[str, pd.DataFrame]:
    """어제까지 일봉에 지금 값을 오늘 봉으로 붙인다. 오늘 거래가 없거나, 어제 종가가 한투와 다르면(권리락 등) 뺀다."""
    out = {}
    for code, q in quotes.items():
        d = cache.get(code)
        if d is None or not q.get("volume") or any(not q.get(k) for k in ("open", "high", "low", "close", "prev_close")):
            continue
        b = d[d.index < day]
        if not len(b) or b.index[-1] != prev or abs(b["close"].iloc[-1] / q["prev_close"] - 1) >= .001:
            continue
        out[code] = pd.concat([b, pd.DataFrame([{k: float(q[k]) for k in COLS}], index=[day])])
    return out


def build(live: dict, quotes: dict, meta: dict, groups: dict, index: dict, day: pd.Timestamp, at: str, ipo: set[str] = frozenset()) -> tuple[dict, dict]:
    """(장중 화면, 현재가로 다시 본 흐름). 화면에 쓰는 것만 담는다. rows 의 한 줄: 코드 · 이름 · 업종 · 지금 가격 · 등락률 · 어제 종가 · 그 목록의 숫자."""
    ds = f"{day:%Y-%m-%d}"
    chg = {c: (quotes[c]["close"] / quotes[c]["prev_close"] - 1) * 100 for c in live}

    def row(c: str, x) -> list:
        return [c, meta[c]["name"], groups.get(c, ""), quotes[c]["close"], round(chg[c], 2), quotes[c]["prev_close"], x]
    by: dict[str, list[float]] = {}
    for c in live:
        if groups.get(c):
            by.setdefault(groups[c], []).append(chg[c])
    sec = sorted(([g, round(float(pd.Series(v).median()), 2)] for g, v in by.items() if len(v) >= SEC_MIN), key=lambda x: (-x[1], x[0]))
    flow, _, thin, _ = wide.build(live, meta, ds, groups, ipo=ipo)
    up = movers.build(live, meta, ds, groups)
    val = {c: (quotes[c].get("value") or quotes[c]["close"] * quotes[c]["volume"]) / 1e8 for c in live}
    brk = sorted((x for x in flow if x["st"] == "오늘 돌파"), key=lambda x: (-chg[x["code"]], x["code"]))
    ud = {m: [sum(chg[c] > 0 for c in live if meta[c]["market"] == m), sum(chg[c] == 0 for c in live if meta[c]["market"] == m),
              sum(chg[c] < 0 for c in live if meta[c]["market"] == m)] for m in index}
    k = min(SEC_TOP, len(sec) // 2)
    n = lambda x: round(x) if x >= 100 else round(x, 2)  # noqa: E731
    now = {"date": ds, "at": at, "wide": flow, "thin": thin,                   # px: 지금 가격 · 등락률 · 시가 · 고가 · 저가 · 어제 종가
           "px": {c: [n(quotes[c]["close"]), round(chg[c], 1), *(n(quotes[c][k]) for k in ("open", "high", "low", "prev_close"))] for c in live}}
    return {"date": ds, "at": at, "n": len(live), "index": index, "updown": ud,
            "strong": sec[:k], "weak": sec[::-1][:k],
            "breaks": [row(x["code"], x["top"]) for x in brk],
            "up_n": up["n"]["up"], "up": [row(r[0], r[5]) for r in up["up"]],
            "value": [row(c, round(val[c], 1)) for c in sorted(val, key=lambda c: (-val[c], c))[:TOP]]}, now


def run(out: Path, cache: Path, client, now: datetime | None = None, force: bool = False) -> dict | None:
    now = now or datetime.now(KST)
    if not force and not FROM <= now.time() <= TO:
        print(f"[장중] {now:%H:%M} 장중이 아님 → 건너뜀")
        return None
    index = {}
    for m in ("KOSPI", "KOSDAQ"):
        d = client.index_daily(m, 3)["close"]
        index[m], day, prev = round((d.iloc[-1] / d.iloc[-2] - 1) * 100, 2), d.index[-1], d.index[-2]
    if day.date() != now.date():
        print(f"[장중] {now:%Y-%m-%d} 봉 없음 → 휴장일로 보고 건너뜀")
        return None
    old = data.load_cache(cache)
    last = max((d.index[-1] for d in old.values() if len(d)), default=None)
    if last is None or last < prev:                      # 하루가 비면 등락률이 이틀 치가 된다
        raise RuntimeError(f"일봉 캐시가 {last} 까지 → 어제({prev:%Y-%m-%d}) 봉이 없어 계산하지 않음")
    meta = {r.code: {"name": r.name, "market": r.market, "mcap_eok": getattr(r, "mcap_eok", None)} for r in data.universe().itertuples()}
    at = f"{datetime.now(KST) if not force else now:%H:%M}"
    quotes = client.multi_price([c for c in meta if c in old])
    live = attach(old, quotes, day, prev)
    if len(live) < 0.7 * len(old):
        raise RuntimeError(f"지금 값을 붙인 종목이 {len(live)}/{len(old)} 뿐 → 올리지 않음")
    from . import groups as G
    gm = G.load_map(cache.parent / "group_map.json") or {"groups": {}, "stocks": {}}
    r, now_flow = build(live, quotes, meta, {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()}, index, day, at, data.newly_listed(day))
    f = out / "intraday" / "now.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":"), default=float))
    g = f.with_name("flow.json")
    g.write_text(json.dumps(now_flow, ensure_ascii=False, separators=(",", ":"), default=float))
    print(f"[장중] {r['date']} {at} · {r['n']}종목 · 뚫는 중 {len(r['breaks'])} · 급등주 {r['up_n']} · 흐름 {len(now_flow['wide'])} · {f.stat().st_size/1024:.0f}+{g.stat().st_size/1024:.0f}KB · 한투 {client.calls}번")
    return r


def main(argv=None) -> int:
    import kis
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="cfonly")
    ap.add_argument("--cache", default="cache/ohlcv-krx.pkl.gz")
    ap.add_argument("--force", action="store_true", help="장중이 아니어도 (시험)")
    a = ap.parse_args(argv)
    run(Path(a.out), Path(a.cache), kis.get_client(), force=a.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
