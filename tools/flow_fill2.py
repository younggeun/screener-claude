"""일회용: 이미 올라간 스캔 결과에 새 흐름 목록만 채운다 (사이트 리포트의 wide·strong·thin, snap/wide.json, 차트 levels 의 flow).
스캔을 다시 돌리지 않음: 픽·기록·날짜는 그대로, 알림 없음. 시세는 그날 스캔이 저장한 일봉 캐시.  python -m tools.flow_fill2 site 옛levels 캐시 나갈폴더 [날짜]"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

from screener import data, groups, levels as L, wide

KEYS = ("wide", "strong", "thin")
GONE = "이어지는 추세"


def fill(doc: dict, report: dict, entry) -> tuple[dict, list[str], list[str]]:
    """(새 levels, 새로 넣은 종목, 뺀 종목). 없앤 등급만 있던 종목은 흐름이면 등급을 바꾸고 아니면 뺀다."""
    flow, old, st = L.flow_of(report), doc["stocks"], {}
    for c, v in old.items():
        if v["tier"] not in (GONE, L.FLOW_TIER):
            st[c] = {k: x for k, x in copy.deepcopy(v).items() if k != "flow"}
    n = 0
    for c, x in flow.items():
        if c not in st:
            n += 1
            st[c] = {k: y for k, y in copy.deepcopy(old[c]).items() if k != "flow"} | {"tier": L.FLOW_TIER, "rank": n, "why": ""} if c in old else entry(n, x)
        st[c]["flow"] = L.flow_entry(x)
    return {**doc, "stocks": st}, [c for c in st if c not in old], [c for c in old if c not in st]


def same(old: dict, new: dict) -> bool:
    """없앤 등급·흐름 등급 말고는 flow 를 뺀 값이 모두 그대로인가."""
    z = lambda d: json.dumps({c: {a: b for a, b in v.items() if a != "flow"} for c, v in d["stocks"].items() if v["tier"] not in (GONE, L.FLOW_TIER)}, ensure_ascii=False)
    return z(old) == z(new) and {k: v for k, v in old.items() if k != "stocks"} == {k: v for k, v in new.items() if k != "stocks"}


def main(site: str, src: str, cache: str, out: str, date: str = "2026-12-24") -> None:
    site_, p = Path(site), Path(site) / "reports" / f"{date}.json"
    assert json.loads((site_ / "dates.json").read_text())[0] == date, "더 새 스캔이 있음"
    raw = p.read_text()
    rep, doc = json.loads(raw), json.loads(Path(src).read_text())
    assert rep["date"] == doc["date"] == date and not rep.get("wide"), "이미 채워졌거나 날짜가 다름"
    live, u = data.load_cache(Path(cache)), data.universe()
    meta = {c: {"name": n, "market": m} for c, n, m in zip(u["code"], u["name"], u["market"])}
    live = {k: d for k, d in live.items() if k in meta and str(d.index[-1].date()) == date}
    now = {x["code"]: x["close"] for k in ("picks", "watch", "near", "below") for x in rep.get(k) or []}
    diff = [(c, v, float(live[c]["close"].iloc[-1])) for c, v in now.items() if c not in live or abs(v - live[c]["close"].iloc[-1]) >= 1]
    print("CHK|시세 종목", len(live), "종가 다름", diff[:10], len(diff))
    assert not [d for d in diff], diff
    gm = groups.load_map(Path(cache).parent / "group_map.json") or {"groups": {}, "stocks": {}}
    w, s, t, bars = wide.build(live, meta, date, {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()}, [x["code"] for x in rep["near"]])
    new = {**rep, "wide": w, "strong": s, "thin": t}
    assert 60 <= len(w) <= 120 and 10 <= len(s) <= 40 and 30 <= len(t) <= 80, (len(w), len(s), len(t))
    text = json.dumps(new, ensure_ascii=False, default=str)
    back = json.loads(text)
    assert json.dumps({k: v for k, v in back.items() if k not in KEYS}) == json.dumps({k: v for k, v in rep.items() if k not in KEYS})
    add = [c for c in L.flow_of(back) if c not in doc["stocks"]]
    frames, st = L.long_bars(Path(tempfile.mkdtemp()) / "l.pkl.gz", add, live, date, lambda c, n: data.ohlcv_long(c, n)[0])
    assert st["failed"] == 0, st
    lv, inn, gone = fill(doc, back, lambda n, x: L.stock_entry(L.FLOW_TIER, n, x, frames[x["code"]], {}))
    assert same(doc, lv) and not any(v["tier"] == GONE for v in lv["stocks"].values())
    p.write_text(text)
    wide.write(site_, date, bars)
    L.write(Path(out), lv)
    print("CHK|흐름", len(w), dict(Counter(x["st"] for x in w)), "강한", len(s), "거래 적은", len(t), "새로", sum(x["new"] for x in w))
    print("CHK|차트 종목", len(doc["stocks"]), "→", len(lv["stocks"]), "넣음", len(inn), "뺌", len(gone), "flow", sum("flow" in v for v in lv["stocks"].values()), "year", sum("year" in v.get("flow", {}) for v in lv["stocks"].values()))
    print("CHK|확인", {x["name"]: x["st"] for x in w + s + t if x["name"] in ("RFHIC", "케이엠더블유", "미코", "지씨지놈", "SFA반도체", "지어소프트", "스피어")})


if __name__ == "__main__":
    main(*sys.argv[1:])
