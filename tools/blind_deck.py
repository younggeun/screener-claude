"""이름·날짜를 가린 차트 30장 (연구용). 돌파한 날까지만, 결과는 내보내지 않는다.  python -m tools.blind_deck  · 약속은 research/blind-2026-12"""
from __future__ import annotations

import gzip
import json
import pickle

import numpy as np
import pandas as pd

from screener import config as C, data

from .index_ma50_lab import passed
from .vcp_after import SEEN
from .vcp_find import find_user

BARS = 130
BOX, NOW = (("2016-06-01", "2019-12-31"), ("2022-11-01", "2024-12-31")), (("2025-01-01", "2026-10-31"),)
SKIP = {k for k, _ in SEEN} | {"150900", "100790", "307950", "036710", "121600", "437730", "295310", "018260", "236200", "125490"}


def draw(pool: list[tuple[str, str]], spans, n: int, used: set, rng) -> list[tuple[str, str]]:
    z = sorted({(k, d) for k, d in pool if any(a <= d <= b for a, b in spans)})
    out = []
    for i in rng.permutation(len(z)):
        if len(out) < n and z[i][0] not in used:
            out.append(z[i])
            used.add(z[i][0])
    return out


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    u = data.universe()
    mk = dict(zip(u["code"], u["market"]))
    codes = [k for k in raw if k in mk]
    ks = data.ohlcv("KOSPI", 3000)["close"].astype(float)
    mine = [(k, x["date"]) for k in codes for x in find_user(raw[k], float(C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ))]
    site = [(r.code, r.date) for s, e in (("old", "2022-10-31"), ("site", "2026-10-31")) for r in passed(s, e).itertuples() if r.code in raw and r.code in mk]
    rng, used = np.random.default_rng(20261225), set(SKIP)
    batches: list[list] = [[], [], []]
    for g, pool in (("정석", mine), ("지금 방식", site)):
        for spans, n in ((BOX, 10), (NOW, 5)):
            for j, x in enumerate(draw(pool, spans, n, used, rng)):
                batches[(j + (g == "정석" and spans is NOW)) % 3].append((g, *x))
    no = 0
    for b in batches:
        for i in rng.permutation(len(b)):
            g, k, dt = b[i]
            no += 1
            d = raw[k]
            d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)].loc[:dt].astype(float)
            c = d["close"]
            q = 100 / c.iloc[-1]
            m = pd.DataFrame({"a": c.rolling(50).mean(), "b": c.rolling(200).mean()}).iloc[-BARS:] * q
            v50 = d["volume"].rolling(50).mean().iloc[-1]
            z = ks.loc[:dt]
            up = (z.iloc[-1] > z.rolling(50).mean().iloc[-1], z.iloc[-1] > z.rolling(200).mean().iloc[-1])
            t = d.iloc[-BARS:]
            print("DECK|" + json.dumps({"no": no, "bars": (t[["open", "high", "low", "close"]] * q).round(2).to_numpy().tolist(), "vol": (t["volume"] / v50).round(3).tolist(),
                                        "m50": m["a"].round(2).fillna(0).tolist(), "m200": m["b"].round(2).fillna(0).tolist(), "from_high": round(float(c.iloc[-1] / d["high"].iloc[-250:].max() - 1) * 100),
                                        "value": round(float((c * d["volume"]).iloc[-20:].mean() / 1e8)), "chg": round(float(c.iloc[-1] / c.iloc[-2] - 1) * 100, 1), "kospi": sum(map(int, up)),
                                        "kospi60": round(float(z.iloc[-1] / z.iloc[-61] - 1) * 100)}, ensure_ascii=False))
            print("KEY|" + json.dumps({"no": no, "g": g, "code": k, "date": dt}, ensure_ascii=False))
    print("INFO|장수", no, "묶음", [len(b) for b in batches], "안의 정석 수", [sum(x[0] == "정석" for x in b) for b in batches])


if __name__ == "__main__":
    main()
