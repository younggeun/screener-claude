"""손절폭 초과로 빠진 주도주 플래그 돌파 검증 (연구용).  python -m tools.wide_flag_lab --src <gh-pages 폴더>

미리 정한 통과 기준 (카드 규칙, 전부 만족해야 함):
 ① 앞·뒤 2년 모두 평균 > 0  ② 이익 상위 1% 거래를 빼도 > 0  ③ 한 거래 이익을 5R 로 잘라도 > 0
 ④ 월 부트스트랩에서 평균 > 0 일 확률 95% 이상  ⑤ 왕복 비용이 0.5%p 더 들어도 > 0
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from tools import bo_stats as S


def p_pos(v: np.ndarray, month: np.ndarray, n=4000) -> float:
    k, i = np.unique(month, return_inverse=True)
    a, c = np.bincount(i, v), np.bincount(i)
    r = np.random.default_rng(7).integers(0, len(k), (n, len(k)))
    return float(np.mean(a[r].sum(1) / c[r].sum(1) > 0))


def check(g: pd.DataFrame, rule: str, extra_cost=0.5) -> dict:
    v = g[f"{rule}_R"].to_numpy(float)
    e = g["early"].to_numpy(bool)
    top = max(1, int(np.ceil(len(v) * .01)))
    out = {"n": len(v), "avg": v.mean(), "early": v[e].mean(), "late": v[~e].mean(), "median": np.median(v),
           "win": (v > 0).mean() * 100, "trim1": np.sort(v)[:-top].mean(), "cap5": np.minimum(v, 5).mean(),
           "p": p_pos(v, g["month"].to_numpy()), "p_cap5": p_pos(np.minimum(v, 5), g["month"].to_numpy()),
           "cost": (v - extra_cost / g["risk_pct"].to_numpy(float)).mean()}
    out["ok"] = [out["early"] > 0 and out["late"] > 0, out["trim1"] > 0, out["cap5"] > 0, out["p"] >= .95, out["cost"] > 0]
    return out


def show(name: str, g: pd.DataFrame) -> None:
    print(f"\n[{name}]")
    for r, rn in (("card", "카드"), ("main", "본 규칙"), ("choch", "저점 따라가기")):
        if len(g) < 10:
            print("  표본 부족", len(g)); return
        c = check(g, r)
        print(f"  {rn:<8} n={c['n']} 평균 {c['avg']:+.3f} (앞 {c['early']:+.2f}/뒤 {c['late']:+.2f}) 중앙값 {c['median']:+.2f} 승률 {c['win']:.0f}% · "
              f"상위1% 뺌 {c['trim1']:+.3f} · 5R 자름 {c['cap5']:+.3f} (p {c['p_cap5']:.0%}) · p {c['p']:.0%} · 비용+ {c['cost']:+.3f} · "
              + "".join("O" if o else "X" for o in c["ok"]))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="origin/gh-pages")
    a = ap.parse_args()
    x = S.load_exits(a.src).merge(S._read_dir(a.src, "bo")[["date", "code", "setup", "cancel"]],
                                  on=["date", "code", "setup"], how="left")
    for c in ("card_R", "main_R", "choch_R", "from_high", "risk_pct", "rs", "tt", "vol_x", "pivot", "stop", "close", "dropped"):
        x[c] = pd.to_numeric(x[c], errors="coerce")
    x = x[pd.to_numeric(x["cancel"], errors="coerce").fillna(0) == 0].dropna(subset=["card_R", "main_R", "choch_R"])
    days = sorted(x["date"].unique())
    x["early"], x["month"] = x["date"] < days[len(days) // 2], x["date"].str[:7]
    x["lead"] = x["leader"].astype(str).isin(["1", "True", "1.0"])
    x["flag"] = x["setup"].astype(str).str.startswith("플래그")
    why = x["why"].fillna("").astype(str)
    x["wide"] = why.str.startswith("손절폭") & (x["status"] != "C")
    x["struct"] = (1 - x["stop"] * .995 / x["close"]) * 100          # 종가 기준 구조 손절폭 %
    t = S.dedupe(x[x.flag & x.lead & x.wide & (x.from_high >= -15)])
    show("대상: 주도주 플래그 · 고점 -15% 안 · 손절폭으로만 빠짐", t)
    print("  구조 손절폭 분위:", t["struct"].quantile([.05, .25, .5, .75, .95]).round(1).tolist())
    show("비교: 통과한 돌파 전체", S.dedupe(x[(x.status == "C") & (x.dropped == 0)]))
    show("비교: 플래그 아닌 주도주 돌파, 같은 조건(손절폭으로 빠짐)", S.dedupe(x[~x.flag & x.lead & x.wide & (x.from_high >= -15)]))
    show("구조 손절폭 < 3%", t[t.struct < 3])
    show("구조 손절폭 8~12%", t[(t.struct > 8) & (t.struct <= 12)])
    show("구조 손절폭 > 12%", t[t.struct > 12])
    show("RS 80+ · 템플릿 7+ (다른 거르기까지 맞춤)", t[(t.rs >= 80) & (t.tt >= 7)])
    day1 = t.sort_values(["date", "rs"], ascending=[True, False]).drop_duplicates("date")
    show("하루 1종목만 (RS 높은 순)", day1)
    print("\n이익 상위 12건 (실제 가격 확인용)")
    print(t.nlargest(12, "card_R")[["date", "code", "name", "market", "chg", "vol_x", "rs", "struct", "entry", "risk_pct",
                                    "card_pnl", "card_R", "card_hold", "card_why", "choch_R"]].to_string(index=False))
    m = t.groupby("month")["card_R"].sum().sort_values()
    print("\n합", round(m.sum(), 1), "· 좋은 달", m.tail(4).round(1).to_dict(), "· 나쁜 달", m.head(4).round(1).to_dict())


if __name__ == "__main__":
    main()
