"""주도 그룹: 네이버 업종(약 80개)으로 묶어 그룹마다 추세 강도를 매긴다. 사이트 '주도 그룹' 탭이 쓴다.

  분류: 네이버 모바일 업종 API (그룹 목록 → 그룹별 종목). 캐시 7일.
  그룹 지표 (20일 평균 거래대금 5억 이상 종목만, 5종목 이상인 그룹):
    신고가 근접 = 52주 고점 −15% 안 종목 비율, 50일선 위 비율, RS 중앙값, 1개월 수익률 중앙값
    점수 = 네 지표의 그룹 간 백분위 평균 → 순위. 상위 1/3 주도, 하위 1/3 약세.
    지난주 대비 = 5스캔 전 파일의 순위.
  그룹마다 RS 상위 종목 10개와 종목별 근거(트렌드 템플릿 8조건·이평 대비·52주 위치·수익률·거래량·스캔 상태).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd
import requests

from .evidence import trend_items
from .indicators import adr_pct, sma
from .patterns import stage

LIST = "https://m.stock.naver.com/api/stocks/industry"
ONE = "https://m.stock.naver.com/api/stocks/industry/{no}"
H = {"User-Agent": "Mozilla/5.0"}
MAP_DAYS = 7
TOP = 10
PREV_GAP = 5
GROUP_LIQ = 5e8
MIN_N = 5
NEAR = 0.85


def _get(url: str, params: dict) -> dict:
    for k in range(3):
        try:
            r = requests.get(url, params=params, headers=H, timeout=10)
            r.raise_for_status()
            return r.json()
        except Exception:  # noqa: BLE001
            if k == 2:
                raise
            time.sleep(1 + k)
    return {}


def fetch_map() -> dict:
    """{"groups": {no: name}, "stocks": {code: no}}"""
    groups, page = {}, 1
    while True:
        g = _get(LIST, {"page": page, "pageSize": 100}).get("groups") or []
        for x in g:
            groups[str(x["no"])] = x["name"]
        if len(g) < 100:
            break
        page += 1
    stocks = {}
    for no in groups:
        page = 1
        while True:
            s = _get(ONE.format(no=no), {"page": page, "pageSize": 100}).get("stocks") or []
            for x in s:
                if x.get("stockEndType", "stock") == "stock":
                    stocks[x["itemCode"]] = no
            if len(s) < 100:
                break
            page += 1
    return {"groups": groups, "stocks": stocks}


def load_map(path: Path) -> dict | None:
    if path.exists() and time.time() - path.stat().st_mtime < MAP_DAYS * 86400:
        return json.loads(path.read_text())
    try:
        m = fetch_map()
        if len(m["stocks"]) > 1000:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(m, ensure_ascii=False))
            return m
        print(f"[groups] 분류가 너무 적음 ({len(m['stocks'])}) → 이전 캐시 사용")
    except Exception as e:  # noqa: BLE001
        print(f"[groups] 분류 받기 실패 → 이전 캐시 사용: {e!r}")
    return json.loads(path.read_text()) if path.exists() else None


def _pct(a: float, b: float) -> float | None:
    return round((a / b - 1) * 100, 1) if b else None


def stock_detail(df: pd.DataFrame, rs: int | None) -> dict:
    c, v = df["close"], df["volume"]
    last = float(c.iloc[-1])
    hi52, lo52 = float(df["high"].iloc[-252:].max()), float(df["low"].iloc[-252:].min())
    ma = {n: float(sma(c, n).iloc[-1]) for n in (10, 20, 50, 150, 200)}
    v50 = float(v.iloc[-51:-1].mean()) if len(v) > 51 else None
    tt = trend_items(df, rs)
    return {
        "close": last, "chg": _pct(last, float(c.iloc[-2])), "rs": rs,
        "tt": sum(1 for x in tt if x["ok"]), "tt_items": [[x["label"], x["value"], bool(x["ok"])] for x in tt],
        "stage": stage(df), "hi52": _pct(last, hi52), "lo52": _pct(last, lo52),
        "ma": {str(n): _pct(last, m) for n, m in ma.items()},
        "r1m": _pct(last, float(c.iloc[-22])) if len(c) > 22 else None,
        "r3m": _pct(last, float(c.iloc[-64])) if len(c) > 64 else None,
        "vol": round(float(v.iloc[-1]) / v50, 2) if v50 else None,
        "adr": round(adr_pct(df, 20), 1),
        "value_eok": round(last * float(v.iloc[-1]) / 1e8, 1),
    }


DETAIL_KEYS = ["close", "chg", "ma10", "ma20", "ma50", "ma150", "ma200", "ma200_1m", "hi52", "lo52",
               "stage", "r1m", "r3m", "vol", "adr", "value_eok"]


def detail_row(df: pd.DataFrame) -> list:
    """사이트 종목 근거 창용 숫자 한 줄 (DETAIL_KEYS 순서). 트렌드 템플릿 8조건은 사이트가 이 숫자와 RS로 다시 판정."""
    c, v = df["close"], df["volume"]
    last = float(c.iloc[-1])
    px = lambda x: None if x != x else (round(float(x)) if abs(x) >= 100 else round(float(x), 2))  # noqa: E731
    m200 = sma(c, 200)
    v50 = float(v.iloc[-51:-1].mean()) if len(v) > 51 else None
    return [px(last), _pct(last, float(c.iloc[-2])), *(px(sma(c, n).iloc[-1]) for n in (10, 20, 50, 150, 200)),
            px(m200.iloc[-22]), px(df["high"].iloc[-252:].max()), px(df["low"].iloc[-252:].min()), stage(df),
            _pct(last, float(c.iloc[-22])) if len(c) > 22 else None, _pct(last, float(c.iloc[-64])) if len(c) > 64 else None,
            round(float(v.iloc[-1]) / v50, 2) if v50 else None, round(adr_pct(df, 20), 1), round(last * float(v.iloc[-1]) / 1e8, 1)]


def write_detail(out: Path, live: dict, rs: dict, date: str) -> None:
    """전 종목 근거 숫자 snap/detail.json (최신 하루치만 덮어씀). 어느 탭이든 종목 이름을 누르면 나오는 근거 창이 쓴다."""
    c = {}
    for code, d in live.items():
        try:
            c[code] = [None if isinstance(x, float) and x != x else x for x in detail_row(d) + [rs.get(code)]]
        except Exception:  # noqa: BLE001
            continue
    (out / "snap").mkdir(parents=True, exist_ok=True)
    (out / "snap" / "detail.json").write_text(json.dumps({"date": date, "k": DETAIL_KEYS + ["rs"], "c": c},
                                                        separators=(",", ":"), default=str))


def write_charts(d: Path, live: dict, bars: int = 120) -> int:
    """종목별 캔들 차트 파일 d/CODE.json (근거 창 차트). 매일 전부 바뀌는 큰 묶음이라 git(gh-pages)에는 안 넣고
    Cloudflare 배포 때만 얹는다 (cf-pages 의 extra 폴더)."""
    from .evidence import chart_base
    d.mkdir(parents=True, exist_ok=True)
    n = 0
    for code, df in live.items():
        try:
            (d / f"{code}.json").write_text(json.dumps(chart_base(df, bars, full_dates=True), separators=(",", ":")))
            n += 1
        except Exception:  # noqa: BLE001
            continue
    return n


def _rank_pct(s: pd.Series) -> pd.Series:
    return s.rank(pct=True) if len(s) > 1 else s * 0 + 0.5


def build(m: dict, live: dict, meta: dict, rs: dict, status: dict, why: dict, prev: dict | None) -> dict:
    by = {}
    for code, no in m["stocks"].items():
        if code in live and float((live[code]["close"] * live[code]["volume"]).iloc[-20:].mean()) >= GROUP_LIQ:
            by.setdefault(no, []).append(code)
    rows = []
    for no, codes in by.items():
        if len(codes) < MIN_N:
            continue
        nh = a50 = 0
        rss, r1 = [], []
        for k in codes:
            d = live[k]; c = d["close"]; last = float(c.iloc[-1])
            nh += last >= float(d["high"].iloc[-252:].max()) * NEAR
            a50 += last > float(sma(c, 50).iloc[-1])
            if rs.get(k) is not None:
                rss.append(rs[k])
            if len(c) > 22:
                r1.append((last / float(c.iloc[-22]) - 1) * 100)
        cnt = {s: sum(status.get(k) == s for k in codes) for s in ("P", "W", "N", "B")}
        rows.append({"no": no, "name": m["groups"].get(no, no), "n": len(codes),
                     "near_high": round(nh / len(codes) * 100, 1), "above50": round(a50 / len(codes) * 100, 1),
                     "rs_med": round(float(pd.Series(rss).median()), 1) if rss else None,
                     "r1m": round(float(pd.Series(r1).median()), 1) if r1 else None, "counts": cnt, "codes": codes})
    t = pd.DataFrame(rows)
    if t.empty:
        return {"groups": []}
    t["score"] = pd.concat([_rank_pct(t[k].astype(float).fillna(t[k].astype(float).median()))
                            for k in ("near_high", "above50", "rs_med", "r1m")], axis=1).mean(axis=1)
    t = t.sort_values("score", ascending=False).reset_index(drop=True)
    t["rank"] = t.index + 1
    n = len(t)
    prank = {g["no"]: g["rank"] for g in (prev or {}).get("groups", [])}
    out = []
    for r in t.itertuples():
        tier = "주도" if r.rank <= max(1, round(n / 3)) else ("약세" if r.rank > n - max(1, round(n / 3)) else "중립")
        top = sorted(r.codes, key=lambda k: -(rs.get(k) or 0))[:TOP]
        stocks = []
        for k in top:
            try:
                dt = stock_detail(live[k], rs.get(k))
            except Exception as e:  # noqa: BLE001
                print(f"[groups] {k} {e!r}")
                continue
            stocks.append({"code": k, "name": meta[k]["name"], "market": meta[k]["market"], "mcap_eok": meta[k].get("mcap_eok"),
                           "st": status.get(k, ""), "why": why.get(k, "") if not status.get(k) else ""} | dt)
        out.append({"no": r.no, "name": r.name, "n": r.n, "rank": int(r.rank), "of": n, "tier": tier,
                    "rank_prev": prank.get(r.no), "score": round(float(r.score) * 100, 1),
                    "near_high": r.near_high, "above50": r.above50, "rs_med": r.rs_med, "r1m": r.r1m,
                    "counts": r.counts, "stocks": stocks})
    return {"groups": out}


def write(out: Path, date: str, rep: dict) -> None:
    d = out / "groups"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{date}.json").write_text(json.dumps({"date": date} | rep, ensure_ascii=False, separators=(",", ":")))
    p = d / "dates.json"
    ds = json.loads(p.read_text()) if p.exists() else []
    ds = sorted(set(ds) | {date}, reverse=True)
    p.write_text(json.dumps(ds))
    for old in ds[250:]:
        (d / f"{old}.json").unlink(missing_ok=True)


def previous(out: Path, date: str) -> dict | None:
    p = out / "groups" / "dates.json"
    ds = [x for x in (json.loads(p.read_text()) if p.exists() else []) if x < date]
    if len(ds) < PREV_GAP:
        return None
    f = out / "groups" / f"{ds[PREV_GAP - 1]}.json"
    return json.loads(f.read_text()) if f.exists() else None


def run(out: Path, cache_dir: Path, date: str, live: dict, meta: dict, rs: dict, status: dict, why: dict) -> None:
    m = load_map(cache_dir / "group_map.json")
    if not m:
        print("[groups] 분류 없음 → 건너뜀")
        return
    rep = build(m, live, meta, rs, status, why, previous(out, date))
    write(out, date, rep)
    print(f"[groups] {len(rep['groups'])}그룹 저장")
