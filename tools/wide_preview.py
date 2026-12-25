"""사이트 '넓은 후보' 화면 확인용 자료를 11년치 캐시의 마지막 날로 만든다 (게시 없음).  python -m tools.wide_preview"""
from __future__ import annotations

import gzip
import json
import pickle

from screener import data, groups, wide

raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
u = data.universe()
meta = {c: {"name": n, "market": m} for c, n, m in zip(u["code"], u["name"], u["market"])}
gm = groups.fetch_map()
live = {k: d.iloc[-300:] for k, d in raw.items() if k in meta}
date = max(d.index[-1] for d in live.values()).strftime("%Y-%m-%d")
rows, bars = wide.build(live, meta, date, {k: gm["groups"].get(n, "") for k, n in gm["stocks"].items()})
print(f"INFO|{date} {len(rows)}")
for x in rows:
    print("NOW|" + json.dumps(x | {"bars": bars[x["code"]]}, ensure_ascii=False, separators=(",", ":")))
