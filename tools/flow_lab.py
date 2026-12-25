"""외국인·기관이 같이 산 돌파 (연구용).  python -m tools.flow_lab --src old --recent site

정의·통과 기준은 research/flow-breakout-2026-12/README.md 에 측정 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from screener import config as C, data
from screener.costfix import cost_of

from .index_ma50_lab import LAST, passed
from .regime_lab import p_better
from .trend_lab import p_pos

API = "https://m.stock.naver.com/api/stock/{}/trend"
NEAR, SHARE, EXTRA, P_MIN, P_GAP, MARGIN = 5, .05, .5, .995, .975, .10
COST = .20                       # 세금만 (장부의 R·수익률은 cost_of(장부) 로 계산돼 있음)
WAYS = {"가": "20일 외국인·기관 둘 다 순매수", "나": "5일 합이 거래량 5% 이상"}
MIDS = {"옛날": "2019-06-05", "최근": "2024-12-03"}


def num(s: str) -> float:
    return float(str(s).replace(",", "").replace("+", ""))


def parse(rows: list[dict], date: str) -> dict | None:
    """date(신호일)까지 20거래일. 신호일 줄이 맨 앞이어야 한다."""
    if len(rows) < 20 or rows[0]["bizdate"] != date.replace("-", ""):
        return None
    f, o, v = (np.array([num(r[k]) for r in rows[:20]]) for k in ("foreignerPureBuyQuant", "organPureBuyQuant", "accumulatedTradingVolume"))
    if v[:NEAR].sum() <= 0:
        return None
    return {"f20": f.sum(), "o20": o.sum(), "share5": (f[:NEAR] + o[:NEAR]).sum() / v[:NEAR].sum()}


def fetch(q: tuple[str, str]) -> dict | None:
    code, date = q
    nxt = (pd.Timestamp(date) + pd.Timedelta(days=1)).strftime("%Y%m%d")       # bizdate 는 그 전날까지를 준다
    try:
        return parse(data._get(API.format(code), {"pageSize": 20, "bizdate": nxt}).json(), date)
    except Exception:  # noqa: BLE001
        return None


def stat(R, risk, date, mid) -> dict:
    e, top = date < mid, max(1, int(np.ceil(len(R) * .01)))
    return {"n": len(R), "avg": R.mean(), "early": R[e].mean(), "late": R[~e].mean(), "win": (R > 0).mean() * 100, "trim1": np.sort(R)[:-top].mean(),
            "cost": (R - EXTRA / risk).mean(), "p": p_pos(R, np.array([d[:7] for d in date]))}


def compare(R, risk, date, on, mid) -> dict:
    a, b = stat(R[on], risk[on], date[on], mid), stat(R[~on], risk[~on], date[~on], mid)
    month = np.array([d[:7] for d in date])
    return {"on": {k: round(float(v), 3) for k, v in a.items()}, "off": {k: round(float(v), 3) for k, v in b.items()},
            "gap": round(float(a["avg"] - b["avg"]), 3), "p_gap": round(p_better(R, on.astype(float), (~on).astype(float), month, n=20000), 3)}


def judge(old: dict, new: dict) -> dict:
    a, b = old["on"], old["off"]
    ok = [a["n"] >= 200, a["early"] > 0 and a["late"] > 0, a["trim1"] > 0, a["cost"] > 0, a["avg"] >= MARGIN, a["p"] >= P_MIN,
          a["early"] > b["early"] and a["late"] > b["late"], new["on"]["avg"] > 0 and new["gap"] > 0]
    return {"ok": "".join("O" if o else "X" for o in ok), "pass": all(ok), "score_useful": bool(ok[6] and old["gap"] >= MARGIN and old["p_gap"] >= P_GAP)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="old")
    ap.add_argument("--recent", default="site")
    a = ap.parse_args()
    got = {}
    for tag, src, last in (("옛날", a.src, LAST), ("최근", a.recent, "9999")):
        p = passed(src, last)
        for c in ("risk_pct", "card_pnl"):
            p[c] = pd.to_numeric(p[c], errors="coerce")
        led = cost_of(src)
        p["card_R"] += (led - COST) / p["risk_pct"]
        p["card_pnl"] += led - COST
        with ThreadPoolExecutor(C.WORKERS) as ex:
            r = list(ex.map(fetch, zip(p["code"], p["date"])))
        have = np.array([x is not None for x in r])
        q = pd.concat([p[have].reset_index(drop=True), pd.DataFrame([x for x in r if x])], axis=1)
        print(f"INFO|{tag} 돌파 {len(p)} 수급 있음 {len(q)} 전체 평균 {p['card_R'].mean():.3f} 수급 있는 것 평균 {q['card_R'].mean():.3f}")
        got[tag] = q
    masks = {"가": lambda q: (q["f20"] > 0) & (q["o20"] > 0), "나": lambda q: q["share5"] >= SHARE,
             "참고 외국인 20일": lambda q: q["f20"] > 0, "참고 기관 20일": lambda q: q["o20"] > 0}
    for w, fn in masks.items():
        res = {}
        for tag, q in got.items():
            on = fn(q).to_numpy(bool)
            res[tag] = compare(q["card_R"].to_numpy(float), q["risk_pct"].to_numpy(float), q["date"].to_numpy(str), on, MIDS[tag])
            res[tag]["pnl"] = [round(float(q.loc[on, "card_pnl"].mean()), 2), round(float(q.loc[~on, "card_pnl"].mean()), 2)]
            y = q.assign(on=on).groupby([q["date"].str[:4], "on"])["card_R"].agg(["size", "mean"]).round(2)
            print(f"YEAR|{w} {tag} " + json.dumps({f"{k[0]}{'+' if k[1] else '-'}": [int(v["size"]), float(v["mean"])] for k, v in y.iterrows()}))
            print(f"RES|{w} {tag} " + json.dumps(res[tag]))
        if w in WAYS:
            print(f"JUDGE|{w} " + json.dumps(judge(res["옛날"], res["최근"])))


if __name__ == "__main__":
    main()
