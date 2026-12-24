"""시장 국면·최근 돌파 성공률로 비중을 조절하는 방법 비교 (연구용, 게시 없음).
  python -m tools.regime_lab --src origin/gh-pages --bars-cache bars/bars5y.pkl.gz

미리 정한 것 (결과 보기 전에 고정):
- 대상: 스캐너 통과 돌파, 같은 종목 14일 안 중복 제거. 파는 방법은 지금 카드 규칙이 기준, 저점 따라가기는 참고.
- 후보는 모두 '켜짐 1.0 / 꺼짐 0.5' 두 단계. 신호일 종가까지 아는 값만 사용 (진입은 다음 날 시가).
- 점수 = 실은 위험 1R 당 번 R = Σ(비중×R)/Σ비중.
- 채택: 앞 2년·뒤 2년 둘 다 '지금 비중'과 '똑같이 싣기'보다 나아야 하고, 월 단위 부트스트랩에서
  '똑같이 싣기'보다 나을 확률 95% 이상.
"""
from __future__ import annotations

import argparse
import gzip
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from tools import bo_stats as S

RULES = {"card": "카드", "choch": "저점 따라가기"}
LAG, WIN = 6, 15          # 최근 돌파: 결과(ret5)가 확정된 6거래일 전까지, 신호일 15일치
OFF = 0.5


def recent_success(t: pd.DataFrame, days: list[str]) -> pd.DataFrame:
    """날짜별 '최근 돌파' 성적. t: 전체 돌파(중복 제거), ret5: 진입 뒤 5번째 종가 수익률."""
    r = pd.to_numeric(t["ret5"], errors="coerce")
    g = pd.DataFrame({"d": t["date"], "s": r, "n": r.notna(), "w": (r > 0)}).groupby("d")[["s", "n", "w"]].sum()
    g = g.reindex(days).fillna(0).astype(float).shift(LAG).rolling(WIN, min_periods=WIN).sum()
    return pd.DataFrame({"avg5": g["s"] / g["n"].where(g["n"] >= 20), "win5": g["w"] / g["n"].where(g["n"] >= 20) * 100})


def market_features(prices: dict, index: dict, mk: dict) -> dict[str, pd.DataFrame]:
    days = index["KOSPI"].index
    close = pd.DataFrame({k: d["close"] for k, d in prices.items()}).reindex(days)
    high = pd.DataFrame({k: d["high"] for k, d in prices.items()}).reindex(days)
    low = pd.DataFrame({k: d["low"] for k, d in prices.items()}).reindex(days)
    ma50 = close.rolling(50).mean()
    nh = (high >= high.rolling(250, min_periods=200).max()) & high.notna()
    nl = (low <= low.rolling(250, min_periods=200).min()) & low.notna()
    out = {}
    for m in ("KOSPI", "KOSDAQ"):
        cols = [c for c in close.columns if mk.get(c) == m]
        n = ma50[cols].notna().sum(axis=1).clip(lower=1)
        ic = index[m]["close"].reindex(days).ffill()
        br = (close[cols] > ma50[cols]).sum(axis=1) / n * 100
        out[m] = pd.DataFrame({"breadth": br, "breadth_chg10": br - br.shift(10),
                               "nhnl10": ((nh[cols].sum(axis=1) - nl[cols].sum(axis=1)) / n * 100).rolling(10).mean(),
                               "ma20": ic / ic.rolling(20).mean() - 1, "ma50": ic / ic.rolling(50).mean() - 1,
                               "ma200": ic / ic.rolling(200).mean() - 1})
        out[m].index = out[m].index.strftime("%Y-%m-%d")
    return out


CANDS = {  # 이름: (필요한 칸, 켜짐 조건)
    "최근 돌파 평균 > 0": ("avg5", lambda x: x["avg5"] > 0),
    "최근 돌파 승률 ≥ 45%": ("win5", lambda x: x["win5"] >= 45),
    "지수 > 20일선": ("ma20", lambda x: x["ma20"] > 0),
    "지수 > 50일선": ("ma50", lambda x: x["ma50"] > 0),
    "지수 > 200일선": ("ma200", lambda x: x["ma200"] > 0),
    "시장 폭 ≥ 50%": ("breadth", lambda x: x["breadth"] >= 50),
    "시장 폭 10일 전보다 증가": ("breadth_chg10", lambda x: x["breadth_chg10"] > 0),
    "신고가 > 신저가 (10일)": ("nhnl10", lambda x: x["nhnl10"] > 0),
}


def ratio(R: np.ndarray, w: np.ndarray) -> float:
    return float((R * w).sum() / w.sum()) if w.sum() > 0 else float("nan")


def p_better(R, w, base, month, n=4000, seed=7) -> float:
    """월을 통째로 다시 뽑아 w 가 base 보다 나을 확률."""
    k, inv = np.unique(month, return_inverse=True)
    M = np.zeros((len(k), 4))
    for j, v in enumerate((R * w, w, R * base, base)):
        M[:, j] = np.bincount(inv, v, len(k))
    s = M[np.random.default_rng(seed).integers(0, len(k), (n, len(k)))].sum(axis=1)
    return float(np.mean(s[:, 0] / s[:, 1] > s[:, 2] / s[:, 3]))


def line(name, R, w, early, month, cur):
    eq = np.ones(len(R))
    a, e, l = ratio(R, w), ratio(R[early], w[early]), ratio(R[~early], w[~early])
    p = p_better(R, w, eq, month) if name != "똑같이 싣기" else float("nan")
    ok = all(ratio(R[i], w[i]) > max(ratio(R[i], b[i]) for b in (eq, cur)) for i in (early, ~early)) and p >= .95
    return f"  {name:<18} {a:+.3f} (앞 {e:+.3f} / 뒤 {l:+.3f}) · 나을 확률 {p * 100:3.0f}% {'★채택' if ok else ''}"


def by_group(t: pd.DataFrame, key, title: str) -> None:
    print(f"\n[{title}] 건수 · 카드 R (앞/뒤) · 저점 따라가기 R (앞/뒤) · 월 수")
    for k, g in t.groupby(key, observed=True):
        f = lambda c: f"{g[c].mean():+.3f} ({g[g.early][c].mean():+.2f}/{g[~g.early][c].mean():+.2f})"  # noqa: E731
        print(f"  {str(k):<18} n={len(g):5d} · {f('card_R')} · {f('choch_R')} · {g['month'].nunique()}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="origin/gh-pages")
    ap.add_argument("--bars-cache", default="")
    a = ap.parse_args()
    x = S.load_exits(a.src).merge(S._read_dir(a.src, "bo")[["date", "code", "setup", "ret5", "cancel"]],
                                  on=["date", "code", "setup"], how="left")
    for c in ("card_R", "choch_R", "ret5", "size", "dropped", "from_high", "rs", "tt"):
        x[c] = pd.to_numeric(x[c], errors="coerce")
    x = x[pd.to_numeric(x["cancel"], errors="coerce").fillna(0) == 0].dropna(subset=["card_R", "choch_R"])
    days = sorted(x["date"].unique())
    every = S.dedupe(x)
    rec = recent_success(every, days)
    p = S.dedupe(x[x["status"].isin(["C", "P", "W", "N"]) & (x["dropped"] == 0)]).copy()
    mid = days[len(days) // 2]
    for t in (every, p):
        t["month"], t["early"] = t["date"].str[:7], t["date"] < mid
    p = p.merge(rec, left_on="date", right_index=True, how="left")
    if a.bars_cache and Path(a.bars_cache).exists():
        from screener import data
        with gzip.open(a.bars_cache, "rb") as f:
            prices = pickle.load(f)
        mk = {r.code: r.market for r in data.universe().itertuples()}
        F = market_features(prices, {m: data.ohlcv(m, 1300) for m in ("KOSPI", "KOSDAQ")}, mk)
        F = pd.concat([f.assign(market=m) for m, f in F.items()]).rename_axis("date").reset_index()
        p = p.merge(F, on=["date", "market"], how="left")
    print(f"스캐너 통과 {len(p)}건, {days[0]} ~ {days[-1]}, 앞/뒤 {mid}")
    by_group(p, "regime", "지금 국면별")
    have = {n: c for n, c in CANDS.items() if c[0] in p}
    q = p.dropna(subset=[c for c, _ in have.values()])
    print(f"\n비교 대상 {len(q)}건 (후보 값이 모두 있는 신호)")
    cur, month, early = q["size"].to_numpy(float), q["month"].to_numpy(), q["early"].to_numpy(bool)
    for rule, rn in RULES.items():
        R = q[f"{rule}_R"].to_numpy(float)
        print(f"\n[{rn}] 실은 위험 1R 당 번 R")
        print(line("똑같이 싣기", R, np.ones(len(R)), early, month, cur))
        print(line("지금 비중", R, cur, early, month, cur))
        for n, (_, fn) in have.items():
            print(line(n, R, np.where(fn(q), 1.0, OFF), early, month, cur))
    for n, (_, fn) in have.items():
        by_group(q, np.where(fn(q), "켜짐", "꺼짐"), n)
    # 추가 질문: 52주 고점에서 멀어 거른 주도주 돌파 (HL만도 같은 경우)
    e = every.assign(lead=every["leader"].astype(str).isin(["1", "True", "1.0"]),
                     dist=pd.cut(every["from_high"], [-100, -40, -25, -15, 1], labels=["-40% 아래", "-40~-25%", "-25~-15%", "-15% 안"]))
    fl = e["setup"].astype(str).str.startswith("플래그")
    by_group(e[e.lead], "dist", "주도주 돌파 전체: 52주 고점 거리별")
    by_group(e[e.lead & fl], "dist", "주도주 플래그 돌파: 52주 고점 거리별")
    by_group(e[e.lead & fl & (e.from_high < -15)], "regime", "주도주 플래그, 고점 -15% 밖: 국면별")


if __name__ == "__main__":
    main()
