"""가린 차트 30장의 그 뒤 (답을 다 받은 뒤에만).  python -m tools.blind_open [2]  · 약속은 research/blind-2026-12"""
from __future__ import annotations

import gzip
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from screener import data
from screener.exits import Prep

from .account_lab import clean
from .vcp_prob_lab import stairs, touch


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    nm = data.universe().set_index("code")["name"]
    ks = data.ohlcv("KOSPI", 3000)[["open", "close"]].astype(float)
    for x in map(json.loads, Path(f"research/blind-2026-12/key{"".join(sys.argv[1:2])}.jsonl").read_text().splitlines()):
        d = clean(raw[x["code"]])
        i = d.index.get_loc(pd.Timestamp(x["date"]))
        ret, end, live, ups = stairs(Prep(d), i)
        a = [d[c].to_numpy()[:, None] for c in ("open", "high", "low")]
        t, e = float(touch(*a, i, .1)[0]), float(d["open"].iloc[i + 1])
        z = d.iloc[max(0, i - 40):max(i + 61, end + 4)]
        kx = ks["close"].asof(d.index[end]) if live or not ups else ks["open"].asof(d.index[end])
        print("OPEN|" + json.dumps(x | {"name": nm[x["code"]], "ret": round(ret, 2), "first": None if np.isnan(t) else t, "ups": ups, "live": live, "b": min(i, 40), "end": int(end - i + min(i, 40)), "e": e,
                                        "sell": str(d.index[end].date()), "top": round((float(d["high"].iloc[i + 1:end + 1].max()) / e - 1) * 100, 1), "d60": round((float(d["close"].iloc[i + 60]) / e - 1) * 100, 1) if i + 60 < len(d) else None, "hi60": round((float(d["high"].iloc[i + 1:i + 61].max()) / e - 1) * 100, 1), "kospi": round((kx / ks["open"].asof(d.index[i + 1]) - 1) * 100, 2),
                                        "bars": z[["open", "high", "low", "close"]].round().astype(int).to_numpy().tolist()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
