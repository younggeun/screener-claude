"""시험 34: 비슷한 흐름 종목끼리 비교해도 외국인이 많이 산 쪽이 덜 잃나. 기준은 research/flow-match-2026-12/README.md 에 재기 전에 고정.
  python -m tools.flow_match 폴더 1|2      # 폴더는 tools/flow_who.py 와 같음"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .flow_who import LIKE, TOPQ, table

NEAR, W, HALF = 5, "외국인", {"1": "2019-06-01", "2": "2024-12-01"}


def pairs(T: pd.DataFrame) -> pd.DataFrame:
    """많이 산 종목마다 한 줄: 자기 값과 가장 비슷한 5개의 평균."""
    out = []
    for (d, m), g in T.groupby(["date", "m"]):
        hot = ((g[W].rank(method="first", pct=True) > TOPQ) & (g[W] > 0)).to_numpy()
        if not hot.any() or (~hot).sum() < NEAR:
            continue
        q = g[list(LIKE)].rank(pct=True).to_numpy()
        a, b = q[hot], q[~hot]
        k = ((a[:, None] - b[None]) ** 2).sum(2).argsort(1, kind="stable")[:, :NEAR]
        x, y = g[hot], g[~hot]
        o = pd.DataFrame({"date": d, "m": m, "code": x["code"].to_numpy(), "ret": x["ret"].to_numpy(), "ix": x["ix"].to_numpy(), "loss": x["loss"].to_numpy(float),
                          "ret0": y["ret"].to_numpy()[k].mean(1), "loss0": y["loss"].to_numpy(float)[k].mean(1)})
        for j, n in enumerate(LIKE):
            o["d_" + n], o["r_" + n] = a[:, j] - b[k, j].mean(1), a[:, j] - b[:, j].mean()
        out.append(o)
    return pd.concat(out, ignore_index=True)


def main() -> None:
    d, stage = Path(sys.argv[1]), sys.argv[2]
    P = pairs(table(d, stage)[0])
    P["dl"], P["dr"] = P["loss"] - P["loss0"], P["ret"] - P["ret0"]
    s = P.groupby(P["date"].dt.to_period("M"))[["dl", "dr"]].agg("sum").assign(n=P.groupby(P["date"].dt.to_period("M")).size()).to_numpy()
    r = np.random.default_rng(34).integers(0, len(s), (10000, len(s)))
    z = s[r].sum(1)
    pl, pr = (z[:, 0] / z[:, 2] < 0).mean(), (z[:, 1] / z[:, 2] > 0).mean()
    h = P["date"] < HALF[stage]
    a, b = P.loc[h, "dl"].mean(), P.loc[~h, "dl"].mean()
    ok = [P["dl"].mean() <= -.03, P["dr"].mean() >= 0, a < 0 and b < 0, pl >= .95]
    print(f"FLOWMATCH|{stage}|{'통과' if all(ok) else '탈락'} {''.join('XO'[bool(x)] for x in ok)}| 많이 산 종목 {len(P)} · {P['date'].min().date()} ~ {P['date'].max().date()} · 달 {len(s)}")
    print(f"FLOWMATCH|{stage}|크게 잃음 {P['loss'].mean():.1%} · 비슷한 종목 {P['loss0'].mean():.1%} · 차이 {P['dl'].mean() * 100:+.2f}%p · 앞 {a * 100:+.2f} · 뒤 {b * 100:+.2f} · 덜 잃을 확률 {pl:.1%}")
    print(f"FLOWMATCH|{stage}|수익 {P['ret'].mean():+.2%} · 비슷한 종목 {P['ret0'].mean():+.2%} · 차이 {P['dr'].mean() * 100:+.2f}%p (나을 확률 {pr:.1%}) · 지수보다 {(P['ret'] - P['ix']).mean() * 100:+.2f}%p · 비슷한 종목은 {(P['ret0'] - P['ix']).mean() * 100:+.2f}%p")
    print(f"FLOWMATCH|{stage}|순위 차이 (짝 맞춘 뒤 / 전): " + " · ".join(f"{n} {P['d_' + n].mean():+.3f} / {P['r_' + n].mean():+.3f}" for n in LIKE))


if __name__ == "__main__":
    main()
