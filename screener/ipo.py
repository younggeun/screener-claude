"""시장 탭의 신규상장 칸: 상장 60거래일 안이고 거래가 충분한 종목을 첫날 고가·종가로 나눠 보여 준다. 픽·흐름과 무관하고 매수 신호가 아니다.

60일이 지나면 첫날 종가 위에 있는 종목이 거의 없어서(12/29: 52개 중 2개) 그 뒤는 안 본다. 묶음은 보기 좋게 나눈 것이고 수익을 재 본 규칙이 아니다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import config as C

DAYS = 60
ST = ("첫날 고가 돌파", "버티는 중", "나머지")
_num = lambda x: round(x) if x >= 100 else round(x, 2)  # noqa: E731


def build(live: dict, meta: dict, date: str, gname: dict, ipo: set[str]) -> tuple[list[dict], dict]:
    """(종목: 묶음 순, 그 안에서 거래대금 큰 순 · 작은 차트용 봉). live 에는 새로 상장한 종목까지 들어 있어야 함."""
    rows, bars = [], {}
    for k in ipo & live.keys():
        d = live[k]
        d = d[d["volume"] > 0]
        if not 1 <= len(d) <= DAYS or d.index[-1] != pd.Timestamp(date):
            continue
        val = float((d["close"] * d["volume"]).iloc[-20:].mean())
        if val < (C.LIQ_KOSPI if meta[k]["market"] == "KOSPI" else C.LIQ_KOSDAQ):
            continue
        c, h1, c1 = float(d["close"].iloc[-1]), float(d["high"].iloc[0]), float(d["close"].iloc[0])
        rows.append({"code": k, "name": meta[k]["name"], "st": ST[0] if c > h1 else ST[1] if c >= c1 else ST[2], "days": len(d),
                     "h1": _num(h1), "c1": _num(c1), "hi": _num(float(d["high"].max())), "close": _num(c),
                     "change_pct": round((c / float(d["close"].iloc[-2]) - 1) * 100, 1) if len(d) > 1 else None,
                     "value_eok": round(val / 1e8), "group": gname.get(k, "")})
        bars[k] = [[_num(float(x)) for x in b] for b in d[["open", "high", "low", "close"]].to_numpy()]
    return sorted(rows, key=lambda x: (ST.index(x["st"]), -x["value_eok"], x["code"])), bars


def write(out: Path, date: str, rows: list[dict], bars: dict) -> None:
    """목록은 날마다 남기고(4KB), 봉은 가장 최근 하루치만 덮어쓴다."""
    for f, x in ((out / "ipo" / f"{date}.json", {"date": date, "rows": rows}), (out / "snap" / "ipo.json", {"date": date, "b": bars})):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
