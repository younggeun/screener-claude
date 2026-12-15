"""세 판 공정 비교 (중립 평가기).

규칙 (세 판 모두 똑같이):
- 각 판이 그날 '새로 돌파/진입'으로 내놓은 종목 중 자기 점수 상위 5개
  · 뮤즈판: breakout_date == 스캔일인 돌파완료, scan_score 순. 손절 = 피벗 × 0.92 (뮤즈 규칙)
  · GPT판: freshBreakout, score.total 순. 손절 = 피벗 × 0.92 (GPT 규칙)
  · Claude판: 그날 arena 목록 (시장 국면이 '방어'면 0개 = 현금)
- 다음 거래일 시가 진입. 시가가 이미 손절가 이하면 진입 취소.
- 손절폭이 8%를 넘으면 진입가 -8%로 맞춘다 (같은 최대 손실).
- 장중 저가가 손절가에 닿으면 손절가(갭하락이면 시가)에 청산, 아니면 5·10·20거래일 종가 청산.
- 가격은 모두 같은 출처(이 스캐너의 일봉 캐시). 수수료·세금 제외.
- 실제 승률(맨 위 표): 같은 진입·손절로, 손절가보다 +2R(진입가에서 손절폭의 2배 위)에 먼저 닿으면 승.
  20거래일 안에 둘 다 안 닿으면 승 아님. 같은 날 둘 다 닿으면 손절로 친다. 오늘 픽 승률과 같은 규칙.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd
import requests

from . import config as C
from . import data
from . import track

MUSE = "https://raw.githubusercontent.com/younggeun/screener-reports-muse/main/scans/{d}/results.csv"
GPT_DATES = "https://raw.githubusercontent.com/younggeun/stock-scan-reports/main/dates.json"
GPT = "https://raw.githubusercontent.com/younggeun/stock-scan-reports/main/reports/{d}.summary.json"


def muse_picks(date: str) -> list[dict] | None:
    r = requests.get(MUSE.format(d=date.replace("-", "")), timeout=30)
    if r.status_code != 200:
        return None
    df = pd.read_csv(io.StringIO(r.text), dtype={"code": str, "breakout_date": str, "session_date": str})
    df = df[(df["signal"] == "돌파완료") & (df["breakout_date"] == df["session_date"])]
    df = df.sort_values("scan_score", ascending=False).head(C.ARENA_TOP)
    return [{"code": x.code, "name": x.name, "stop": float(x.breakout_pivot if pd.notna(x.breakout_pivot) else x.pivot) * 0.92,
             "score": x.scan_score} for x in df.itertuples()]


def gpt_picks(date: str) -> list[dict] | None:
    r = requests.get(GPT.format(d=date), timeout=30)
    if r.status_code != 200:
        return None
    rows = [s for s in r.json()["stocks"] if s.get("freshBreakout")]
    rows.sort(key=lambda s: s["score"]["total"], reverse=True)
    out = []
    for s in rows[:C.ARENA_TOP]:
        pivot = s["close"] / (1 + s["distance"] / 100)
        out.append({"code": s["stock"]["ticker"], "name": s["stock"]["name"], "stop": pivot * 0.92,
                    "score": s["score"]["total"]})
    return out


def simulate(df: pd.DataFrame, date: str, stop: float, h: int) -> dict | None:
    """date 종가 신호 → 다음 봉 시가 진입. 완료 안 됐으면 None(대기)."""
    after = df[df.index > pd.Timestamp(date)]
    if len(after) < 1:
        return None
    entry = float(after["open"].iloc[0])
    if entry <= stop:
        return {"status": "취소"}
    stop = max(stop, entry * (1 - C.MAX_STOP_PCT / 100))
    r_unit = entry - stop
    for i in range(min(h, len(after))):
        bar = after.iloc[i]
        if bar["low"] <= stop:
            px = min(stop, float(bar["open"])) if i > 0 else stop
            ret = (px / entry - 1) * 100
            return {"status": "완료", "ret": ret, "r": (px - entry) / r_unit, "stopped": True}
    if len(after) < h:
        return None
    px = float(after["close"].iloc[h - 1])
    return {"status": "완료", "ret": (px / entry - 1) * 100, "r": (px - entry) / r_unit, "stopped": False}


def metrics(results: list[dict]) -> dict:
    done = [x for x in results if x and x["status"] == "완료"]
    if not done:
        return {"n": 0}
    rets = pd.Series([x["ret"] for x in done]); rs = pd.Series([x["r"] for x in done])
    gain, loss = rets[rets > 0].sum(), -rets[rets < 0].sum()
    return {"n": len(done), "win_rate": round(float((rets > 0).mean() * 100), 1),
            "avg_ret": round(float(rets.mean()), 2), "median_ret": round(float(rets.median()), 2),
            "avg_r": round(float(rs.mean()), 2), "profit_factor": round(float(gain / loss), 2) if loss else None,
            "stop_rate": round(100 * sum(x["stopped"] for x in done) / len(done), 1),
            "small_sample": len(done) < 30}


def live(df: pd.DataFrame | None, date: str, stop: float) -> dict:
    """실제 승률 규칙 (track.follow 와 같음). 손절폭은 다음 날 시가 기준 최대 8%."""
    if df is not None:
        after = df[df.index > pd.Timestamp(date)]
        if len(after):
            stop = max(stop, float(after["open"].iloc[0]) * (1 - C.MAX_STOP_PCT / 100))
    return track.follow(df, date, "돌파", 0.0, stop)


def update(site: Path, cache: Path, claude_report: dict, prices: dict | None = None) -> dict:
    """오늘 세 판의 픽을 기록하고, 지난 픽 전체를 다시 채점해 site/arena.json 을 쓴다."""
    log_p = site / "arena-picks.json"
    log = json.loads(log_p.read_text()) if log_p.exists() else {}
    d = claude_report["date"]
    day = log.setdefault(d, {})
    day["claude"] = [{"code": x["code"], "name": x["name"], "stop": x["stop"], "score": x["score"],
                      "methods": x["methods"]} for x in claude_report["arena"]]
    # 다른 판은 우리보다 늦게 올라올 수 있으니 최근 5개 날짜는 빠진 판을 다시 받아 본다.
    for past in sorted(log)[-5:]:
        for name, fn in (("muse", muse_picks), ("gpt", gpt_picks)):
            if name not in log[past]:
                try:
                    p = fn(past)
                    if p is not None:
                        log[past][name] = p
                except Exception as e:  # noqa: BLE001
                    print(f"[arena] {name} {past} {e}")
    log_p.write_text(json.dumps(log, ensure_ascii=False))

    prices = prices if prices is not None else data.load_cache(cache)
    win2r = {who: track.stats([live(prices.get(p["code"]), date, p["stop"])
                               for date, picks in log.items() for p in picks.get(who, [])])
             for who in ("claude", "muse", "gpt")}
    table: dict = {}
    for who in ("claude", "muse", "gpt"):
        table[who] = {}
        for h in C.HORIZONS:
            res, pending = [], 0
            for date, picks in log.items():
                for p in picks.get(who, []):
                    df = prices.get(p["code"])
                    r = simulate(df, date, p["stop"], h) if df is not None else None
                    if r is None:
                        pending += 1
                    res.append(r)
            table[who][h] = metrics(res) | {"pending": pending}
    # Claude판 방법별 성과 (10거래일)
    by_method = {}
    for m in C.METHODS:
        res = []
        for date, picks in log.items():
            for p in picks.get("claude", []):
                if m in p.get("methods", []) and p["code"] in prices:
                    res.append(simulate(prices[p["code"]], date, p["stop"], 10))
        by_method[m] = metrics(res)
    days = {who: sum(1 for x in log.values() if who in x) for who in ("claude", "muse", "gpt")}
    cash_days = sum(1 for x in log.values() if "claude" in x and not x["claude"])
    out = {"updated": d, "rules": __doc__.strip(), "win2r": win2r, "table": table, "claude_by_method": by_method,
           "days": days, "claude_cash_days": cash_days}
    (site / "arena.json").write_text(json.dumps(out, ensure_ascii=False))
    return out
