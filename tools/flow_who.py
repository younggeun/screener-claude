"""시험 33: 흐름 종목 중 연기금·투신·외국인이 20일 동안 많이 산 쪽이 나았나. 기준은 research/flow-who-2026-12/README.md 에 재기 전에 고정.
  python -m tools.flow_who 폴더 1            # 1차
  python -m tools.flow_who 폴더 2 연기금      # 2차: 1차를 통과한 후보만
폴더: bars11y.pkl.gz, lab/ (릴리스 data-2026-12-25), flow11y.npz, bars-alpha.pkl.gz (릴리스 data-flow-2026-12-28). 네이버·한투를 안 부른다."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from screener import config as C, wide

WHO = {"연기금": "pension", "투신": "invtrust", "외국인": "foreign"}
LIKE = ("adr", "tv", "up")                    # 34번에서 비슷한 종목을 찾는 값: 출렁임, 거래대금, 최근 20일 상승률
STAGE = {"1": ("2016-01-01", "2022-10-31"), "2": ("2022-11-01", "2026-12-24")}
HALF, WIN, HOLD, COST, TOPQ, LOSS, MINN = "2019-06-01", 20, 20, .002, .80, -.10, 10


def table(d: Path, stage: str) -> tuple[pd.DataFrame, dict]:
    """(신호 표: 날짜·시장·종목·후보별 세기·수익·초과·크게 잃음, 지수)"""
    a, b = STAGE[stage]
    raw = pd.read_pickle(d / "bars11y.pkl.gz")
    mk = pd.read_csv(d / "lab/universe.csv", dtype={"code": str}).set_index("code")["market"].to_dict()
    raw.update(pd.read_pickle(d / "bars-alpha.pkl.gz"))
    ix = {m: pd.read_csv(d / f"lab/{m}.csv.gz", index_col=0, parse_dates=True) for m in ("KOSPI", "KOSDAQ")}
    days = ix["KOSPI"].index
    days = days[days <= b]                                          # 뒤 기간은 아예 안 읽음
    wk = pd.Series(days, days.to_period("W")).groupby(level=0).last()
    if len(wk) and stage == "2":
        wk = wk[:-1]
    pos = [i for i in days.get_indexer(wk) if days[i] >= pd.Timestamp(a) and i + HOLD < len(days)]
    z = np.load(d / "flow11y.npz")
    F = pd.DataFrame({w: z[c] for w, c in WHO.items()} | {"code": z["codes"][z["code"]], "date": pd.to_datetime(z["date"].astype(str))})
    F = {k: g.set_index("date")[list(WHO)] for k, g in F[F["date"] <= b].groupby("code")}
    out = []
    for k, r in raw.items():
        r = r[(r["high"] > 0) & (r["low"] > 0) & (r["volume"] > 0) & (r.index <= b)]
        if len(r) < wide.MIN or k not in F:
            continue
        h, lo, c, v = (r[x].to_numpy(float) for x in ("high", "low", "close", "volume"))
        m = mk.get(k, "KOSDAQ")
        on = wide.flags(h, lo, c, v)["on"].to_numpy(bool) & (pd.Series(c * v).rolling(20).mean().to_numpy() >= (C.LIQ_KOSPI if m == "KOSPI" else C.LIQ_KOSDAQ))
        on &= np.arange(len(c)) >= wide.MIN - 1
        on = pd.Series(on, r.index).reindex(days, fill_value=False).to_numpy()
        o, cl, tv = r["open"].reindex(days).to_numpy(float), r["close"].reindex(days).ffill().to_numpy(float), (r["close"] * r["volume"]).reindex(days).fillna(0).to_numpy(float)
        adr = (r["high"] / r["low"] - 1).rolling(20).mean().reindex(days).to_numpy(float)
        f = F[k].reindex(days).to_numpy(float) * 1e6
        for i in pos:
            if not on[i] or not o[i + 1] > 0:
                continue
            q, t = f[i - WIN + 1:i + 1], tv[i - WIN + 1:i + 1].sum()
            if np.isnan(q).any():
                continue
            p = cl[i + 1:i + HOLD + 1] / o[i + 1] - 1
            out.append((i, m, k, *(q.sum(0) / t), p[-1] - COST, p.min() < LOSS, adr[i], t / WIN, cl[i] / cl[i - WIN] - 1))
    T = pd.DataFrame(out, columns=["i", "m", "code", *WHO, "ret", "loss", *LIKE])
    for m, x in ix.items():
        x = x.reindex(days).ffill()
        s = T["m"] == m
        i = T.loc[s, "i"].to_numpy()
        T.loc[s, "ix"] = x["close"].to_numpy()[i + HOLD] / x["open"].to_numpy()[i + 1] - 1
    T["date"] = days[T["i"]]
    return T[T.groupby(["date", "m"])["code"].transform("size") >= MINN].reset_index(drop=True), ix


def judge(T: pd.DataFrame, w: str, seed: int = 33) -> dict:
    g = T.groupby(["date", "m"])
    hot = (T[w].rank(method="first").groupby([T["date"], T["m"]]).rank(pct=True) > TOPQ) & (T[w] > 0)
    A, B = T[hot], T[~hot]
    d = pd.DataFrame({"a": A.groupby(["date", "m"])["ret"].mean(), "n": A.groupby(["date", "m"]).size(), "b": B.groupby(["date", "m"])["ret"].mean(),
                      "la": A.groupby(["date", "m"])["loss"].mean(), "lb": B.groupby(["date", "m"])["loss"].mean()}).dropna().reset_index()
    avg = lambda x, z: float(np.average(x[z], weights=x["n"]))  # noqa: E731
    d["dif"] = d["a"] - d["b"]
    mo = d["date"].dt.to_period("M")
    s = pd.DataFrame({"x": d["dif"] * d["n"], "n": d["n"]}).groupby(mo).sum().to_numpy()
    r = np.random.default_rng(seed).integers(0, len(s), (10000, len(s)))
    p = (s[r, 0].sum(1) / s[r, 1].sum(1) > 0).mean()
    h1, h2 = d[d["date"] < HALF], d[d["date"] >= HALF]
    return {"많이 산 쪽": len(A), "나머지": len(B), "묶음": len(d), "달": len(s), "수익": A["ret"].mean(), "지수": A["ix"].mean(), "초과": (A["ret"] - A["ix"]).mean(),
            "나머지 수익(같은 날)": avg(d, "b"), "차이": avg(d, "dif"), "크게 잃음": avg(d, "la"), "크게 잃음 나머지": avg(d, "lb"),
            "앞": avg(h1, "dif") if len(h1) else np.nan, "뒤": avg(h2, "dif") if len(h2) else np.nan, "확률": p, "이긴 종목": (A["ret"] > 0).mean(), "이긴 종목 나머지": (B["ret"] > 0).mean(), "_g": g.ngroups}


def main() -> None:
    d, stage = Path(sys.argv[1]), sys.argv[2]
    who = sys.argv[3:] or list(WHO)
    if stage == "2" and not sys.argv[3:]:
        sys.exit("2차는 1차를 통과한 후보 이름을 적어야 한다")
    T, _ = table(d, stage)
    print(f"FLOWWHO|{stage}차|신호 {len(T)} · 주 {T['date'].nunique()} · {T['date'].min().date()} ~ {T['date'].max().date()} · 시장 {T['m'].value_counts().to_dict()} · 흐름 전체 초과 {(T['ret'] - T['ix']).mean():+.2%} · 크게 잃음 {T['loss'].mean():.1%}")
    for w in who:
        r = judge(T, w)
        ok = [r["초과"] > 0, r["차이"] >= .01, r["크게 잃음"] <= r["크게 잃음 나머지"], *([r["앞"] > 0 and r["뒤"] > 0] if stage == "1" else []), r["확률"] >= (.99 if stage == "1" else .95)]
        print(f"FLOWWHO|{stage}차|{w}|{'통과' if all(ok) else '탈락'} {''.join('OX'[not x] for x in ok)}| " + " · ".join(
            f"{k} {v:+.2%}" if k in ("수익", "지수", "초과", "나머지 수익(같은 날)", "차이", "앞", "뒤") else f"{k} {v:.1%}" if isinstance(v, float) else f"{k} {v}" for k, v in r.items() if k[0] != "_"))


if __name__ == "__main__":
    main()
