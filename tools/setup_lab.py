"""셋업별 성적 비교 (연구용 셋업을 넣고 과거를 다시 채운 장부로).  python -m tools.setup_lab --src lab [--json out.json]

셋업 이름에서 '돌파'·'(EP 후)'를 떼고 셋업별로: 같은 종목·같은 셋업이 14일 안에 다시 나오면 한 번만, 진입 취소 뺌.
전체 돌파 / 스캐너 통과(픽 거르기 통과) 두 묶음, 앞 2년·뒤 2년 (가운데 날짜로 나눔).
숫자: 건수, 20일 보유 평균 %, 2R 먼저 %, 손절 먼저 %, 청산 규칙별 거래당 R (저점 따라가기·지금 카드·본 규칙).
"""
from __future__ import annotations

import argparse
import json

import pandas as pd

from tools import bo_stats as S

RULES = {"choch": "저점 따라가기", "card": "카드(10일선)", "main": "본 규칙"}
MIN_N = 30


def family(s: str) -> str:
    return s.replace(" (EP 후)", "").replace(" 돌파", "").strip()


def dedupe_setup(t: pd.DataFrame, gap_days: int = 14) -> pd.DataFrame:
    t = t.sort_values(["fam", "code", "date"])
    keep, last = [], {}
    for i, r in t.iterrows():
        k, d = (r["fam"], r["code"]), pd.Timestamp(r["date"])
        if k in last and (d - last[k]).days <= gap_days:
            continue
        last[k] = d
        keep.append(i)
    return t.loc[keep]


def one(g: pd.DataFrame) -> dict:
    f = g["first"].fillna("").astype(str)
    out = {"n": len(g), "ret20": round(float(pd.to_numeric(g["ret20"], errors="coerce").mean()), 2),
           "r2": round(float((f == "2R").mean() * 100), 1), "stop": round(float((f == "손절").mean() * 100), 1)}
    for r in RULES:
        col = f"{r}_R"
        if col in g:
            out[r] = round(float(pd.to_numeric(g[col], errors="coerce").mean()), 3)
    return out


def report(src: str) -> dict:
    t = S.load(src)
    if t.empty:
        return {}
    x = S.load_exits(src)
    if not x.empty:
        keep = ["date", "code", "setup"] + [f"{r}_R" for r in RULES if f"{r}_R" in x]
        t = t.merge(x[keep], on=["date", "code", "setup"], how="left")
    t = t[pd.to_numeric(t["cancel"], errors="coerce").fillna(0) == 0].copy()
    t["fam"] = t["setup"].astype(str).map(family)
    t = dedupe_setup(t)
    mid = sorted(t["date"].unique())[len(t["date"].unique()) // 2]
    passed = t[t["status"].isin(["C", "P", "W", "N"]) & (pd.to_numeric(t["dropped"], errors="coerce") == 0)]
    out = {"period": [str(t["date"].min()), str(t["date"].max())], "split": str(mid), "sets": {}}
    for name, s in (("전체 돌파", t), ("스캐너 통과", passed)):
        rows = {}
        for fam, g in s.groupby("fam"):
            rows[fam] = one(g) | {"early": one(g[g["date"] < mid]), "late": one(g[g["date"] >= mid])}
        out["sets"][name] = dict(sorted(rows.items(), key=lambda kv: -kv[1]["n"]))
    return out


def show(r: dict) -> None:
    print(f"셋업별 성적 {r['period'][0]} ~ {r['period'][1]} (앞/뒤 {r['split']})")
    for name, rows in r["sets"].items():
        print(f"\n[{name}] 건수 · 20일 평균 · 2R 먼저 · 손절 먼저 · " + " · ".join(f"{v} R (앞/뒤)" for v in RULES.values()))
        for fam, x in rows.items():
            low = " (표본 적음)" if x["n"] < MIN_N else ""
            rr = " · ".join(f"{x.get(k, float('nan')):+.3f} ({x['early'].get(k, float('nan')):+.2f}/{x['late'].get(k, float('nan')):+.2f})"
                            for k in RULES)
            print(f"  {fam:<14} n={x['n']:5d} {x['ret20']:+6.2f}% · {x['r2']:4.1f}% · {x['stop']:4.1f}% · {rr}{low}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="lab")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    r = report(a.src)
    show(r)
    if a.json:
        open(a.json, "w").write(json.dumps(r, ensure_ascii=False, indent=1))
