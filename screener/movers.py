"""시장 탭의 순위: 급등주 · 거래대금 급증 · 신고가 · 신저가. 그날 무엇이 움직였는지 보여 주기만 하고 픽·관심·흐름과 무관하다.

그날 거래대금이 급등주 10억, 급증 50억, 신고가·신저가 1억 이상인 것만 (신저가는 거래가 마른 종목이 많아 10억이면 거의 안 남음). 급등주·급증은 20개, 신고가·신저가는 10개까지. n 은 자르기 전 개수 (high_all·low_all 은 거래대금도 안 따진 전체, *_prev 는 전 거래일의 전체).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

UP, UP_TOP = 10., 20                     # 급등주: 전일 대비 % · 많이 오른 순, 같으면 시총 큰 순
VAL_X, VAL_MIN, VAL_TOP = 3., 50., 20    # 거래대금 급증: 앞선 20일 평균의 몇 배 · 억 · 배수 큰 순
YEAR, NEW_TOP = 252, 10                  # 신고가·신저가: 오늘까지 252일 · 장중 고가/저가가 앞선 값을 넘음 · 시총 큰 순
MIN, NEW_MIN = 10., 1.                   # 억: 급등주 · 신고가·신저가
KEYS = ("code", "name", "group", "close", "chg", "value", "x", "mcap")


def row(d: pd.DataFrame, date: str) -> dict | None:
    """한 종목의 그날 숫자. 그날 거래가 없으면 None."""
    if len(d) < 22 or str(d.index[-1])[:10] != date or not d["volume"].iloc[-1] > 0:
        return None
    c, v = d["close"].to_numpy(float), d["volume"].to_numpy(float)
    val = c[-21:] * v[-21:] / 1e8
    base = val[:-1].mean()
    r = {"close": c[-1], "chg": (c[-1] / c[-2] - 1) * 100, "value": val[-1], "x": val[-1] / base if base > 0 else None, "high": False, "low": False}
    if len(d) >= YEAR:                   # 상장 1년이 안 된 종목은 1년 최고·최저가 없음
        h, lo = d["high"].to_numpy(float)[-YEAR:], d["low"].to_numpy(float)[-YEAR:]
        lo = np.where(lo > 0, lo, np.nan)                       # 거래정지일의 0
        r["high"], r["low"] = bool(h[-1] > h[:-1].max()), bool(lo[-1] < np.nanmin(lo[:-1]))
    return r


def build(live: dict, meta: dict, date: str, groups: dict) -> dict:
    rows, tot, was = [], {"high": 0, "low": 0}, {"high": 0, "low": 0}
    prev = max((str(x)[:10] for d in live.values() for x in d.index[-2:] if str(x)[:10] < date), default="")   # 전 거래일
    for code, d in live.items():
        r = row(d, date)
        for k in tot:
            tot[k] += bool(r and r[k])
        p = row(d[d.index < date], prev)
        for k in was:
            was[k] += bool(p and p[k])
        if r and r["value"] >= NEW_MIN:
            rows.append({"code": code, "name": meta[code]["name"], "group": groups.get(code, ""), "mcap": meta[code].get("mcap_eok"), **r})
    by = lambda k: lambda r: (-(r[k] or 0), r["code"])  # noqa: E731
    up = sorted((r for r in rows if r["chg"] >= UP and r["value"] >= MIN), key=lambda r: (-round(r["chg"], 1), *by("mcap")(r)))   # 화면에 보이는 소수 첫째 자리로 비교
    val = sorted((r for r in rows if r["x"] and r["x"] >= VAL_X and r["value"] >= VAL_MIN), key=by("x"))
    high, low = (sorted((r for r in rows if r[k]), key=by("mcap")) for k in ("high", "low"))
    rise = [r for r in val if r["chg"] > 0]
    keep = {r["code"] for r in val[:VAL_TOP] + rise[:VAL_TOP]}   # 사이트의 '오른 것만'도 20개까지 채우게
    pack = lambda rs: [[r["code"], r["name"], r["group"], round(r["close"], 2), round(r["chg"], 2), round(r["value"], 1),  # noqa: E731
                        round(r["x"], 1) if r["x"] else None, r["mcap"]] for r in rs]
    return {"date": date, "k": list(KEYS), "n": {"up": len(up), "val": len(val), "rise": len(rise), "high": len(high), "low": len(low),
                                                   "high_all": tot["high"], "low_all": tot["low"],
                                                   "high_prev": was["high"], "low_prev": was["low"]},
            "up": pack(up[:UP_TOP]), "val": pack([r for r in val if r["code"] in keep]), "high": pack(high[:NEW_TOP]), "low": pack(low[:NEW_TOP])}


def write(out: Path, m: dict) -> None:
    (out / "movers").mkdir(parents=True, exist_ok=True)
    (out / "movers" / f"{m['date']}.json").write_text(json.dumps(m, ensure_ascii=False, separators=(",", ":")))
