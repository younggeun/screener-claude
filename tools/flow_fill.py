"""이미 올라간 levels/latest.json 에 흐름(flow) 칸만 덧붙인다. 스캔을 다시 돌리지 않는다: 기존 값·날짜는 그대로, 알림 없음.
시세는 그날 스캔이 저장한 일봉 캐시. 다른 등급에 없는 흐름 종목만 새로 넣는다.  python -m tools.flow_fill 옛파일 캐시 나갈폴더"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

from screener import data, levels as L, wide


def fill(doc: dict, rows: list[dict], frames: dict) -> dict:
    new = copy.deepcopy(doc)
    n = 0
    for x in rows:
        if x["code"] not in new["stocks"]:
            n += 1
            new["stocks"][x["code"]] = L.stock_entry(L.FLOW_TIER, n, x, frames[x["code"]], {})
        new["stocks"][x["code"]]["flow"] = L.flow_entry(x)
    return new


def same(old: dict, new: dict) -> bool:
    """flow 를 빼면 옛 파일과 똑같은가."""
    k = copy.deepcopy(new)
    k["stocks"] = {c: {a: b for a, b in v.items() if a != "flow"} for c, v in k["stocks"].items() if v["tier"] != L.FLOW_TIER}
    return json.dumps(k, ensure_ascii=False) == json.dumps(old, ensure_ascii=False)


def main(src: str, cache: str, out: str) -> None:
    doc = json.loads(Path(src).read_text())
    assert not any("flow" in v for v in doc["stocks"].values()), "이미 flow 가 있음"
    live = data.load_cache(Path(cache))
    u = data.universe()
    meta = {c: {"name": n, "market": m} for c, n, m in zip(u["code"], u["name"], u["market"])}
    live = {k: d for k, d in live.items() if k in meta and str(d.index[-1].date()) == doc["date"]}
    diff = [(c, v["close"], round(float(live[c]["close"].iloc[-1]))) for c, v in doc["stocks"].items() if c in live and abs(v["close"] - live[c]["close"].iloc[-1]) >= 1]
    miss = [c for c in doc["stocks"] if c not in live]
    print("CHK|시세 종목", len(live), "종가 다름", diff[:10], len(diff), "시세 없음", miss)
    assert not diff
    rows, _ = wide.build(live, meta, doc["date"], {})
    codes = [x["code"] for x in rows if x["code"] not in doc["stocks"]]
    frames, st = L.long_bars(Path(tempfile.mkdtemp()) / "l.pkl.gz", codes, live, doc["date"], lambda c, n: data.ohlcv_long(c, n)[0])
    new = fill(doc, rows, frames)
    assert same(doc, new) and 20 <= len(rows) <= 120 and st["failed"] == 0, (len(rows), st)
    L.write(Path(out), new)
    print("CHK|flow", len(rows), dict(Counter(x["st"] for x in rows)), "새로 넣은 종목", [meta[c]["name"] for c in codes], "전체", len(new["stocks"]))


if __name__ == "__main__":
    main(*sys.argv[1:4])
