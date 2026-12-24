"""돌파 후 지속: 최근 20거래일 안에 돌파했고, 그 뒤 종가가 한 번도 돌파선 아래로 내려가지 않았으며, 지금 10일선 위인 종목.

돌파 장부(ledger/bf)에서 고르므로 픽이 아니었던 것(기준에 걸려 빠진 것)도 들어간다. 지켜보는 목록이고 매수 신호가 아니다:
과거 4년에서 다음 날 돌파선을 지킨 종목이 못 지킨 종목보다 더 오르지는 않았다 (픽 선정·점수에는 쓰지 않음).
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from .breakouts import read

WINDOW = 20         # 거래일
NEAR_MA10 = 2.0     # 저가가 10일선 +2% 안까지 내려왔고 종가는 10일선 위 = 눌림 자리
MAX_ROWS = 60
WAS = {"P": "픽", "C": "통과", "W": "관심", "N": "다음 순위", "B": "기준 미달"}


def _row(b: dict, df: pd.DataFrame) -> dict | None:
    ts = pd.Timestamp(b["date"])
    if ts not in df.index or not b["pivot"] or not b["close"]:
        return None
    i = df.index.get_loc(ts)
    after = df.iloc[i + 1:]
    if after.empty or len(after) > WINDOW:
        return None
    k = float(df["close"].iloc[i]) / float(b["close"])        # 돌파 뒤 액면분할·증자면 돌파선도 같은 비율로
    pivot = float(b["pivot"]) * (k if abs(k - 1) > 0.03 else 1)
    c = float(df["close"].iloc[-1])
    ma10 = float(df["close"].iloc[-10:].mean())
    if (after["close"] < pivot).any() or c < ma10:
        return None
    top = float(df["high"].iloc[i:].max())
    vol50 = float(df["volume"].iloc[-51:-1].mean())
    return {"code": b["code"], "name": b["name"], "market": b["market"], "date": b["date"], "days": len(after),
            "setup": b["setup"].replace(" 돌파", ""), "pivot": round(pivot), "close": round(c),
            "gain": round((c / pivot - 1) * 100, 1), "from_top": round((c / top - 1) * 100, 1),
            "ma10": round(ma10), "ma10_gap": round((c / ma10 - 1) * 100, 1),
            "pull": bool(len(after) >= 2 and float(df["low"].iloc[-1]) <= ma10 * (1 + NEAR_MA10 / 100)),
            "vol_x": round(float(df["volume"].iloc[-1]) / vol50, 2) if vol50 else None,
            "was": WAS.get(b["status"], ""), "why": b["why"] if b["status"] in ("", "B") else ""}


def _reasons(site: Path, date: str) -> dict[str, str]:
    """그날 '기준 미달'에 적힌 빠진 이유 (장부에는 목록 밖 종목의 이유만 있음)."""
    f = site / "reports" / f"{date}.json"
    if not f.exists():
        return {}
    return {x["code"]: ", ".join(x.get("reasons") or []) for x in json.loads(f.read_text()).get("below") or []}


def going(site: Path, prices: dict, date: str) -> list[dict]:
    """date 스캔 기준. 같은 종목이 여러 번 돌파했으면 지금까지 지켜진 가장 이른 돌파 하나 + 돌파 횟수(times)."""
    now = pd.Timestamp(date)
    since = (now - pd.Timedelta(days=WINDOW * 2)).strftime("%Y-%m-%d")
    seen: dict[str, dict] = {}
    days: dict[str, set] = {}
    for f in sorted((site / "ledger" / "bf").glob("*.csv.gz")):
        if not since <= f.name[:10] < date:
            continue
        why = _reasons(site, f.name[:10])
        for b in read(f):
            if b["setup"].startswith("EP 당일"):          # 급등 당일 종가가 기준이라 '넘어선 돌파선'이 없음
                continue
            b["why"] = b["why"] or why.get(b["code"], "")
            df = prices.get(b["code"])
            df = None if df is None else df[df.index <= now]
            if df is None or len(df) < 60 or df.index[-1] != now:
                continue
            x = _row(b, df)
            if x:
                days.setdefault(x["code"], set()).add(x["date"])
                old = seen.get(x["code"])
                if old is None or (old["date"] == x["date"] and x["pivot"] > old["pivot"]):
                    seen[x["code"]] = x
    rows = [x | {"times": len(days[c])} for c, x in seen.items()]
    return sorted(rows, key=lambda x: (not x["pull"], -x["gain"]))[:MAX_ROWS]
