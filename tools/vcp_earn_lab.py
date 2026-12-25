"""정석 + 분기 이익 증가 (연구용).  python -m tools.vcp_earn_lab

정의·통과 기준은 research/vcp-2026-12/README.md '4단계' 에 재기 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import gzip
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from screener import config as C, data
from screener.exits import Prep

from .account_lab import clean
from .index_ma50_lab import passed
from .vcp_find import find_user
from .vcp_prob_lab import GAP, N_MIN, P_UP, WIDTH, ride, stairs, touch

PERIODS = (("옛날", "2016-05-17", "2022-10-31"), ("최근", "2022-11-01", "2026-10-31"))
GROW, STALE = 1.25, 185
UNK, GOOD, WEAK, TURN = 0, 1, 2, 3
NAME = {UNK: "실적 모름", GOOD: "이익·매출 25% 이상", WEAK: "못 채움", TURN: "흑자 전환"}


def num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s.astype(str).str.replace(",", ""), errors="coerce")


def quarters(d: pd.DataFrame) -> pd.DataFrame:
    """회사·분기마다 매출·영업이익과 1년 전 값, 분기 끝, 알게 된 날. 연결이 있으면 연결."""
    d = d[d["account_nm"].isin(["매출액", "영업이익", "영업이익(손실)"])].copy()
    d["k"] = np.where(d["account_nm"] == "매출액", "rev", "op")
    for c in ("thstrm_amount", "thstrm_add_amount", "frmtrm_amount", "frmtrm_add_amount"):
        d[c] = num(d[c])
    d["end"] = pd.to_datetime(d["thstrm_dt"].astype(str).str.findall(r"\d{4}\.\d{2}\.\d{2}").str[-1], format="%Y.%m.%d", errors="coerce")
    d["filed"] = pd.to_datetime(d["rcept_no"].astype(str).str[:8], errors="coerce")
    d = d.dropna(subset=["end", "filed", "thstrm_amount"]).drop_duplicates(["stock_code", "year", "q", "fs_div", "k"])
    key = ["stock_code", "year", "fs_div", "k"]
    q3 = d[d["q"] == "3Q"].set_index(key)
    y = d[d["q"] == "4Q"].join(q3[["thstrm_add_amount", "frmtrm_add_amount", "end"]], on=key, rsuffix="_3")
    gap = (y["end"] - y["end_3"]).dt.days
    y = y[gap.between(85, 97)]
    y = y.assign(thstrm_amount=y["thstrm_amount"] - y["thstrm_add_amount_3"], frmtrm_amount=y["frmtrm_amount"] - y["frmtrm_add_amount_3"])
    d = pd.concat([d[d["q"] != "4Q"], y])[["stock_code", "year", "q", "fs_div", "k", "thstrm_amount", "frmtrm_amount", "end", "filed"]]
    w = d.pivot(index=["stock_code", "year", "q", "fs_div"], columns="k", values=["thstrm_amount", "frmtrm_amount"])
    w.columns = [("" if a.startswith("th") else "p") + b for a, b in w.columns]
    w = w.join(d.groupby(["stock_code", "year", "q", "fs_div"])[["end", "filed"]].max()).reset_index()
    w = w.dropna(subset=["rev", "op", "prev", "pop"]).sort_values("fs_div").drop_duplicates(["stock_code", "year", "q"])       # CFS 가 OFS 보다 앞
    lag, yr = (w["filed"] - w["end"]).dt.days, w["q"] == "4Q"
    late = lag > np.where(yr, 97, 52)
    w["known"] = np.where(late, w["end"] + pd.to_timedelta(np.where(yr, 92, 47), unit="D"), w["filed"])
    w["known"] = pd.to_datetime(w["known"])
    w["late"] = late
    w["state"] = np.select([w["pop"] <= 0, (w["op"] >= GROW * w["pop"]) & (w["prev"] > 0) & (w["rev"] >= GROW * w["prev"])], [np.where(w["op"] > 0, TURN, WEAK), GOOD], WEAK)
    return w.sort_values(["stock_code", "end"])


def states(w: pd.DataFrame, codes: list[str], days: pd.DatetimeIndex) -> np.ndarray:
    """날마다 그날까지(전날 접수분까지) 알려진 가장 최근 분기의 상태."""
    out = np.zeros((len(days), len(codes)), np.int8)
    col = {k: j for j, k in enumerate(codes)}
    for k, g in w.groupby("stock_code"):
        if k not in col:
            continue
        for r in g.itertuples():                                   # 분기 순서대로 덮어씀
            a, b = days.searchsorted(r.known, side="right"), days.searchsorted(r.end + pd.Timedelta(days=STALE), side="right")
            if a < b:
                out[a:b, col[k]] = r.state
    return out


def main() -> None:
    raw = pickle.load(gzip.open("bars11/bars11y.pkl.gz", "rb"))
    u = data.universe()
    mk = dict(zip(u["code"], u["market"]))
    codes = [k for k in raw if k in mk]
    col = {k: j for j, k in enumerate(codes)}
    ks = data.ohlcv("KOSPI", 3000)[["open", "close"]].astype(float)
    days = ks.index
    w = quarters(pd.concat([pd.read_csv(f, dtype={"stock_code": str, "rcept_no": str}) for f in sorted(Path("dart").glob("*.csv.gz"))]))
    print("INFO|분기 줄", len(w), "회사", w["stock_code"].nunique(), "고친 보고서로 본 비율", round(float(w["late"].mean()), 3), "상태", {NAME[k]: int(v) for k, v in w["state"].value_counts().items()})
    for c in ("005930", "000990", "138080"):
        for r in w[w["stock_code"] == c].tail(3).itertuples():
            print(f"INFO|{c} {r.end.date()} 매출 {r.rev / 1e8:.0f} (전년 {r.prev / 1e8:.0f}) 영업이익 {r.op / 1e8:.0f} (전년 {r.pop / 1e8:.0f}) 안 날 {r.known.date()} {NAME[r.state]}")
    E = states(w, codes, days)
    f = {x: pd.DataFrame({k: raw[k][x].astype(float) for k in codes}).reindex(days) for x in ("open", "high", "low", "close", "volume")}
    O, H, L = (f[x].where(f[x] > 0).to_numpy() for x in ("open", "high", "low"))
    floor = pd.Series({k: C.LIQ_KOSPI if mk[k] == "KOSPI" else C.LIQ_KOSDAQ for k in codes})
    liq = ((f["close"] * f["volume"]).rolling(20, min_periods=20).mean().ge(floor, axis=1) & (f["close"].notna().cumsum() >= C.MIN_CANDLES) & f["close"].notna()).to_numpy()
    rows = [{"g": "정석", "code": k, "date": x["date"], "ratio": np.nan} for k in codes for x in find_user(raw[k], float(floor[k]))]
    for src, last in (("old", "2022-10-31"), ("site", "2026-10-31")):
        rows += [{"g": "지금 방식", "code": r.code, "date": r.date, "ratio": float(r.stop) / float(r.entry)} for r in passed(src, last).itertuples()]
    preps, out, memo, drop = {}, [], {}, 0
    for r in rows:
        i = days.get_indexer([pd.Timestamp(r["date"])])[0]
        if r["code"] not in col or i < 0 or i + 1 >= len(days) or not PERIODS[0][1] <= r["date"] <= PERIODS[1][2]:
            continue
        j = col[r["code"]]
        if r["code"] not in preps:
            preps[r["code"]] = Prep(clean(raw[r["code"]]))
        P, e = preps[r["code"]], O[i + 1, j]
        q = P.idx.get_indexer([days[i]])[0]
        new = r["g"] == "정석"
        W = WIDTH if new else 1 - r["ratio"]
        if np.isnan(e) or W <= 0 or q < 0 or q + 1 >= len(P.c) or P.idx[q + 1] != days[i + 1]:
            drop += 1
            continue
        t = memo.get(i) if new else touch(O, H, L, i, W)
        if t is None:
            t = memo[i] = touch(O, H, L, i, W)
        ret, k, live, ups = stairs(P, q) if new else (*ride(P, q, e * (1 - W)), 0)
        kd = P.idx[k]
        kx = ks["close"].asof(kd) if live or (new and not ups) else ks["open"].asof(kd)
        ok = liq[i] & ~np.isnan(t)
        good = ok & (E[i] == GOOD)
        good[j] = False
        out.append(r | {"st": int(E[i, j]), "up": t[j], "all": t[ok].mean(), "allgood": t[good].mean() if good.sum() >= 5 else np.nan, "ret": ret, "live": live, "ups": ups, "hold": k - q,
                        "kospi": (kx / ks["open"].iloc[i + 1] - 1) * 100, "buy": str(days[i + 1].date()), "sell": str(kd.date()), "e": e})
    d = pd.DataFrame(out)
    print("INFO|뺀 것", drop, "마지막 날", days[-1].date())

    def line(tag: str, x: pd.DataFrame) -> dict:
        if len(x) < 5:
            print("RES|" + tag, "건수", len(x))
            return {"n": len(x), "오를확률": 0., "같은날모두": 100., "평균수익": 0., "코스피": 0.}
        z = x[x["up"].notna()]
        ex = (x["ret"] - x["kospi"]).groupby(x["date"].str[:7]).agg(["sum", "count"]).to_numpy()
        g = np.random.default_rng(7).integers(0, len(ex), (5000, len(ex)))
        r = {"n": len(x), "오를확률": round(z["up"].mean() * 100, 1), "같은날모두": round(z["all"].mean() * 100, 1), "같은날이익좋은종목": round(z["allgood"].mean() * 100, 1), "평균수익": round(x["ret"].mean(), 2),
             "코스피": round(x["kospi"].mean(), 2), "차이95%": np.percentile(ex[g, 0].sum(1) / ex[g, 1].sum(1), [2.5, 97.5]).round(2).tolist(), "가운데": round(x["ret"].median(), 2),
             "이익비율": round((x["ret"] > 0).mean() * 100, 1), "이익평균": round(x.loc[x["ret"] > 0, "ret"].mean(), 1), "손실평균": round(x.loc[x["ret"] <= 0, "ret"].mean(), 1), "보유일": int(x["hold"].median()),
             "+50%넘음": round((x["ret"] > 50).mean() * 100, 1), "선2번이상": round((x["ups"] > 1).mean() * 100, 1), "상위1%뺀평균": round(x["ret"].sort_values().iloc[:-max(1, len(x) // 100)].mean(), 2)}
        print(f"RES|{tag} " + json.dumps(r, ensure_ascii=False))
        return r
    ok = {k: [] for k in "1234"}
    for tag, a, b in PERIODS:
        y = d[(d["date"] >= a) & (d["date"] <= b)]
        v, now = y[y["g"] == "정석"], y[y["g"] == "지금 방식"]
        A, B = line(f"{tag} 정석+이익", v[v["st"] == GOOD]), line(f"{tag} 지금 방식", now)
        for s in (WEAK, TURN, UNK):
            line(f"{tag} 참고 정석 {NAME[s]}", v[v["st"] == s])
        line(f"{tag} 참고 정석 전체", v)
        line(f"{tag} 참고 지금 방식+이익", now[now["st"] == GOOD])
        for yr, z in v[v["st"] == GOOD].groupby(v["date"].str[:4]):
            line(f"{tag} 해 {yr}", z)
        ok["1"].append(A["n"] >= N_MIN)
        ok["2"].append(A["오를확률"] >= P_UP * 100)
        ok["3"].append(A["오를확률"] - A["같은날모두"] >= GAP * 100 and A["오를확률"] > B["오를확률"])
        ok["4"].append(A["평균수익"] > A["코스피"])
        g = v[v["st"] == GOOD]
        for r in g.sample(min(5, len(g)), random_state=3).itertuples():
            m = w[(w["stock_code"] == r.code) & (w["known"] < r.date)].iloc[-1]
            print(f"CHECK|{tag} {r.code} 신호 {r.date} 분기 {m['end'].date()} 매출 {m['prev'] / 1e8:.1f}→{m['rev'] / 1e8:.1f}억 영업이익 {m['pop'] / 1e8:.1f}→{m['op'] / 1e8:.1f}억 안 날 {m['known'].date()} 산날 {r.buy} {r.e:.0f} 먼저 {r.up} 올림 {r.ups} 판날 {r.sell} 수익 {r.ret:.2f}")
    print("JUDGE|" + json.dumps({k: "".join("O" if x else "X" for x in v) for k, v in ok.items()} | {"통과": all(map(all, ok.values()))}, ensure_ascii=False))


if __name__ == "__main__":
    main()
