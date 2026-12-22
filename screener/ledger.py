"""신호 기록 (전략 검증용). 세 겹으로 나눠 쌓는다:

  재료  ledger/f/DATE.csv.gz  스캔한 전 종목의 그날 숫자 + 그날 판정(전략 버전과 함께). 한 번 쓰면 안 바꿈.
  결과  ledger/o/DATE.csv.gz  그날 종가 기준 이후 수익률 (다음 날 시가, 1·5·10·20일 종가, 20일 안 최고가·최저가).
                              20거래일이 지나면 한 번 씀.
  판정  재료의 status/score/kinds 칸은 그날 버전의 의견일 뿐. 규칙이 바뀌면 재료 숫자로 과거를 다시 판정한다
        (tools/ledger.py 로 전부 읽어 한 표로).

재료 숫자는 가격만으로 다시 만들 수 있게 일봉에서 계산한다. 과거 날짜는 일봉을 그날까지 잘라 같은 함수로 채운다.
"""
from __future__ import annotations

import csv
import gzip
import io
import json
from pathlib import Path

import pandas as pd

from .groups import DETAIL_KEYS, detail_row

HORIZONS = (1, 5, 10, 20)
FWD = max(HORIZONS)
F_COLS = (["date", "code", "name", "market", "ver", "status", "why", "score", "kinds", "leader", "tt", "group", "regime"]
          + DETAIL_KEYS + ["rs", "from_high"])
O_COLS = ["date", "code", "o1"] + [f"r{h}" for h in HORIZONS] + ["hi20", "lo20"]
STATUS = (("N", "near"), ("B", "below"), ("W", "watch"), ("P", "picks"))   # 뒤가 우선


def _write(path: Path, cols: list, rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(cols)
    w.writerows(rows)
    with gzip.open(path, "wt", encoding="utf-8", compresslevel=9) as f:
        f.write(buf.getvalue())


def _num(x):
    if x is None:
        return ""
    if isinstance(x, float):
        return "" if x != x else (round(x, 2) if abs(x) < 1e6 else round(x))
    return x


def tt_count(o: dict) -> int | None:
    """트렌드 템플릿 8조건 통과 수 (evidence.trend_items 와 같은 규칙, RS 포함)."""
    try:
        l = o["close"]
        ok = [l > o["ma150"] and l > o["ma200"], o["ma150"] > o["ma200"], o["ma200"] > o["ma200_1m"],
              o["ma50"] > o["ma150"] and o["ma50"] > o["ma200"], l > o["ma50"], l >= o["lo52"] * 1.3,
              l >= o["hi52"] * 0.75, o["rs"] is not None and o["rs"] >= 70]
        return sum(bool(x) for x in ok)
    except TypeError:
        return None


def feature_rows(date: str, frames: dict, rs: dict, report: dict | None, meta: dict, why: dict,
                 groups: dict, liquid: set | None) -> list:
    """frames: code → 그날까지의 일봉 (마지막 봉이 date). report: 그날 리포트 (없으면 판정 칸 비움)."""
    st, info = {}, {}
    for k, key in STATUS:
        for s in (report or {}).get(key) or []:
            st[s["code"]] = k
            kinds = s.get("kinds") or sorted({x.get("kind") if isinstance(x, dict) else str(x)
                                              for x in s.get("setups") or []} - {None, ""})
            sc = s.get("score")
            sc = sc.get("total") if isinstance(sc, dict) else sc       # 픽은 {total, grade}, 관심·다음 순위는 숫자
            info[s["code"]] = (sc, "|".join(kinds), s.get("leader"))
    reg = (report or {}).get("regime") or {}
    ver = (report or {}).get("strategy_version", "")
    rows = []
    for code, d in frames.items():
        try:
            vals = detail_row(d)
        except Exception:  # noqa: BLE001
            continue
        o = dict(zip(DETAIL_KEYS, vals)); o["rs"] = rs.get(code)
        m = meta.get(code, {})
        if report is None:
            s = "?"                                   # 그날 리포트 없음 → 판정 모름 (목록 밖과 구분)
        else:
            s = st.get(code, "" if liquid is None or code in liquid else "L")
        score, kinds, leader = info.get(code, (None, "", None))
        fh = round((o["close"] / o["hi52"] - 1) * 100, 1) if o["close"] and o["hi52"] else None
        rows.append([date, code, m.get("name", ""), m.get("market", ""), ver, s, why.get(code, "") if s == "" else "",
                     score, kinds, "" if leader is None else int(bool(leader)), tt_count(o), groups.get(code, ""),
                     (reg.get(m.get("market")) or {}).get("state", "")] + vals + [o["rs"], fh])
    return [[_num(x) for x in r] for r in rows]


def outcome_rows(date: str, live: dict) -> list | None:
    """date 종가 기준 이후 결과. FWD 거래일이 아직 안 지났으면 None."""
    rows, ready = [], False
    ts = pd.Timestamp(date)
    for code, d in live.items():
        if ts not in d.index:
            continue
        i = d.index.get_loc(ts)
        after = d.iloc[i + 1:i + 1 + FWD]
        if len(after) < FWD:
            continue
        ready = True
        c0 = float(d["close"].iloc[i])
        if not c0:
            continue
        r = lambda x: round((float(x) / c0 - 1) * 100, 2)  # noqa: E731
        rows.append([date, code, r(after["open"].iloc[0])] + [r(after["close"].iloc[h - 1]) for h in HORIZONS]
                    + [r(after["high"].max()), r(after["low"].min())])
    return rows if ready else None


def run(out: Path, live: dict, rs: dict, report: dict, meta: dict, why: dict, groups: dict, liquid: set,
        rs_fn=None) -> dict:
    """오늘 재료를 쓰고, 재료는 있는데 결과가 없는 날 중 20거래일 지난 날의 결과를 쓴다.
    재료가 없는 지난 스캔 날짜(dates.json)는 일봉을 그날까지 잘라 채운다 (rs_fn: frames → rs dict)."""
    base = out / "ledger"
    date = report["date"]
    done = {"f": [], "o": [], "back": []}
    fp = base / "f" / f"{date}.csv.gz"
    _write(fp, F_COLS, feature_rows(date, live, rs, report, meta, why, groups, liquid))
    done["f"].append(date)
    try:
        dates = json.loads((out / "dates.json").read_text())
    except Exception:  # noqa: BLE001
        dates = []
    for d in dates:
        if d == date or (base / "f" / f"{d}.csv.gz").exists():
            continue
        ts = pd.Timestamp(d)
        frames = {k: v.loc[:ts] for k, v in live.items() if ts in v.index}
        if not frames:
            continue
        try:
            rep = json.loads((out / "reports" / f"{d}.json").read_text())
        except Exception:  # noqa: BLE001
            rep = None
        prs = rs_fn(frames) if rs_fn else {}
        _write(base / "f" / f"{d}.csv.gz", F_COLS, feature_rows(d, frames, prs, rep, meta, {}, groups, None))
        done["back"].append(d)
    for f in sorted((base / "f").glob("20*.csv.gz")):
        d = f.name[:10]
        if (base / "o" / f"{d}.csv.gz").exists():
            continue
        rows = outcome_rows(d, live)
        if rows is not None:
            _write(base / "o" / f"{d}.csv.gz", O_COLS, rows)
            done["o"].append(d)
    return done
