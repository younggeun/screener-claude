"""이어지는 추세: 돌파·급등(EP)·눌림 픽으로 시작한 추세를, 깨질 때까지 날짜·개수 제한 없이 끌고 간다.

끝나는 때는 하나뿐: 종가가 추세 기준 저점 아래. 기준 저점 = 시작일까지 확정된 마지막 스윙 저점(좌우 5봉), 이후 더 높은 스윙 저점이
확정되면 올린다 (내리지 않음). 과거 비교에서 가장 오래 끌고 간 '저점 따라가기'(exits.choch, track.exit_choch)와 같은 기준.
10일선 이탈·돌파선 아래·거래량 마름은 '쉬는 중'일 뿐 끝이 아니다.

지켜보는 목록이고 매수 신호가 아니다. 중간 눌림에서 새로 사는 방법은 4년 측정에서 기준을 통과하지 못했다
(research/trend-pullback-2026-12). 픽 선정·점수에는 쓰지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .breakouts import read
from .exits import Prep

NEW_DAYS = 3            # 이 안에 시작했으면 '새로 시작' (묶어 보여 줄 때만 씀, 자르지 않음)
DRY = 0.5               # 최근 5일 평균 거래량 ≤ 50일 평균의 절반 = 거래량 마름
STALE = 14              # 시세가 이 날수 넘게 끊기면(상장폐지·긴 거래정지) 뺀다
LIVE = ("진행", "쉬는 중", "시세 없음")
WAS = {"P": "픽", "C": "통과", "W": "관심", "N": "다음 순위", "B": "기준 미달"}
EP = "EP 당일"
# 시작한 날의 분류별 과거 4년 결과 (research/trend-start-2026-12, 실패한 시작 포함 6,160건):
# [추세 중 +20% 를 넘긴 비율 %, 추세가 깨질 때까지 들었을 때 가운데값 %, 평균 %]
PAST = {"통과": (34, -3, 4), "손절폭": (43, -9, 2), "과열": (38, -13, -3), "52주 고점": (30, -11, -5), EP: (30, -13, -5)}


def past_of(was: str, why: str, setup: str) -> dict | None:
    k = "통과" if was in ("픽", "관심") else next((k for k in ("52주 고점", "과열", "손절폭") if k in why), EP if setup.startswith(EP) else "")
    return {"kind": k, "big": PAST[k][0], "mid": PAST[k][1], "avg": PAST[k][2]} if k else None



def _starts(site: Path, date: str) -> dict[str, list[dict]]:
    """추세가 시작될 수 있는 날들: 돌파 장부 전부 + 눌림 픽."""
    out: dict[str, dict[str, dict]] = {}

    def add(s: dict) -> None:
        old = out.setdefault(s["code"], {}).get(s["date"])
        # 같은 날 여럿이면 돌파선이 있는 것 우선, 그중 높은 돌파선
        if old is None or (old["setup"] == EP, -old["pivot"]) > (s["setup"] == EP, -s["pivot"]):
            out[s["code"]][s["date"]] = s

    for f in sorted((site / "ledger" / "bf").glob("*.csv.gz")):
        if f.name[:10] >= date:
            continue
        for b in read(f):
            if b["pivot"] and b["close"]:
                add({k: b[k] for k in ("code", "name", "market", "date", "why")} | {
                    "setup": b["setup"].replace(" 돌파", ""), "pivot": float(b["pivot"]), "at": float(b["close"]), "was": WAS.get(b["status"], "")})
    for f in sorted((site / "reports").glob("20*.json")):
        if f.stem >= date:
            continue
        for s in json.loads(f.read_text()).get("picks") or []:
            r = s.get("risk") or {}
            if s.get("action") == "눌림" and r.get("entry") and s.get("close"):
                add({"code": s["code"], "name": s["name"], "market": s.get("market", ""), "date": f.stem, "why": "", "was": "픽",
                     "setup": s.get("main_setup") or "눌림", "pivot": float(r["entry"]), "at": float(s["close"])})
    return {c: [v[d] for d in sorted(v)] for c, v in out.items()}


def today(bo: dict, prices: dict, meta: dict, report: dict, why: dict, alive: set) -> list[dict]:
    """오늘 돌파·급등으로 새로 시작한 추세 (이미 이어지던 추세의 또 다른 돌파는 뺌). 픽이 아닌 이유도 같이.
    bo: scan.analyse 가 거르기 전에 모은 돌파, alive: 어제까지 살아 있던 추세 코드."""
    st = {x["code"]: k for k, key in (("N", "near"), ("B", "below"), ("W", "watch"), ("P", "picks")) for x in report.get(key) or []}
    below = {x["code"]: ", ".join(x.get("reasons") or []) for x in report.get("below") or []}
    rows = []
    for code, bos in bo.items():
        df = prices.get(code)
        if code in alive or not bos or df is None or df.index[-1] != pd.Timestamp(report["date"]):
            continue
        b = min(bos, key=lambda x: (x["setup"].startswith(EP), -x["pivot"]))
        P = Prep(df)
        ref, _ = _run(P, len(df) - 1)
        c, was = float(P.c[-1]), WAS.get(st.get(code, ""), "")
        v50 = float(df["volume"].iloc[-51:-1].mean())
        rows.append({"code": code, "name": meta[code]["name"], "market": meta[code]["market"], "setup": b["setup"].replace(" 돌파", ""),
                     "pivot": round(b["pivot"]), "close": round(c), "chg": round((c / float(P.c[-2]) - 1) * 100, 1),
                     "vol_x": round(float(df["volume"].iloc[-1]) / v50, 1) if v50 else None, "base": round(ref),
                     "base_gap": round((ref / c - 1) * 100, 1), "was": was,
                     "why": "" if was in ("픽", "관심") else below.get(code) or why.get(code, "")})
        rows[-1]["past"] = past_of(was, rows[-1]["why"], b["setup"])
    order = {"픽": 0, "관심": 1, "다음 순위": 2, "기준 미달": 3}
    return sorted(rows, key=lambda x: (order.get(x["was"], 4), -x["chg"]))


def _run(P: Prep, i: int, base: float | None = None) -> tuple[float, int | None]:
    """i 에서 시작한 추세의 (지금 기준 저점, 끝난 위치 또는 None)."""
    ref = P.sw[i] if base is None else base
    if np.isnan(ref):                                    # 확정된 저점이 아직 없으면 직전 20봉 최저가
        ref = float(P.l[max(0, i - 19):i + 1].min())
    for k in range(i + 1, len(P.c)):
        if not np.isnan(P.sw[k]):
            ref = max(ref, P.sw[k])
        if P.c[k] < ref:
            return float(ref), k
    return float(ref), None


def _volume(df: pd.DataFrame) -> str:
    """마름: 최근 5일 평균이 50일 평균의 절반 이하 / 다시 붙음: 최근 10일 안에 말랐다가 오늘 1.5배 이상으로 오름."""
    v = df["volume"]
    if len(v) < 65:
        return ""
    avg = v.rolling(50).mean().shift(1)
    dry = (v.rolling(5).mean() <= avg * DRY).iloc[-11:]
    up = df["close"].iloc[-1] > df["close"].iloc[-2]
    if dry.iloc[:-1].any() and v.iloc[-1] >= avg.iloc[-1] * C.BREAKOUT_VOL and up:
        return "다시 붙음"
    return "마름" if dry.iloc[-1] else ""


def _row(s: dict, df: pd.DataFrame, P: Prep, i: int | None, ref: float, end: int | None, times: int, days: int) -> dict:
    k = len(P.c) - 1 if end is None else end
    c, pv, ma = float(P.c[k]), s["pivot"], float(P.ma10[k])
    first = 0 if i is None else i
    top = max(float(P.h[first:k + 1].max()), s.get("top") or 0)
    state = "끝남" if end is not None else "진행" if c >= ma and c >= pv else "쉬는 중"
    return {"code": s["code"], "name": s["name"], "market": s["market"], "state": state, "date": s["date"], "days": days,
            "setup": s["setup"], "pivot": round(pv), "times": times, "close": round(c), "close_date": P.idx[k].strftime("%Y-%m-%d"),
            "gain": round((c / pv - 1) * 100, 1), "top": round(top), "from_top": round((c / top - 1) * 100, 1),
            "base": round(ref), "base_gap": round((ref / c - 1) * 100, 1),
            "vol": _volume(df.iloc[:k + 1]), "was": s["was"], "why": s["why"]}


def _previous(site: Path, date: str) -> tuple[str, dict[str, dict]]:
    ds = sorted(f.stem for f in (site / "reports").glob("20*.json") if f.stem < date)
    if not ds:
        return "", {}
    rep = json.loads((site / "reports" / f"{ds[-1]}.json").read_text())
    return ds[-1], {g["code"]: g for g in rep.get("going") or [] if g.get("state") in LIVE}


def _reasons(site: Path, rows: list[dict]) -> None:
    """'기준 미달'이던 종목의 빠진 이유는 그날 결과 파일에 있다."""
    memo: dict[str, dict] = {}
    for x in rows:
        if x["was"] == "기준 미달" and not x["why"]:
            if x["date"] not in memo:
                f = site / "reports" / f"{x['date']}.json"
                memo[x["date"]] = {b["code"]: ", ".join(b.get("reasons") or []) for b in json.loads(f.read_text()).get("below") or []} \
                    if f.exists() else {}
            x["why"] = memo[x["date"]].get(x["code"], "")


def going(site: Path, prices: dict, date: str) -> list[dict]:
    """date 스캔 기준. 살아 있는 추세 전부 + 직전 스캔 뒤에 끝난 것."""
    now = pd.Timestamp(date)
    last, prev = _previous(site, date)
    starts = _starts(site, date)
    rows = []
    for code in sorted(starts.keys() | prev.keys()):
        df, old = prices.get(code), prev.get(code)
        df = None if df is None else df[df.index <= now]
        if df is None or len(df) < 20:
            if old and (now - pd.Timestamp(old["close_date"])).days <= STALE:
                rows.append(old | {"state": "시세 없음"})     # 조용히 사라지지 않게
            continue
        P = Prep(df)
        cur = None                                       # (시작, 위치, 기준 저점, 끝, 횟수)
        if old and pd.Timestamp(old["date"]) < df.index[0]:      # 받은 일봉보다 오래된 추세는 어제 기록에서 이어감
            j = int(df.index.searchsorted(pd.Timestamp(old["close_date"]), side="right")) - 1
            if j >= 0:
                k = float(P.c[j]) / old["close"]
                k = k if abs(k - 1) > 0.03 else 1
                s = old | {"pivot": old["pivot"] * k, "top": old["top"] * k}
                ref, end = _run(P, j, old["base"] * k)
                cur = [s, None, ref, end, old["times"], old["days"] + (len(P.c) - 1 if end is None else end) - j]
        for s in starts.get(code, []):
            ts = pd.Timestamp(s["date"])
            if ts not in df.index:
                continue
            i = df.index.get_loc(ts)
            if cur and (cur[3] is None or cur[3] > i):
                if cur[1] is not None or s["date"] > old["close_date"]:
                    cur[4] += 1                          # 같은 추세 안에서 또 돌파
                continue
            k = float(P.c[i]) / s["at"]                  # 그 뒤 액면분할·증자면 돌파선도 같은 비율로
            s = s | {"pivot": s["pivot"] * (k if abs(k - 1) > 0.03 else 1)}
            ref, end = _run(P, i)
            cur = [s, i, ref, end, 1, (len(P.c) - 1 if end is None else end) - i]
        if cur is None or cur[5] < 1:
            continue
        s, i, ref, end, times, days = cur
        if end is not None and P.idx[end].strftime("%Y-%m-%d") <= last:
            continue
        x = _row(s, df, P, i, ref, end, times, days)
        gap = (now - df.index[-1]).days
        if end is None and gap:
            if gap > STALE:
                continue
            x["state"] = "시세 없음"
        rows.append(x)
    _reasons(site, rows)
    order = {"진행": 0, "쉬는 중": 1, "시세 없음": 2, "끝남": 3}
    return sorted(rows, key=lambda x: (order[x["state"]], -x["gain"]))
