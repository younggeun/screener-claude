"""일회용: 지난 스캔 날짜의 movers/날짜.json 만 새로 만든다. 다른 파일은 건드리지 않음. python -m tools.movers_fill site 캐시"""
import json
import sys
from pathlib import Path

from screener import data, groups as G, movers
from screener.scan import _mcap


def main(site: str, cache: str) -> None:
    s, p = Path(site), Path(cache)
    prices, u = data.load_cache(p), data.universe()
    cap = {c: _mcap(m) for c, m in zip(u["code"], u["mcap_eok"])}
    gm = G.load_map(p.parent / "group_map.json") or {"groups": {}, "stocks": {}}
    gr = {k: gm["groups"].get(no, "") for k, no in gm["stocks"].items()}
    for t in json.loads((s / "dates.json").read_text()):
        f = s / "movers" / f"{t}.json"
        if f.exists():
            continue
        g = s / "snap" / f"{t}.json"
        c = json.loads(g.read_text())["c"] if g.exists() else c     # 전 종목 기록이 없는 옛날은 바로 뒤 날짜의 종목 목록 (날짜는 최신부터 거꾸로)
        live = {k: prices[k].loc[:t] for k in c if k in prices}
        m = movers.build(live, {k: {"name": c[k][0], "mcap_eok": cap.get(k)} for k in live}, t, gr)
        rows = [r for k in ("up", "val", "high", "low") for r in m[k]]
        assert len(live) > 2000 and rows and m["n"]["high_all"] + m["n"]["low_all"] > 0, (t, len(live), m["n"])
        movers.write(s, m)
        print("CHK|", t, len(live), m["n"], "업종 없음", sum(not r[2] for r in rows), "시총 없음", sum(r[7] is None for r in rows), "/", len(rows), min(len(d) for d in live.values()))
    print("CHK| 신저가", [(r[1], r[2], r[7]) for r in json.loads((s / "movers" / "2026-12-24.json").read_text())["low"]])


if __name__ == "__main__":
    main(*sys.argv[1:])
