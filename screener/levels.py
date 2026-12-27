"""종목별 가격 레벨 파일 levels/latest.json (규격: docs/specs/levels.md).

픽·관심·기준미달·다음 순위 종목마다 피벗·손절(일봉, 다음 순위는 없음)과 일봉·주봉·월봉 지지·저항을 담는다.
차트 페이지(younggeun.github.io/Chart)가 브라우저에서 읽어 가로선을 그린다.

지지·저항: 스윙 고저점 + 매물대 중심을 후보로 모아, 봉마다 정한 폭 안에 붙은 것은 합치고(둘이 겹치면 src=both),
현재가 아래는 지지·위는 저항으로 가까운 순 최대 3개씩.
월봉까지 보려고 이 종목들만 5년치 일봉을 따로 캐시한다 (처음만 네이버로 받고, 다음 날부터는 스캔이 받은 봉을 붙임).
"""
from __future__ import annotations

import gzip
import json
import pickle
from datetime import date as _date, timedelta
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

from . import config as C
from .indicators import swing_lows

# 봉마다: 스윙 판정 좌우 N봉, 합치는 폭 %, 스윙·매물대 보는 봉 수 (None = 전부)
TF = {
    "D": {"k": 5, "merge": 1.0, "swing": 250, "vp": 120, "pre": ""},
    "W": {"k": 3, "merge": 2.0, "swing": 104, "vp": 104, "pre": "주봉 "},
    "M": {"k": 2, "merge": 3.0, "swing": None, "vp": None, "pre": "월봉 "},
}
MAX_LINES = 3
LONG_BARS = 1300            # 5년치 (약 245거래일 × 5) + 여유
PRUNE_DAYS = 30
TIERS = (("picks", "픽"), ("watch", "관심"), ("below", "기준미달"), ("near", "다음 순위"))   # 앞이 우선
SETUP = {"대기": "돌파 대기", "돌파": "돌파", "눌림": "눌림", "눌림 대기": "눌림 대기"}


# ── 봉 묶기 · 후보 ─────────────────────────────────────────────
def resample(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    if tf == "D":
        return df
    rule = "W-FRI" if tf == "W" else "ME"
    g = df.resample(rule)
    out = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                        "close": g["close"].last(), "volume": g["volume"].sum()})
    return out.dropna(subset=["close"])


def swing_points(df: pd.DataFrame, k: int) -> list[float]:
    """스윙 저점(좌우 k봉 중 최저)과 스윙 고점(좌우 k봉 중 최고)의 가격."""
    lows = [v for _, v, _ in swing_lows(df["low"].to_numpy(float), k)]
    highs = [-v for _, v, _ in swing_lows(-df["high"].to_numpy(float), k)]
    return lows + highs


def volume_nodes(df: pd.DataFrame, bins: int = 40, top: int = 6) -> list[float]:
    """매물대: 각 봉의 거래대금을 저가~고가에 고르게 나눠 쌓고, 평균 이상인 봉우리 구간의 중심 가격 (많은 순)."""
    if df.empty:
        return []
    lo, hi = float(df["low"].min()), float(df["high"].max())
    if hi <= lo:
        return [lo]
    step = (hi - lo) / bins
    vol = np.zeros(bins)
    for l_, h_, c_, v_ in zip(df["low"], df["high"], df["close"], df["volume"]):
        a, b = int((l_ - lo) / step), min(bins - 1, int((h_ - lo) / step))
        a = min(a, bins - 1)
        vol[a:b + 1] += c_ * v_ / (b - a + 1)
    mean = vol.mean()
    peaks = [i for i in range(bins) if vol[i] >= mean and vol[i] >= (vol[i - 1] if i else 0)
             and vol[i] >= (vol[i + 1] if i < bins - 1 else 0)]
    peaks.sort(key=lambda i: -vol[i])
    return [lo + (i + 0.5) * step for i in peaks[:top]]


def merge_candidates(cands: list[tuple[float, str]], pct: float) -> list[tuple[float, str]]:
    """가격 순으로 늘어놓고, 묶음 첫 가격에서 pct% 안이면 한 선으로 (가격 = 평균, 스윙·매물대가 섞이면 both)."""
    out, cur = [], []
    for p, s in sorted(cands):
        if cur and (p / cur[0][0] - 1) * 100 > pct:
            out.append(_one(cur))
            cur = []
        cur.append((p, s))
    if cur:
        out.append(_one(cur))
    return out


def _one(group: list[tuple[float, str]]) -> tuple[float, str]:
    srcs = {s for _, s in group}
    price = sum(p for p, _ in group) / len(group)
    return price, ("both" if len(srcs) > 1 else srcs.pop())


def sr_lines(df: pd.DataFrame, close: float) -> list[dict]:
    """일봉 df(길수록 좋음)로 D·W·M 지지·저항 선."""
    lines = []
    for tf, p in TF.items():
        f = resample(df, tf)
        if len(f) < 2 * p["k"] + 1:
            continue
        sw = f if p["swing"] is None else f.iloc[-p["swing"]:]
        vp = f if p["vp"] is None else f.iloc[-p["vp"]:]
        cands = [(x, "swing") for x in swing_points(sw, p["k"])] + [(x, "volume") for x in volume_nodes(vp)]
        merged = merge_candidates(cands, p["merge"])
        sup = sorted((m for m in merged if round(m[0]) < round(close)), key=lambda m: -m[0])[:MAX_LINES]
        res = sorted((m for m in merged if round(m[0]) > round(close)), key=lambda m: m[0])[:MAX_LINES]
        for kind, word, xs in (("support", "지지", sup), ("resistance", "저항", res)):
            lines += [{"tf": tf, "kind": kind, "price": int(round(x)), "label": f"{p['pre']}{word}{i + 1}", "src": s}
                      for i, (x, s) in enumerate(xs)]
    return lines


# ── 종목 조립 ──────────────────────────────────────────────────
def _stop_label(pct: float) -> str:
    lab = f"손절 -{pct:.1f}%"
    if not C.MIN_STOP_PCT <= pct <= C.MAX_STOP_PCT:
        lab += " · 손절폭 초과"
    return lab


def _plan(tier: str, x: dict, bl: dict) -> tuple[str, str, str, float | None, float | None, float | None]:
    """(setup 분류, 셋업 이름, 이유, 피벗, 손절, 손절폭%)."""
    if tier in ("픽", "관심"):
        r = x.get("risk") or {}
        act = x.get("action") or ""
        entry = r.get("entry")
        pivot = entry / (1 + C.BREAKOUT_BUFFER) if entry and act == "대기" else entry
        return SETUP.get(act, "셋업 없음"), x.get("main_setup") or "", x.get("main_setup") or "", \
            pivot, r.get("stop"), r.get("stop_pct")
    if tier == "기준미달":
        b = bl.get(x["code"]) or {}
        name = b.get("setup") or next(iter(x.get("setups") or []), "")
        return SETUP.get(b.get("kind"), "셋업 없음"), name if isinstance(name, str) else "", \
            " · ".join(x.get("reasons") or []), b.get("pivot"), b.get("stop"), b.get("stop_pct")
    if tier in (PAST_TIER, FLOW_TIER):                              # 진입·손절은 hold 칸에 따로
        return "셋업 없음", x.get("setup") or "", "", None, None, None
    return "셋업 없음", "", x.get("why") or "", None, None, None


def stock_entry(tier: str, rank: int, x: dict, df: pd.DataFrame, bl: dict) -> dict:
    close = float(x.get("close") or df["close"].iloc[-1])
    setup, name, why, pivot, stop, stop_pct = _plan(tier, x, bl)
    lines = []
    if pivot:
        lines.append({"tf": "D", "kind": "pivot", "price": int(round(pivot)), "label": "피벗"})
    if stop:
        pct = stop_pct if stop_pct is not None else (1 - stop / (pivot or close)) * 100
        lines.append({"tf": "D", "kind": "stop", "price": int(round(stop)), "label": _stop_label(pct)})
    lines += sr_lines(df, close)
    return {"name": x.get("name", ""), "market": x.get("market", ""), "tier": tier, "rank": rank, "setup": setup,
            "setup_name": name, "close": int(round(close)), "why": why, "lines": lines}


PAST_TIER = "지난 픽"
FLOW_TIER = "흐름"
STRONG = "강한 종목"
TREND_KEYS = ("state", "date", "days", "setup", "pivot", "times", "gain", "base", "vol")


def past_of(report: dict) -> dict[str, dict]:
    """지난 픽 중 손절 자리를 지키는 것 {코드: 항목} (screener/track.py). 깨진 것은 차트에 넘기지 않는다."""
    return {h["code"]: h for h in report.get("past") or [] if h["state"] == "지킴"}


def trend_of(report: dict) -> dict[str, dict]:
    """살아 있는 이어지는 추세 {코드: 항목} (screener/going.py)."""
    return {g["code"]: g for g in report.get("going") or [] if g["state"] in ("진행", "쉬는 중")}


def flow_of(report: dict) -> dict[str, dict]:
    """사이트 '흐름' 탭의 흐름·강한 종목 {코드: 항목} (screener/wide.py). 뚫을 자리(top)와 지지 자리(sup)가 핵심. 거래 적은 종목은 안 넘김."""
    return {x["code"]: x for x in report.get("wide") or []} | {x["code"]: x | {"st": STRONG} for x in report.get("strong") or []}


def flow_entry(x: dict) -> dict:
    d = {"state": x["st"], "top": x["top"], "new": x["new"]}
    return d | ({"sup": x["sup"], "sup_src": x["why"]} if x.get("sup") else {}) | ({"year": x["wall"]} if x.get("wall") else {})


def alert_of(x: dict) -> dict | None:
    """픽 하나의 폰 알림 가격 (docs/specs/alerts.md 6번). 고른 셋업이 이미 계산한 값만 옮긴다.

    대기 = 넘을 피벗, 돌파 = 넘었던 선, 눌림 = 그 이평선. 그런 선이 없으면(EP 당일) None.
    lines 의 pivot 은 돌파·눌림 픽에서는 진입가(그날 종가)라 알림에 쓰지 않는다."""
    m = next((s for s in x.get("setups") or [] if s["setup"] == x.get("main_setup")), None)
    if not m:
        return None
    label, price, d = "돌파선", None, m.get("detail") or {}
    if m["kind"] == "대기":
        return {"price": int(round(m["pivot"])), "dir": "up", "label": label}
    if m["kind"] == "돌파":
        price = (x.get("breakout") or {}).get("level") if m["setup"].startswith("EP") else m["pivot"]
    elif d.get("이평선 값"):
        label, price = d["이평선"], d["이평선 값"]
    else:                                                            # 눌림 대기에서 넘어온 것
        price = m.get("floor_level")
    return {"price": int(round(price)), "dir": "down", "label": label} if price and price < x["close"] else None


def next_open(day: str, hol) -> str:
    """day 다음에 장이 열리는 날. hol = 평일 휴장일 (kis/calsnap.py 가 받아 둔 한투 달력)."""
    d, hol = _date.fromisoformat(day) + timedelta(days=1), set(hol)
    while d.weekday() >= 5 or d.isoformat() in hol:
        d += timedelta(days=1)
    return d.isoformat()


def targets(report: dict) -> list[tuple[str, int, dict]]:
    """(등급, 순위, 항목) — 같은 종목은 앞 등급 하나만. 어느 등급에도 없는 지난 픽·흐름은 맨 뒤에 붙인다.

    이어지는 추세만 있는 종목은 넣지 않는다 (흐름과 겹쳐 뺌). 들어간 종목에는 추세 정보(trend)가 그대로 붙는다."""
    seen, out = set(), []
    for key, tier in TIERS:
        for i, x in enumerate(report.get(key) or []):
            if x["code"] not in seen:
                seen.add(x["code"])
                out.append((tier, i + 1, x))
    for tier, more in ((PAST_TIER, past_of(report)), (FLOW_TIER, flow_of(report))):
        new = [x for c, x in more.items() if c not in seen]
        seen |= {x["code"] for x in new}
        out += [(tier, i + 1, x) for i, x in enumerate(new)]
    return out


def build(report: dict, frames: dict[str, pd.DataFrame], below_lv: dict, generated_at: str, next_open: str = "") -> dict:
    # 지난 픽의 손절 자리는 차트에 넘기지 않는다: 안 산 사람에게 헷갈림
    stocks, trends, flows, pasts = {}, trend_of(report), flow_of(report), past_of(report)
    for tier, rank, x in targets(report):
        df = frames.get(x["code"])
        if df is None or df.empty:
            continue
        try:
            stocks[x["code"]] = stock_entry(tier, rank, x, df, below_lv)
            g = trends.get(x["code"])
            if g:
                stocks[x["code"]]["trend"] = {k: g[k] for k in TREND_KEYS if g.get(k) not in (None, "")}
            if x["code"] in pasts:
                stocks[x["code"]]["past"] = {"pick_date": pasts[x["code"]]["pick_date"]}
            if x["code"] in flows:
                stocks[x["code"]]["flow"] = flow_entry(flows[x["code"]])
        except Exception as e:  # noqa: BLE001  한 종목 실패는 그 종목만 뺀다
            print(f"[levels] {x['code']} 건너뜀: {e!r}")
            continue
        try:
            a = alert_of(x) if tier == "픽" else None
            if a:
                stocks[x["code"]]["alert"] = a
        except Exception as e:  # noqa: BLE001  알림 가격만 빠지고 차트 선은 남는다
            print(f"[levels] {x['code']} 알림 가격 없음: {e!r}")
    return {"version": 1, "date": report["date"], "generated_at": generated_at} | ({"next_open": next_open} if next_open else {}) | {"stocks": stocks}


def write(out: Path, doc: dict) -> Path:
    p = out / "levels" / "latest.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    return p


# ── 5년치 일봉 캐시 ─────────────────────────────────────────────
def load_long(path: Path) -> dict:
    if path.exists():
        try:
            with gzip.open(path, "rb") as f:
                return pickle.load(f)
        except Exception:  # noqa: BLE001
            pass
    return {"bars": {}, "seen": {}}


def _save_long(path: Path, store: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wb") as f:
        pickle.dump(store, f)
    tmp.replace(path)


def _join(old: pd.DataFrame, new: pd.DataFrame | None) -> pd.DataFrame:
    if new is None or new.empty:
        return old.iloc[-LONG_BARS:]
    cols = ["open", "high", "low", "close", "volume"]
    return pd.concat([old[~old.index.isin(new.index)][cols], new[cols]]).sort_index().iloc[-LONG_BARS:]


def _mismatch(old: pd.DataFrame, new: pd.DataFrame) -> bool:
    """겹치는 날 종가가 1% 넘게 다르면 (액면분할·증자 등으로 수정주가가 바뀜)."""
    common = old.index.intersection(new.index)
    if not len(common):
        return False
    a, b = old.loc[common, "close"].astype(float), new.loc[common, "close"].astype(float)
    return bool(((a / b - 1).abs() > 0.01).any())


def long_bars(path: Path, codes: list[str], live: dict[str, pd.DataFrame], today: str,
              fetch: Callable[[str, int], pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], dict]:
    """codes 종목의 5년치 일봉. 처음 보거나 가격이 어긋난 종목만 fetch, 나머지는 오늘 스캔 봉(live)을 붙인다.
    받기가 실패하면 그날은 live 봉만 쓴다 (저장하지 않음). 30일 넘게 안 쓰인 종목은 지운다."""
    store = load_long(path)
    bars, seen = store["bars"], store["seen"]
    st = {"fetched": 0, "refetched": 0, "failed": 0, "pruned": 0}
    frames = {}
    for code in codes:
        new, old = live.get(code), bars.get(code)
        need = old is None or (new is not None and _mismatch(old, new))
        if need:
            try:
                got = fetch(code, LONG_BARS)
                if got is None or got.empty:
                    raise ValueError("빈 일봉")
                st["refetched" if old is not None else "fetched"] += 1
                old = got
            except Exception as e:  # noqa: BLE001
                print(f"[levels] {code} 5년치 받기 실패: {e!r}")
                st["failed"] += 1
                if new is not None:
                    frames[code] = new
                seen[code] = today
                continue
        bars[code] = _join(old, new)
        frames[code] = bars[code]
        seen[code] = today
    cut = _date.fromisoformat(today).toordinal() - PRUNE_DAYS
    for code in [c for c, d in seen.items() if _date.fromisoformat(d).toordinal() < cut]:
        bars.pop(code, None)
        seen.pop(code, None)
        st["pruned"] += 1
    _save_long(path, store)
    return frames, st
