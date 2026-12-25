"""돌파 장부: 셋업이 '돌파'로 잡힌 모든 종목(픽이든 탈락이든)을 그날 적고, 20거래일 뒤 결과를 붙인다.

  재료  ledger/bf/DATE.csv.gz  돌파 하나당 한 줄 (같은 종목이 셋업 둘로 돌파하면 두 줄). 한 번 쓰면 안 바꿈.
  결과  ledger/bo/DATE.csv.gz  같은 줄 순서·키(date, code, setup)로 20거래일 뒤 한 번 씀.

결과 규칙 (사이트·분석 공통)
- 진입: 다음 거래일 시가. 시가가 손절가 이하면 '취소'.
- 손절: 셋업 구조 손절(재료 stop 칸, 그대로 저장) ×0.995. 진입가 대비 8%를 넘거나 cap(EP)이면 −8%로 맞춤. 1R = 진입가 − 손절가.
- 유지: k일 뒤 종가가 돌파 기준선(pivot) 이상. fail_day = 기준선 아래로 처음 닫은 날 (20일 안에 없으면 빈칸).
- 먼저 닿기: 20거래일 안에 손절가와 +2R 중 먼저 닿은 쪽. 같은 날 둘 다면 손절. 둘 다 아니면 빈칸.
- 수익률은 비용(왕복 0.20%, 세금만) 뺀 값.
"""
from __future__ import annotations

import csv
import gzip
import io
from pathlib import Path

import pandas as pd

from . import config as C, patterns
from .costfix import COST
from .indicators import sma

FWD = 20
HOLD_K = (1, 3, 5, 10, 20)
F_COLS = ["date", "code", "name", "market", "ver", "src", "setup", "method", "dropped", "pivot", "stop", "cap", "close",
          "gap_pct", "stop_pct", "vol_x", "clv", "chg", "rs", "tt", "stage", "leader", "from_high", "adr20",
          "ma50_gap", "group", "group_tier", "regime", "size", "status", "why"]
O_COLS = (["date", "code", "setup", "entry", "cancel"] + [f"hold{k}" for k in HOLD_K] + [f"ret{k}" for k in HOLD_K]
          + ["fail_day", "first", "first_day", "mfe20", "mae20"])


def capture(raw: list[dict]) -> list[dict]:
    """analyse 안에서, 거르기 전 셋업 중 '돌파'만 (기준선·손절이 있는 것)."""
    out = []
    for x in raw:
        if x.get("kind") == "돌파" and x.get("pivot") is not None and x.get("stop"):
            out.append({"setup": x["setup"], "method": x["method"], "pivot": float(x["pivot"]),
                        "stop": float(x["stop"]), "cap": bool(x.get("cap_stop"))})
    return out


def stop_at(struct: float, entry: float) -> float:
    """구조 손절 → 실제 손절가 (진입가 대비 최대 8%)."""
    return max(struct * 0.995, entry * (1 - C.MAX_STOP_PCT / 100))


def _r(x, n=2):
    if x is None:
        return ""
    try:
        x = float(x)
    except (TypeError, ValueError):
        return x
    return "" if x != x else round(x, n)


def feature_rows(date: str, code: str, meta: dict, df: pd.DataFrame, bos: list[dict], *, rs=None, tt=None,
                 leader=None, group="", group_tier="", regime="", size=None, status="", why="", src="live") -> list:
    """df: 그날까지의 일봉 (마지막 봉 = date)."""
    c, v = df["close"], df["volume"]
    close = float(c.iloc[-1])
    vol50 = float(v.iloc[-51:-1].mean()) if len(v) > 51 else None
    rng = float(df["high"].iloc[-1] - df["low"].iloc[-1])
    clv = (close - float(df["low"].iloc[-1])) / rng if rng else 0.5
    hi252 = float(df["high"].iloc[-252:].max())
    adr20 = float(((df["high"] / df["low"] - 1) * 100).iloc[-20:].mean())
    ma50 = float(sma(c, 50).iloc[-1])
    if tt is None:
        tt = patterns.trend_template(df, rs)
    try:
        stage = patterns.stage(df)
    except Exception:  # noqa: BLE001
        stage = ""
    dropped_set = set(C.DROP_SETUPS)
    rows = []
    for b in bos:
        stop = stop_at(b["stop"], close)
        rows.append([date, code, meta.get("name", ""), meta.get("market", ""), C.STRATEGY_VERSION, src,
                     b["setup"], b["method"], int(b["setup"].replace(" (EP 후)", "") in dropped_set),
                     _r(b["pivot"], 0), _r(b["stop"], 0), int(b.get("cap", False)), _r(close, 0), _r((close / b["pivot"] - 1) * 100),
                     _r((1 - stop / close) * 100), _r(float(v.iloc[-1]) / vol50 if vol50 else None), _r(clv),
                     _r((close / float(c.iloc[-2]) - 1) * 100), "" if rs is None else int(rs), int(sum(tt)), stage,
                     "" if leader is None else int(bool(leader)), _r((close / hi252 - 1) * 100, 1), _r(adr20),
                     _r((close / ma50 - 1) * 100, 1), group, group_tier, regime, _r(size), status, why])
    return rows


def outcome_row(date: str, code: str, setup: str, pivot: float, struct: float, after: pd.DataFrame) -> list:
    """after: 신호 다음 거래일부터 FWD개 봉. struct: 구조 손절 (재료 stop 칸)."""
    entry = float(after["open"].iloc[0])
    stop = stop_at(struct, entry)
    if entry <= stop:
        return [date, code, setup, _r(entry, 0), 1] + [""] * (len(O_COLS) - 5)
    cl = after["close"].astype(float)
    hold = [int(cl.iloc[k - 1] >= pivot) for k in HOLD_K]
    ret = [_r((cl.iloc[k - 1] / entry - 1) * 100 - COST) for k in HOLD_K]
    below = [i + 1 for i, x in enumerate(cl) if x < pivot]
    risk = entry - stop
    tgt = entry + 2 * risk
    first, fday = "", ""
    for i, (_, bar) in enumerate(after.iterrows()):
        if bar["low"] <= stop:
            first, fday = "손절", i + 1
            break
        if bar["high"] >= tgt:
            first, fday = "2R", i + 1
            break
    return ([date, code, setup, _r(entry, 0), 0] + hold + ret + [below[0] if below else "", first, fday,
            _r((float(after["high"].max()) / entry - 1) * 100), _r((float(after["low"].min()) / entry - 1) * 100)])


# ---------------- 파일 ----------------
def write(path: Path, cols: list, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    w.writerows(rows)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=9) as f:
        f.write(buf.getvalue())


def read(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def outcomes_for(base: Path, live: dict) -> list[str]:
    """재료는 있고 결과가 없는 날 중 FWD 거래일이 지난 날의 결과를 쓴다."""
    done = []
    for fp in sorted((base / "bf").glob("*.csv.gz")):
        d = fp.name[:10]
        op = base / "bo" / fp.name
        if op.exists():
            continue
        ts = pd.Timestamp(d)
        rows, ready = [], False
        for r in read(fp):
            df = live.get(r["code"])
            if df is None or ts not in df.index:
                continue
            i = df.index.get_loc(ts)
            after = df.iloc[i + 1:i + 1 + FWD]
            if len(after) < FWD:
                continue
            ready = True
            if not r["stop"]:
                continue
            rows.append(outcome_row(d, r["code"], r["setup"], float(r["pivot"]), float(r["stop"]), after))
        if ready:
            write(op, O_COLS, rows)
            done.append(d)
    return done


def live_run(out: Path, live: dict, date: str, bo: dict, meta: dict, rs: dict, leaders: set, regimes: dict,
             report: dict, why: dict, groups: dict, gtier: dict) -> dict:
    """야간 스캔: 오늘 돌파 재료를 쓰고, 20거래일 지난 날의 결과를 쓴다."""
    st = {}
    for k, key in (("N", "near"), ("B", "below"), ("W", "watch"), ("P", "picks")):
        for s in report.get(key) or []:
            st[s["code"]] = k
    rows = []
    for code, bos in sorted(bo.items()):
        df = live.get(code)
        if df is None or not bos:
            continue
        m = meta.get(code, {})
        rg = regimes.get(m.get("market"), {})
        rows += feature_rows(date, code, m, df, bos, rs=rs.get(code), leader=code in leaders,
                             group=groups.get(code, ""), group_tier=gtier.get(code, ""), regime=rg.get("state", ""),
                             size=rg.get("size"), status=st.get(code, ""), why=why.get(code, "") if code not in st else "")
    base = out / "ledger"
    write(base / "bf" / f"{date}.csv.gz", F_COLS, rows)
    from .exits import exits_for
    return {"rows": len(rows), "outcomes": outcomes_for(base, live), "exits": exits_for(base, live)}
