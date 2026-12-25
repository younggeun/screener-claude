"""사용자가 말한 그림 찾기 (연구용, 아직 수익을 재지 않음).  python -m tools.flow_find  · 말과 순서는 research/blind-2026-12

A 흐름을 탄 뒤: 거래량이 늘며 크게 오름 → 조정에서 이전 고점·매물대를 지킴 → 거래량이 다시 붙으며 고점 바로 아래
B 뚫기 직전: 거래량이 늘며 두 번 이상 막힌 저항 바로 아래
"""
from __future__ import annotations

import gzip
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from screener import config as C, data

RUN_UP, RUN_DAYS, RUN_VOL = .30, 40, 1.5       # 40일 안에 30% 넘게, 거래량은 그 앞 50일의 1.5배
REST, LOOK, NEAR = 5, 60, .05                  # 고점 뒤 쉰 날, 고점을 찾는 창, 고점 아래 거리
TOUCH, BREAK = .03, .02                        # 지지 자리와 저점의 거리, 종가가 깨도 되는 폭
WAKE = 1.3                                     # 5일 거래량이 조정 중 가장 마른 5일의 몇 배
B_VOL, B_NEAR, B_SAME, B_LOOK = 1.5, .03, .03, 120
SW = 5
BACK, JUMP = .60, .15                         # 오른 폭의 60% 넘게 되돌리면 버틴 것이 아님 · 이틀에 15% 넘게 튄 것은 뺌 (1·6번을 보고 사용자와 정함)


def swings(h: np.ndarray) -> np.ndarray:
    """앞뒤 5일보다 높은 고점의 위치."""
    w = np.lib.stride_tricks.sliding_window_view(h, 2 * SW + 1)
    return np.flatnonzero(w.argmax(1) == SW) + SW


def shelf(tp: np.ndarray, v: np.ndarray, lo: float, hi: float) -> float | None:
    """lo~hi 사이에서 거래가 가장 많이 쌓인 가격 (2% 칸)."""
    m = (tp >= lo) & (tp <= hi)
    if m.sum() < 10:
        return None
    b = np.floor(np.log(tp[m] / lo) / .02).astype(int)
    s = np.bincount(b, v[m])
    return float(lo * np.exp((s.argmax() + .5) * .02)) if s.max() >= 2 * s[s > 0].mean() else None


def find(d: pd.DataFrame, floor: float) -> list[dict]:
    """그날까지의 값만 쓴다. 같은 고점마다 처음 한 번."""
    d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)]
    if len(d) < 260:
        return []
    h, lo, c, v = (d[k].to_numpy(float) for k in ("high", "low", "close", "volume"))
    val = pd.Series(c * v).rolling(20).mean().to_numpy()
    v5, v50 = pd.Series(v).rolling(5).mean().to_numpy(), pd.Series(v).rolling(50).mean().to_numpy()
    m50, tp, sp = pd.Series(c).rolling(50).mean().to_numpy(), (h + lo + c) / 3, swings(h)
    out, seen = [], set()
    for i in range(250, len(c)):
        if val[i] < floor or c[i] <= c[i - 1] or c[i] / c[i - 2] - 1 > JUMP:
            continue
        p = i - LOOK + int(h[i - LOOK:i].argmax())
        H = h[p]
        if i - p > REST and H * (1 - NEAR) <= c[i] <= H and ("A", p) not in seen:
            a = p - RUN_DAYS + int(lo[p - RUN_DAYS:p].argmin())
            q = p + 1 + int(lo[p + 1:i + 1].argmin())
            dry = v5[p + 5:i].min() if i > p + 5 else np.inf
            if H / lo[a] - 1 >= RUN_UP and H - lo[q] <= BACK * (H - lo[a]) and a >= 50 and v[a:p + 1].mean() >= RUN_VOL * v[a - 50:a].mean() and v5[i] >= WAKE * dry and v5[i] > v5[i - 1] and q < i:
                old = [(abs(lo[q] / h[k] - 1), float(h[k]), int(k), "이전 고점") for k in sp if i - 250 <= k <= p - 10 and k + SW < i and lo[a] * 1.03 <= h[k] <= H * .97]
                z = shelf(tp[i - 250:p], v[i - 250:p], lo[a] * 1.03, H * .97)
                if z:
                    old.append((abs(lo[q] / z - 1), z, None, "매물대"))
                old = [x for x in old if x[0] <= TOUCH and c[p + 1:i + 1].min() >= x[1] * (1 - BREAK)]
                if old:
                    x = min(old)
                    seen.add(("A", p))
                    out.append({"kind": "A", "i": i, "top": float(H), "p": p, "a": a, "q": q, "sup": x[1], "sup_i": x[2], "why": x[3]})
                    continue
        if v5[i] >= B_VOL * v50[i - 5] and c[i] > m50[i]:
            k = sp[(sp >= i - B_LOOK) & (sp + SW < i)]
            if len(k) >= 2:
                R = h[k].max()
                t = k[h[k] >= R * (1 - B_SAME)]
                if len(t) >= 2 and t[-1] - t[0] >= 10 and R * (1 - B_NEAR) <= c[i] <= R and h[t[0]:i].max() <= R * 1.001 and ("B", t[0]) not in seen and lo[t[0]:i].min() > R * .6:
                    seen.add(("B", t[0]))
                    out.append({"kind": "B", "i": i, "top": float(R), "tops": [int(x) for x in t]})
    return [x | {"date": str(d.index[x["i"]].date())} for x in out]


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    u = data.universe()
    mk = dict(zip(u["code"], u["market"]))
    used = {json.loads(x)["code"] for n in ("", "2") for x in Path(f"research/blind-2026-12/key{n}.jsonl").read_text().splitlines()}
    ev = [x | {"code": k} for k in raw if k in mk for x in find(raw[k], float(C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ))]
    s = pd.DataFrame(ev)
    print("INFO|해마다", s.groupby([s["date"].str[:4], "kind"]).size().unstack().fillna(0).astype(int).to_dict("index"), "A 의 자리", s.loc[s["kind"] == "A", "why"].value_counts().to_dict())
    rng = np.random.default_rng(20261227)
    no = 0
    for kind in "AB":
        z = [x for x in ev if x["kind"] == kind and x["date"] >= "2023"]
        got = 0
        for j in rng.permutation(len(z)):
            x = z[j]
            if got == 5 or x["code"] in used:
                continue
            used.add(x["code"])
            got, no = got + 1, no + 1
            d = raw[x["code"]]
            d = d[(d["high"] > 0) & (d["low"] > 0) & (d["volume"] > 0)].astype(float).iloc[:x["i"] + 1]
            first = min(x.get("a", x["i"]), *(x.get("tops") or [x["i"]]), x["sup_i"] if x.get("sup_i") is not None else x["i"])
            n = min(250, max(110, x["i"] - first + 20))
            q, o = 100 / d["close"].iloc[-1], len(d) - n
            print("DECK|" + json.dumps({"no": no, "kind": kind, "bars": (d[["open", "high", "low", "close"]].iloc[-n:] * q).round(2).to_numpy().tolist(), "vol": (d["volume"].iloc[-n:] / d["volume"].iloc[-50:].mean()).round(3).tolist(),
                                        "m50": (d["close"].rolling(50).mean().iloc[-n:] * q).round(2).tolist(), "top": round(x["top"] * q, 2), "sup": round(x["sup"] * q, 2) if "sup" in x else None, "why": x.get("why"),
                                        **{t: x[t] - o if x.get(t) is not None else None for t in ("a", "p", "q", "sup_i")}, "tops": [t - o for t in x.get("tops", [])]}, ensure_ascii=False))
            print("KEY|" + json.dumps({"no": no, "code": x["code"], "date": x["date"]}))


if __name__ == "__main__":
    main()
