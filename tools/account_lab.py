"""계좌처럼 굴려 코스피와 비교 + 시나리오 A~D (연구용).  python -m tools.account_lab --src old --recent site --bars bars11/bars11y.pkl.gz

기준은 research/GOAL.md · research/PLAN-SCENARIOS.md 에 재기 전에 고정. 여기서 바꾸지 않는다.
"""
from __future__ import annotations

import argparse
import gzip
import json
import pickle
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from screener import config as C, data
from screener.costfix import COST
from screener.exits import Prep, _sim

from . import bo_stats as S
from .index_ma50_lab import LAST, passed

TAX, SLOTS, RISK, CAP, SWEEP = COST / 100, 10, .005, .15, .0005
MDD_MAX, YEAR_MIN, P_MIN, LUCK_MIN = -.20, -.10, .994, .80


@dataclass(frozen=True)
class Trade:
    code: str
    sig: str
    ed: int              # 사는 날 (days 위치)
    xd: int              # 파는 날
    e: float
    x: float
    at: str              # open(시가에 팜) · mid(장중 손절) · close
    size: float
    rs: float
    vol: float
    risk: float          # 손절폭 (비율)
    px: np.ndarray       # 날마다 종가
    why: str = ""


def clean(d: pd.DataFrame) -> pd.DataFrame:
    """거래정지일의 시가·고가·저가 0 → 종가."""
    d = d[["open", "high", "low", "close", "volume"]].astype(float).copy()
    for k in ("open", "high", "low"):
        d[k] = d[k].where(d[k] > 0, d["close"])
    return d


def build(p: pd.DataFrame, bars: dict, days: pd.DatetimeIndex, rule: str) -> list[Trade]:
    out, preps, miss = [], {}, 0
    for r in p.itertuples():
        if r.code not in bars:
            miss += 1
            continue
        if r.code not in preps:
            d = clean(bars[r.code])
            preps[r.code] = (Prep(d), d["close"].reindex(days).ffill().to_numpy(float))
        P, px = preps[r.code]
        i = P.idx.get_indexer([pd.Timestamp(r.date)])[0]
        if i < 0 or i + 1 >= len(P.c):
            miss += 1
            continue
        e = P.o[i + 1]
        stop = max(float(r.stop) * e / float(r.entry) * .995, e * (1 - C.MAX_STOP_PCT / 100))      # 장부와 일봉의 수정주가 차이 맞춤
        s = _sim(P, i, stop, rule) if e > stop else None
        if s is None:
            miss += 1
            continue
        ret, hold, why = s
        k, x = i + hold, e * (1 + ret / 100)
        at = "close" if why == "기간" else "open" if why != "손절" or (hold > 1 and P.o[k] <= stop) else "mid"
        ed, xd = days.get_indexer([P.idx[i + 1], P.idx[k]])
        if min(ed, xd) < 0:
            miss += 1
            continue
        out.append(Trade(r.code, r.date, int(ed), int(xd), e, x, at, float(r.size_), float(r.rs or 0), float(r.vol_x or 0), 1 - stop / e, px, why))
    print(f"INFO|{rule} 거래 {len(out)} 못 만든 신호 {miss}")
    return out


def as_index(ts: list[Trade], o: np.ndarray, c: np.ndarray) -> list[Trade]:
    """같은 날 같은 돈으로 종목 대신 지수."""
    return [replace(t, e=o[t.ed], x=o[t.xd] if t.at == "open" else c[t.xd], px=c) for t in ts]


def account(ts: list[Trade], a: int, b: int, slots: int = SLOTS, weight=None, tax: float = TAX, slip: float = 0., idx=None,
            order=None, skip=frozenset()) -> dict:
    """a 일 종가에 1 로 시작해 b 일 종가까지. idx=(시가, 종가, 전날까지 본 켜짐): 노는 돈을 지수에. slip: 한쪽마다 불리한 비율."""
    weight = weight or (lambda t: t.size / slots)
    order = order or (lambda t: (-t.rs, -t.vol, t.code))
    by: dict[int, list[Trade]] = {}
    for t in ts:
        if a < t.ed <= b and (t.code, t.sig) not in skip and t.size > 0:
            by.setdefault(t.ed, []).append(t)
    cash, units, pos, eq = 1., 0., {}, [1.]
    pnl, full, invested, fee, took = {}, 0, [], 0., 0

    def sell(t: Trade) -> float:
        sh, paid = pos.pop(t.code)[1:]
        got = sh * t.x * (1 - slip) * (1 - tax)
        pnl[(t.code, t.sig)] = got - paid
        return got
    for d in range(a + 1, b + 1):
        for t in [v[0] for v in pos.values() if v[0].xd == d and v[0].at == "open"]:
            cash += sell(t)
        have = cash + (units * idx[0][d] if idx else 0.)
        for t in sorted(by.get(d, []), key=order):
            if t.code in pos:
                continue
            if len(pos) >= slots:
                full += 1
                continue
            amt = min(eq[-1] * weight(t), have)
            if amt <= 1e-12:
                full += 1
                continue
            pos[t.code] = (t, amt / (t.e * (1 + slip)), amt)
            cash -= amt
            have -= amt
            took += 1
        if idx:
            cur = units * idx[0][d]
            move = (cash if idx[2][d] else -cur)
            cost = abs(move) * SWEEP
            fee += cost
            units = (cur + move - (cost if move > 0 else 0)) / idx[0][d]
            cash -= move + (cost if move < 0 else 0)
        for t in [v[0] for v in pos.values() if v[0].xd == d]:
            cash += sell(t)
        stock = sum(v[1] * v[0].px[d] for v in pos.values())
        eq.append(cash + stock + (units * idx[1][d] if idx else 0.))
        invested.append(stock / eq[-1])
    for t, sh, paid in pos.values():
        pnl[(t.code, t.sig)] = sh * t.px[b] - paid
    if not idx:
        assert abs(sum(pnl.values()) - (eq[-1] - 1)) < 1e-9 and cash > -1e-9
    return {"eq": np.array(eq), "pnl": pnl, "full": full, "took": took, "inv": float(np.mean(invested))}


def perf(eq: np.ndarray, dates: pd.DatetimeIndex) -> dict:
    yrs = (dates[-1] - dates[0]).days / 365.25
    return {"cagr": (eq[-1] / eq[0]) ** (1 / yrs) - 1, "mdd": float((eq / np.maximum.accumulate(eq) - 1).min())}


def chain(parts: list[tuple[np.ndarray, pd.DatetimeIndex]], key: str) -> pd.Series:
    """기간별 계좌를 이어 해·달마다 로그수익."""
    r = pd.concat([pd.Series(np.diff(np.log(e)), index=d[1:]) for e, d in parts])
    return r.groupby(r.index.strftime(key)).sum()


def top5(pnl: dict) -> frozenset:
    return frozenset(sorted(pnl, key=pnl.get, reverse=True)[:5])


def better(s: dict, b: dict) -> bool:
    if s["cagr"] > 0 and b["cagr"] > 0:
        return s["cagr"] / -s["mdd"] > b["cagr"] / -b["mdd"]
    return s["cagr"] > b["cagr"] and s["mdd"] >= b["mdd"] - .02


def boot(x: np.ndarray, n: int = 20000) -> float:
    return float((x[np.random.default_rng(7).integers(0, len(x), (n, len(x)))].sum(1) > 0).mean())


def monthly(px: dict, days: pd.DatetimeIndex, on: np.ndarray, a: int, b: int, n: int | None, skip=frozenset()) -> dict:
    """매달 첫 거래일 시가에 고른 종목을 똑같이. n=None 이면 모든 종목. px: o·c(메운 종가)·raw(그날 거래)·rank·liq."""
    cash, sh, eq, pnl, start = 1., {}, [1.], {}, {}
    o, c = px["o"], px["c"]
    for d in range(a + 1, b + 1):
        if d == a + 1 or days[d].month != days[d - 1].month:
            val = {j: u * o[d, j] for j, u in sh.items()}
            tot = cash + sum(val.values())
            for j, v in val.items():
                pnl[start[j]] = v - pnl[start[j]]
            pick = []
            if on[d]:
                ok = px["liq"][d - 1] & np.isfinite(px["rank"][d - 1]) & px["raw"][d]
                pick = np.flatnonzero(ok)
                if n:
                    pick = pick[np.argsort(-px["rank"][d - 1][pick], kind="stable")][:n]
            k = n or max(len(pick), 1)
            want = {int(j): tot / k for j in pick if (int(j), d) not in skip}
            tax = sum(max(v - want.get(j, 0.), 0.) for j, v in val.items()) * TAX
            want = {j: v * (1 - tax / tot) for j, v in want.items()}
            cash = tot - tax - sum(want.values())
            sh = {j: v / o[d, j] for j, v in want.items()}
            start = {j: (j, d) for j in want}
            pnl |= {(j, d): want[j] for j in want}
        eq.append(cash + sum(u * c[d, j] for j, u in sh.items()))
    for j, u in sh.items():
        pnl[start[j]] = u * c[b, j] - pnl[start[j]]
    return {"eq": np.array(eq), "pnl": pnl}


def panel(bars: dict, market: dict, days: pd.DatetimeIndex) -> dict:
    codes = [k for k in bars if k in market]
    get = lambda f: pd.DataFrame({k: f(bars[k]) for k in codes}).reindex(days)  # noqa: E731
    raw = get(lambda d: d["open"].astype(float))
    c = get(lambda d: d["close"].astype(float))
    tv = get(lambda d: d["close"].astype(float) * d["volume"].astype(float)).rolling(20, min_periods=20).mean()
    floor = np.array([C.LIQ_KOSPI if market[k] == "KOSPI" else C.LIQ_KOSDAQ for k in codes])
    cf = c.ffill()
    o = raw.where(raw > 0).fillna(cf)
    return {"codes": codes, "o": o.to_numpy(), "c": cf.to_numpy(), "raw": (raw > 0).to_numpy(), "liq": (tv >= floor).to_numpy(),
            "rank": (cf.shift(21) / cf.shift(126) - 1).where(c.shift(126).notna()).to_numpy()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="old")
    ap.add_argument("--recent", default="site")
    ap.add_argument("--bars", default="bars11/bars11y.pkl.gz")
    a = ap.parse_args()
    bars = pickle.load(gzip.open(a.bars, "rb"))
    ix = {m: clean(data.ohlcv(m, 3000)) for m in ("KOSPI", "KOSDAQ")}
    K = ix["KOSPI"]
    days = K.index
    ko, kc = K["open"].to_numpy(float), K["close"].to_numpy(float)
    kq = ix["KOSDAQ"]["close"].reindex(days).ffill().to_numpy(float)
    on = (K["close"] > K["close"].rolling(200).mean()).shift(1).fillna(False).to_numpy(bool)      # 전날 종가로 판단
    r4 = lambda v: round(float(v), 4)  # noqa: E731
    T, span = {}, {}
    for tag, src, last in (("옛날", a.src, LAST), ("최근", a.recent, "9999")):
        p = passed(src, last)
        p["size_"] = p["size"].fillna(1.)
        T[tag] = {"card": build(p, bars, days, "card"), "choch": build(p, bars, days, "choch")}
        led = dict(zip(zip(p["code"], p["date"]), pd.to_numeric(p["card_pnl"])))
        diff = np.array([abs((t.x / t.e - 1) * 100 - COST - led[(t.code, t.sig)]) for t in T[tag]["card"]])
        print(f"INFO|{tag} 장부 손익과 차이 0.1%p 이내 {np.mean(diff < .1):.3f} (장부 비용이 0.25면 0.05 차이), 최대 {diff.max():.2f}, 최저 거래 {min(t.x / t.e for t in T[tag]['card']) - 1:.3f}")
        i0 = days.get_indexer([pd.Timestamp(p["date"].min())])[0]
        i1 = int(days.searchsorted(pd.Timestamp(LAST if tag == "옛날" else S.load_exits(src)["date"].max()), side="right") - 1)
        span[tag] = (int(i0), i1)
        print(f"INFO|{tag} {days[i0].date()} ~ {days[i1].date()} 신호 {len(p)} 비중0 {int((p['size_'] == 0).sum())}")
    P = panel(bars, dict(zip((u := data.universe())["code"], u["market"])), days)
    idx = (ko, kc, on)
    runs = {
        "1 지금": lambda t, s, skip: account(T[t]["card"], *s, skip=skip),
        "A 노는 돈 지수": lambda t, s, skip: account(T[t]["card"], *s, idx=idx, skip=skip),
        "B 저점 따라": lambda t, s, skip: account(T[t]["choch"], *s, skip=skip),
        "C 크기 조절": lambda t, s, skip: account(T[t]["card"], *s, weight=lambda x: min(CAP, RISK / x.risk) * x.size, skip=skip),
        "D 센 종목": lambda t, s, skip: monthly(P, days, on, *s, SLOTS, skip=skip),
        "진단 종목 대신 코스피": lambda t, s, skip: account(as_index(T[t]["card"], ko, kc), *s, tax=0., skip=skip),
        "진단 비중 100%": lambda t, s, skip: account([replace(x, size=1.) for x in T[t]["card"]], *s, skip=skip),
        "진단 5종목": lambda t, s, skip: account(T[t]["card"], *s, slots=5, skip=skip),
        "진단 20종목": lambda t, s, skip: account(T[t]["card"], *s, slots=20, skip=skip),
        "진단 0.3%p 불리": lambda t, s, skip: account(T[t]["card"], *s, slip=.0015, skip=skip),
        "비교 모든 종목": lambda t, s, skip: monthly(P, days, on, *s, None, skip=skip),
        "비교 지수 200일선": lambda t, s, skip: account([], *s, idx=idx),
    }
    bench = {t: {"코스피": kc[s[0]:s[1] + 1], "코스닥": kq[s[0]:s[1] + 1]} for t, s in span.items()}
    dd = {t: days[s[0]:s[1] + 1] for t, s in span.items()}
    allp, eqs = {}, {}
    for t in span:
        for n, e in bench[t].items():
            allp[(n, t)] = perf(e, dd[t])
            print(f"RES|{n} {t} " + json.dumps({k: r4(v) for k, v in allp[(n, t)].items()}))
    for n, fn in runs.items():
        for t, s in span.items():
            r = fn(t, s, frozenset())
            m = perf(r["eq"], dd[t])
            if r["pnl"]:
                m["cagr5"] = perf(fn(t, s, top5(r["pnl"]))["eq"], dd[t])["cagr"]
            allp[(n, t)], eqs[(n, t)] = m, r["eq"]
            print(f"RES|{n} {t} " + json.dumps({k: r4(v) for k, v in m.items()} | {k: r4(r[k]) for k in ("inv", "full", "took") if k in r}))
            if n == "1 지금":
                tr = {(x.code, x.sig): x for x in T[t]["card"]}
                for q in list(np.random.default_rng(3).permutation(sorted(r["pnl"])))[:5]:
                    x = tr[tuple(q)]
                    print(f"TRADE|{t} {x.code} 신호 {x.sig} 산날 {days[x.ed].date()} {x.e:.0f} 판날 {days[x.xd].date()} {x.x:.0f} {x.why} {x.at}")
    # 결과를 본 뒤 더한 점검 (판정에 안 씀): D 가 실제로 산 것, 같은 시장 지수로 바꿔 샀을 때
    for t, s in span.items():
        q = sorted(monthly(P, days, on, *s, SLOTS)["pnl"].items(), key=lambda v: v[1])
        for (j, d), v in q[:4] + q[-3:]:
            nx = next((k for k in range(d + 1, s[1] + 1) if days[k].month != days[k - 1].month), s[1])
            print(f"PICK|{t} {P['codes'][j]} {days[d].date()} {P['o'][d, j]:.0f} → {days[nx].date()} {P['o'][nx, j]:.0f} ({P['o'][nx, j] / P['o'][d, j] - 1:+.1%}) 순위 수익 {P['rank'][d - 1, j]:+.0%}")
        m = dict(zip(u["code"], u["market"]))
        O, Q = ix["KOSDAQ"]["open"].reindex(days).ffill().to_numpy(float), kq
        own = [y for x in T[t]["card"] for y in as_index([x], *((ko, kc) if m.get(x.code) == "KOSPI" else (O, Q)))]
        r = account(own, *s, tax=0.)
        nq = np.mean([m.get(x.code) == "KOSDAQ" for x in T[t]["card"]])
        print(f"RES|참고 종목 대신 같은 시장 지수 {t} " + json.dumps({k: r4(v) for k, v in perf(r["eq"], dd[t]).items()} | {"코스닥 비율": r4(nq)}, ensure_ascii=False))
    by = {n: chain([(eqs[(n, t)], dd[t]) for t in span], "%Y") for n in runs}
    by |= {n: chain([(bench[t][n], dd[t]) for t in span], "%Y") for n in ("코스피", "코스닥")}
    for n, y in by.items():
        print(f"YEAR|{n} " + json.dumps({k: r4(np.expm1(v)) for k, v in y.items()}))
    km = chain([(bench[t]["코스피"], dd[t]) for t in span], "%Y-%m")
    for n in ("1 지금", "A 노는 돈 지수", "B 저점 따라", "C 크기 조절", "D 센 종목"):
        g = {t: allp[(n, t)] for t in span}
        line = [all(g[t]["cagr"] > allp[("코스피", t)]["cagr"] for t in span), all(g[t]["mdd"] >= MDD_MAX for t in span),
                bool(np.expm1(by[n].min()) >= YEAR_MIN)]
        out = {"합격선": "".join("O" if x else "X" for x in line), "p": round(boot((chain([(eqs[(n, t)], dd[t]) for t in span], "%Y-%m") - km).to_numpy()), 4)}
        if n != "1 지금":
            base = {t: allp[("1 지금", t)] for t in span}
            rest = [all(better(g[t], base[t]) for t in span), out["p"] >= P_MIN, all(g[t]["cagr5"] >= base[t]["cagr5"] for t in span)]
            if n.startswith("D"):
                rest.append(all(g[t]["cagr"] > allp[("비교 모든 종목", t)]["cagr"] for t in span))
            out |= {"나머지": "".join("O" if x else "X" for x in rest), "통과": all(line + rest), "나아짐": all(rest)}
        print(f"JUDGE|{n} " + json.dumps(out, ensure_ascii=False))
    rng, win, cag = np.random.default_rng(11), 0, {t: [] for t in span}
    for _ in range(200):
        key = {}
        f = lambda x: key.setdefault((x.code, x.sig), rng.random())  # noqa: B023,E731
        c = {t: perf(account(T[t]["card"], *s, order=f)["eq"], dd[t])["cagr"] for t, s in span.items()}
        win += all(c[t] > allp[("코스피", t)]["cagr"] for t in span)
        for t in span:
            cag[t].append(c[t])
    print("LUCK|" + json.dumps({"코스피 이긴 비율": win / 200} | {t: [r4(q) for q in np.percentile(v, [5, 50, 95])] for t, v in cag.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
