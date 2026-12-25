"""일회용: 이미 올라간 12/24 결과에 흐름 목록의 시총(mcap_eok)과 지난 픽(past)만 채우고, 차트 levels 에 지난 픽을 반영한다. 픽·기록·날짜는 그대로, 알림 없음.
python -m tools.past_fill site 옛levels 캐시 나갈폴더 [날짜]"""
from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

from screener import data, levels as L, track
from screener.scan import _mcap

OLD = "이어지는 픽"
ROWS = ("wide", "strong", "thin")


def bare(rep: dict) -> str:
    """채운 것을 뺀 나머지 (바뀌면 안 되는 부분)."""
    r = {k: v for k, v in rep.items() if k != "past"}
    for k in ROWS:
        r[k] = [{a: b for a, b in x.items() if a != "mcap_eok"} for x in r.get(k) or []]
    return json.dumps(r, ensure_ascii=False)


def fill_levels(doc: dict, past: dict, entry) -> dict:
    """이어지는 픽만이던 종목은 지난 픽이면 등급 이름만 바꾸고 아니면 뺀다. 파일에 없던 지난 픽은 새로 넣는다. 나머지는 그대로."""
    st, n = {}, 0
    for c, v in copy.deepcopy(doc["stocks"]).items():
        if v["tier"] != OLD:
            st[c] = v
        elif c in past or "flow" in v:
            st[c] = v | {"tier": L.PAST_TIER if c in past else L.FLOW_TIER}
    for c, x in past.items():
        if c not in st:
            n += 1
            st[c] = entry(n, x)
    return {**doc, "stocks": st}


def main(site: str, src: str, cache: str, out: str, date: str = "2026-12-24") -> None:
    s, p = Path(site), Path(site) / "reports" / f"{date}.json"
    assert json.loads((s / "dates.json").read_text())[0] == date, "더 새 스캔이 있음"
    rep, doc = json.loads(p.read_text()), json.loads(Path(src).read_text())
    assert rep["date"] == doc["date"] == date and rep.get("wide") and "past" not in rep
    live, u = data.load_cache(Path(cache)), data.universe()
    cap = {c: _mcap(m) for c, m in zip(u["code"], u["mcap_eok"])}
    new = copy.deepcopy(rep)
    for k in ROWS:
        for x in new[k]:
            x["mcap_eok"] = cap.get(x["code"])
    new["past"] = track.past(s, live, date)
    none = [x["name"] for k in ROWS for x in new[k] if x["mcap_eok"] is None]
    assert bare(rep) == bare(new) and len(none) < 8 and 10 <= len(new["past"]) <= 22, (none, len(new["past"]))
    past = L.past_of(new)
    add = [c for c in past if c not in doc["stocks"]]
    frames, st = L.long_bars(Path(tempfile.mkdtemp()) / "l.pkl.gz", add, live, date, lambda c, n: data.ohlcv_long(c, n)[0])
    assert st["failed"] == 0, st
    lv = fill_levels(doc, past, lambda n, x: L.stock_entry(L.PAST_TIER, n, x, frames[x["code"]], {}))
    assert all(lv["stocks"][c] == v for c, v in doc["stocks"].items() if v["tier"] != OLD) and set(past) <= set(lv["stocks"])
    p.write_text(json.dumps(new, ensure_ascii=False))
    L.write(Path(out), lv)
    print("CHK|시총 없음", none, "큰 순", [(x["name"], x["mcap_eok"]) for x in sorted(new["wide"], key=lambda x: -(x["mcap_eok"] or 0))[:4]])
    print("CHK|지난 픽", [(x["name"], x["ret"], x["state"]) for x in new["past"]])
    print("CHK|차트 종목", len(doc["stocks"]), "→", len(lv["stocks"]), "새로", len(add), "지난 픽 등급", sum(v["tier"] == L.PAST_TIER for v in lv["stocks"].values()))


if __name__ == "__main__":
    main(*sys.argv[1:])
