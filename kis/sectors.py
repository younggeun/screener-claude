"""업종 강도: 업종 지수의 1개월·3개월 수익률 순위로 주도·중립·약세를 매긴다.

- rank(rows): 한 시장의 업종 목록 → {업종 이름: {rank, of, tier, score}}
  점수 = 1개월 수익률 순위 백분위와 3개월 수익률 순위 백분위의 평균. 상위 1/3 주도, 하위 1/3 약세.
- asof(closes, date): 업종 지수 종가 시계열로 그날 기준 순위 (백테스트 검증용)
- stock_map(c, codes, path): 종목 → 업종 이름 (한투 현재가의 업종명, 업종 지수 이름과 같다). 파일 캐시 30일.
- scan_context(codes, cache): 야간 스캔용. 키가 없거나 실패하면 None (점수는 중립).
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import pandas as pd

from .client import KST, KisClient, KisError

TIERS = ("주도", "중립", "약세")
MAP_DAYS = 30            # 종목의 업종 분류는 거의 안 바뀐다 → 30일마다 다시 확인


def _ret(c: pd.Series, n: int):
    return (float(c.iloc[-1]) / float(c.iloc[-n - 1]) - 1) * 100 if len(c) > n else None


def rank(rows: list[dict]) -> dict:
    ok = [r for r in rows if r.get("r1m") is not None and r.get("r3m") is not None]
    n = len(ok)
    if n < 3:
        return {}

    def pct(key):
        order = sorted(ok, key=lambda r: r[key])
        return {r["name"]: (i + 0.5) / n for i, r in enumerate(order)}
    a, b = pct("r1m"), pct("r3m")
    score = {k: (a[k] + b[k]) / 2 for k in a}
    third = math.ceil(n / 3)
    out = {}
    for i, name in enumerate(sorted(score, key=lambda k: -score[k])):
        r = i + 1
        out[name] = {"rank": r, "of": n, "score": round(score[name] * 100),
                     "tier": "주도" if r <= third else "약세" if r > n - third else "중립"}
    return out


def asof(closes: dict[str, pd.Series], date) -> dict:
    """closes: 업종 이름 → 종가 시계열. date 당일까지의 봉으로 순위."""
    ts = pd.Timestamp(date)
    rows = []
    for name, s in closes.items():
        s = s[s.index <= ts]
        rows.append({"name": name, "r1m": _ret(s, 21), "r3m": _ret(s, 63)})
    return rank(rows)


def market_of(pr: dict) -> str:
    m = (pr.get("market") or "").upper()
    return "KOSDAQ" if "KOSDAQ" in m or m.startswith("KSQ") or "코스닥" in m else "KOSPI"


def stock_map(c: KisClient, codes, path: Path | None = None) -> dict:
    """종목 코드 → {'sector', 'market', 'at'}. path가 있으면 그 파일에 모아 두고 30일 지난 것만 다시 받는다."""
    m = {}
    if path and path.exists():
        try:
            m = json.loads(path.read_text())
        except ValueError:
            m = {}
    today = dt.datetime.now(KST).date()
    for code in codes:
        x = m.get(code)
        if x and x.get("sector") and (today - dt.date.fromisoformat(x["at"])).days < MAP_DAYS:
            continue
        try:
            pr = c.price(code)
        except KisError:
            continue
        m[code] = {"sector": pr.get("sector"), "market": market_of(pr), "at": today.isoformat()}
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(m, ensure_ascii=False))
    return m


ROWS_MIN = 60            # 스캔이 받은 업종 지수를 뒤이어 도는 sectorsnap 이 다시 쓰는 시간 (분)


def keep_rows(cache_dir: Path, raw: dict) -> None:
    """스캔이 받은 업종 지수 표를 토큰 폴더에 잠깐 둔다. sectorsnap 이 같은 것을 또 받지 않게."""
    try:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        (Path(cache_dir) / "sector-rows.json").write_text(json.dumps({"at": dt.datetime.now(KST).isoformat(), "rows": raw}, ensure_ascii=False))
    except (OSError, TypeError, ValueError) as e:
        print(f"[sectors] 업종 지수 넘겨주기 실패 → 다시 받음 ({type(e).__name__})")


def kept_rows(cache_dir: Path) -> dict:
    """방금(ROWS_MIN 분 안, 같은 날) 스캔이 받은 업종 지수 표. 없으면 빈 것."""
    try:
        j = json.loads((Path(cache_dir) / "sector-rows.json").read_text())
        at, now = dt.datetime.fromisoformat(j["at"]), dt.datetime.now(KST)
        return j["rows"] if at.date() == now.date() and now - at < dt.timedelta(minutes=ROWS_MIN) else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def scan_context(codes, cache: Path | None = None, client: KisClient | None = None) -> dict | None:
    """{'markets': {시장: {업종: 순위·rel1m·rel3m}}, 'map': {코드: 업종}} 또는 None."""
    from .sectorsnap import sector_rows
    try:
        c = client or KisClient()
    except KisError as e:
        print(f"[sectors] 키 없음 → 업종 강도 생략 ({e.msg_cd})")
        return None
    markets, raw = {}, {}
    for mk in ("KOSPI", "KOSDAQ"):
        try:
            raw[mk] = sector_rows(c, mk)
            rows = raw[mk]["sectors"]
        except KisError as e:
            print(f"[sectors] {mk} 업종 못 받음 ({e.msg_cd})")
            continue
        rk = rank(rows)
        f = lambda v: None if v is None else round(float(v), 2)  # noqa: E731  (numpy 값 → JSON 숫자)
        markets[mk] = {r["name"]: {**rk[r["name"]], "rel1m": f(r.get("rel1m")), "rel3m": f(r.get("rel3m")),
                                   "code": r["code"]} for r in rows if r["name"] in rk}
    keep_rows(c.cache_dir, raw)
    if not markets:
        return None
    sm = stock_map(c, list(codes), cache)
    return {"markets": markets, "map": {k: v.get("sector") for k, v in sm.items()}}


def lookup(ctx: dict | None, code: str, market: str) -> dict | None:
    """스캔 종목 하나의 업종 강도. 업종 이름이 그 시장 업종 지수에 없으면 None."""
    if not ctx:
        return None
    name = ctx["map"].get(code)
    x = (ctx["markets"].get(market) or {}).get(name or "")
    if not x:
        return {"name": name, "tier": None} if name else None
    return {"name": name, "tier": x["tier"], "rank": x["rank"], "of": x["of"],
            "rel1m": x.get("rel1m"), "rel3m": x.get("rel3m")}
