"""과거 검증(백테스트).  python -m screener.backtest --out site --bars 1100

매일 밤 스캔과 '같은 코드'(scan.analyse)를 과거 날짜마다 그날까지의 봉만 넣어 다시 돌린다.

규칙
- 신호: 그날 종가 기준으로 '돌파' 또는 '눌림'이 나온 셋업만 (대기는 아직 진입 전이라 제외. 실제로 돌파하면 그날 '돌파'로 잡힌다).
- 진입: 다음 거래일 시가. 시가가 이미 손절가 이하면 진입 취소.
- 손절: 스캐너가 낸 구조 손절. 진입가 대비 8%를 넘으면 -8%로 맞춤.
- 목표: 3R (손절폭의 3배 위). 같은 날 손절과 목표가 모두 닿으면 손절로 친다 (보수적).
- 시간 청산: 20거래일 뒤 종가.
- 비용: 왕복 0.25% (거래세·수수료·약간의 슬리피지) 를 수익률에서 뺌.
- 같은 종목은 앞 거래가 끝나기 전에는 새로 들어가지 않음 (기법별, 전체 각각).
- 승: 비용 뺀 수익률 > 0. R = 비용 뺀 수익률 / 손절폭.
- '국면 반영'은 그날 시장 국면이 방어(신규 비중 0%)이면 진입하지 않은 결과 (겹침 규칙도 따로 적용).

한계
- 종목 목록은 오늘 상장된 종목 기준이라, 그사이 상장폐지된 종목이 빠진다 (생존 편향, 결과가 실제보다 좋게 나올 수 있음).
- 실적·수급은 그 시점 값을 구할 수 없어 쓰지 않는다. 셋업 판정은 원래 실적을 쓰지 않으므로 신호는 같고,
  점수 순위(오늘 픽 상위 10)는 재현하지 않는다. 즉 '이 스크리너가 낸 모든 진입 신호'의 성적이다.
- 장중 진입(피벗 돌파 순간, 시가 범위 고점)은 일봉으로 재현할 수 없어 다음 날 시가로 통일했다.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from . import data, scan
from .indicators import sma
from .regime import regime

try:
    from kis import sectors as ksec
    from kis.client import KisClient, KisError
    from kis.sectorsnap import is_industry
except ImportError:  # pragma: no cover
    ksec = None

COST = 0.25          # 왕복 비용 %
TARGET_R = 3.0
HOLD = 20
WARMUP = 300         # 스캔과 같은 300봉을 넣는다
PASS_LINE = 30.0     # 사용자 기준: 승률 30% 이상

G: dict = {}         # 작업 프로세스가 fork로 물려받는 공용 데이터


# ---------------- 날짜별 단면 (RS·주도주·유동성·국면) ----------------
def panels(prices: dict[str, pd.DataFrame], meta: dict, index: dict, test_days: pd.DatetimeIndex) -> dict:
    days = index["KOSPI"].index
    close = pd.DataFrame({k: d["close"] for k, d in prices.items()}).reindex(days)
    high = pd.DataFrame({k: d["high"] for k, d in prices.items()}).reindex(days)
    low = pd.DataFrame({k: d["low"] for k, d in prices.items()}).reindex(days)
    vol = pd.DataFrame({k: d["volume"] for k, d in prices.items()}).reindex(days)
    # 거래정지일은 직전 종가로 (수익률 계산용). 거래 자체는 종목 자신의 봉으로만 한다.
    cf = close.ffill()
    wr = sum(w * (cf / cf.shift(n) - 1) for n, w in C.RS_WEIGHTS)
    traded = close.notna() & (close.notna().cumsum() >= C.MIN_CANDLES)
    wr = wr.where(traded)
    rs = (wr.rank(axis=1, pct=True) * 98 + 1).round()
    top = pd.DataFrame(False, index=days, columns=close.columns)
    for n in (21, 63, 126):
        r = (cf / cf.shift(n) - 1).where(traded)
        top |= r.ge(r.quantile(1 - C.LEADER_TOP_PCT / 100, axis=1), axis=0)
    adr20 = ((high / low - 1) * 100).rolling(20, min_periods=15).mean()
    leader = top & (adr20 >= C.LEADER_ADR_MIN)
    liq = (close * vol).rolling(20, min_periods=15).mean()
    mk = pd.Series({k: meta[k]["market"] for k in close.columns})
    floor = mk.map({"KOSPI": C.LIQ_KOSPI, "KOSDAQ": C.LIQ_KOSDAQ})
    liq_ok = liq.ge(floor, axis=1)
    above = (close > close.rolling(50).mean()).where(traded)
    reg = {}
    for m in ("KOSPI", "KOSDAQ"):
        cols = mk[mk == m].index
        br = (above[cols].sum(axis=1) / traded[cols].sum(axis=1).clip(lower=1) * 100).round(1)
        idx = index[m]
        reg[m] = {d: regime(idx.loc[:d], None if pd.isna(br.get(d)) else float(br[d]))["size"] for d in test_days}
    return {"rs": rs, "leader": leader, "liq_ok": liq_ok, "regime": reg}


# ---------------- 종목 하나 걷기 ----------------
def _plan(setups: list[dict], close: float, size: float) -> tuple[dict, dict] | None:
    """진입 가능한(돌파·눌림) 셋업 중 손절폭이 가장 좁은 것."""
    plans = [(scan.risk_plan(x, close, max(size, 0.5)), x) for x in setups if x["kind"] in ("돌파", "눌림")]
    plans = [p for p in plans if p[0]]
    return min(plans, key=lambda p: p[0]["stop_pct"]) if plans else None


def _exit(df: pd.DataFrame, i: int, stop: float) -> dict | None:
    """i일 종가 신호 → i+1 시가 진입. 끝나지 않았으면 None."""
    if i + 1 >= len(df):
        return None
    entry = float(df["open"].iloc[i + 1])
    if entry <= stop:
        return {"status": "취소"}
    stop = max(stop, entry * (1 - C.MAX_STOP_PCT / 100))
    risk = entry - stop
    target = entry + TARGET_R * risk
    for k in range(i + 1, min(i + 1 + HOLD, len(df))):
        bar = df.iloc[k]
        if bar["low"] <= stop:
            px, why = (min(stop, float(bar["open"])) if k > i + 1 else stop), "손절"
            break
        if bar["high"] >= target:
            px, why = (max(target, float(bar["open"])) if k > i + 1 else target), "목표"
            break
    else:
        if i + HOLD >= len(df):
            return None
        k = i + HOLD
        px, why = float(df["close"].iloc[k]), "기간"
    ret = (px / entry - 1) * 100 - COST
    stop_pct = risk / entry * 100
    return {"status": "완료", "entry": round(entry), "stop": round(stop), "exit": round(px), "why": why,
            "ret": round(ret, 2), "r": round(ret / stop_pct, 3), "hold": k - i, "exit_i": k}


def walk(code: str) -> list[dict]:
    df = G["prices"][code]; meta = G["meta"][code]; P = G["panels"]
    c, v = df["close"], df["volume"]
    vol50 = v.rolling(50).mean().shift(1)
    vol20 = v.rolling(20).mean().shift(1)
    ma10, ma20 = sma(c, 10), sma(c, 20)
    clv = ((c - df["low"]) / (df["high"] - df["low"]).replace(0, np.nan)).fillna(0.5)
    ep = (c.pct_change() * 100 >= C.EP_GAIN) & (v >= vol50 * C.EP_VOL)
    ep40 = ep.rolling(C.EP_LOOKBACK, min_periods=1).max().astype(bool)
    hi55 = df["high"].shift(1).rolling(C.TURTLE_DAYS).max()
    leader = P["leader"][code].reindex(df.index).fillna(False).astype(bool)
    liq = P["liq_ok"][code].reindex(df.index).fillna(False).astype(bool)
    rs = P["rs"][code].reindex(df.index)
    # 값싼 사전 거르기 (판정 자체는 scan.analyse가 한다). 아래 중 하나라도 맞는 날만 분석:
    # 거래량 돌파(50일 평균 1.5배 또는 20일 평균 2배, 종가가 당일 범위 위쪽) · 55일 신고가 · EP · 10/20일선 눌림 후보
    brk = ((v >= vol50 * C.BREAKOUT_VOL) | (v >= vol20 * C.WS_VOL)) & (clv >= C.BREAKOUT_CLV)
    pull = (ma10 > ma20) & (ma20 > ma20.shift(5)) & (leader | ep40) & (clv >= 0.5)
    gate = liq & (brk | (c > hi55) | pull | ep)
    test0 = G["test0"]
    out, open_until = [], {}
    pos = np.flatnonzero(gate.to_numpy() & (df.index >= test0))
    for i in pos:
        if i < WARMUP - 40:
            continue
        d = df.index[i]
        sub = df.iloc[max(0, i - WARMUP + 1):i + 1]
        r = rs.iloc[i]
        ctx = {"rs": {code: None if pd.isna(r) else int(r)}, "leaders": {code} if leader.iloc[i] else set(),
               "regimes": {meta["market"]: {"size": 1.0}}, "index": G["index"]}
        try:
            s = scan.analyse(code, meta, sub, ctx)
        except Exception:  # noqa: BLE001
            continue
        if not s:
            continue
        size = G["panels"]["regime"][meta["market"]].get(d, 1.0)
        groups = {"전체": s["setups"]} | {m: [x for x in s["setups"] if x["method"] == m] for m in s["methods"]}
        for who, setups in groups.items():
            p = None
            for variant in ("all", "regime"):
                if variant == "regime" and size <= 0:
                    continue                          # 방어 국면: 신규 진입 없음
                if open_until.get((who, variant), -1) >= i:
                    continue
                p = p or _plan(setups, float(c.iloc[i]), size)
                if not p:
                    break
                x = _exit(df, i, p[0]["stop"])
                if not x or x["status"] != "완료":
                    break
                open_until[(who, variant)] = x["exit_i"]
                out.append({"who": who, "variant": variant, "code": code, "name": meta["name"],
                            "date": d.strftime("%Y-%m-%d"), "setup": p[1]["setup"], "method": p[1]["method"],
                            **{k: x[k] for k in ("entry", "stop", "exit", "why", "ret", "r", "hold")}})
    return out


# ---------------- 집계 ----------------
def stats(t: pd.DataFrame) -> dict:
    if t.empty:
        return {"n": 0}
    win = t[t["ret"] > 0]; loss = t[t["ret"] <= 0]
    wr = float(len(win) / len(t) * 100)
    avg_w = float(win["r"].mean()) if len(win) else 0.0
    avg_l = float(loss["r"].mean()) if len(loss) else 0.0
    gain, lost = win["ret"].sum(), -loss["ret"].sum()
    return {"n": int(len(t)), "win_rate": round(wr, 1), "pass": wr >= PASS_LINE,
            "avg_win_r": round(avg_w, 2), "avg_loss_r": round(avg_l, 2),
            "expectancy_r": round(float(t["r"].mean()), 3), "avg_ret": round(float(t["ret"].mean()), 2),
            "profit_factor": round(float(gain / lost), 2) if lost else None,
            "stop_rate": round(float((t["why"] == "손절").mean() * 100), 1),
            "target_rate": round(float((t["why"] == "목표").mean() * 100), 1),
            "time_rate": round(float((t["why"] == "기간").mean() * 100), 1),
            "avg_hold": round(float(t["hold"].mean()), 1),
            "by_year": {str(y): {"n": int(len(g)), "win_rate": round(float((g["ret"] > 0).mean() * 100), 1),
                                 "expectancy_r": round(float(g["r"].mean()), 3)}
                        for y, g in t.groupby(t["date"].str[:4])},
            "by_setup": {k: {"n": int(len(g)), "win_rate": round(float((g["ret"] > 0).mean() * 100), 1),
                             "expectancy_r": round(float(g["r"].mean()), 3)}
                         for k, g in t.groupby(t["setup"].str.replace(r" \(EP 후\)", "", regex=True))}
            if "setup" in t else {}}


def summarize(trades: list[dict], period: tuple[str, str], n_stocks: int, secs: dict) -> dict:
    t = pd.DataFrame(trades)
    out = {"generated_at": datetime.now(scan.KST).isoformat(timespec="seconds"), "strategy_version": C.STRATEGY_VERSION,
           "period": {"start": period[0], "end": period[1]}, "stocks": n_stocks, "pass_line": PASS_LINE,
           "rules": __doc__.strip(), "seconds": secs,
           "exit": {"target_r": TARGET_R, "hold": HOLD, "cost_pct": COST, "max_stop_pct": C.MAX_STOP_PCT}}
    if t.empty:
        out |= {"regime": {}, "all": {}, "recent": []}
        return out
    for key in ("regime", "all"):
        sub = t[t["variant"] == key]
        out[key] = {who: stats(sub[sub["who"] == who]) for who in ("전체", *C.METHODS)}
    rec = t[(t["who"] == "전체") & (t["variant"] == "regime")].sort_values("date").tail(40)
    out["recent"] = rec[["date", "code", "name", "setup", "method", "entry", "stop", "exit", "why", "ret", "r", "hold"]] \
        .iloc[::-1].to_dict("records")
    return out


# ---------------- 업종 강도별 성적 (한투 업종 지수, 키 있을 때만) ----------------
def sector_edge(trades: list[dict], bars: int) -> dict | None:
    """신호 날짜 종가 기준 업종 강도(주도·중립·약세)별 성적. 업종 분류는 오늘 기준 (과거 분류 변경은 반영 못 함)."""
    if ksec is None or not trades:
        return None
    try:
        c = KisClient()
    except KisError as e:
        print(f"[sector_edge] 한투 키 없음 → 생략 ({e.msg_cd})")
        return None
    t = pd.DataFrame(trades)
    t = t[t["who"] == "전체"].copy()
    t0 = time.time()
    smap = ksec.stock_map(c, sorted(t["code"].unique()))
    closes: dict[str, dict[str, pd.Series]] = {}
    for mk in ("KOSPI", "KOSDAQ"):
        qs = [q for q in c.sector_quotes(mk) if is_industry(q["code"], q["name"], mk)]

        def one(q):
            try:
                return q["name"], c.index_daily(q["code"], bars)["close"]
            except KisError:
                return q["name"], None
        with ThreadPoolExecutor(4) as ex:
            closes[mk] = {n: s for n, s in ex.map(one, qs) if s is not None and len(s) > 64}
    memo: dict = {}

    def tier(code, date):
        x = smap.get(code)
        if not x or not x.get("sector") or not closes.get(x["market"]):
            return "미확인"
        key = (x["market"], date)
        if key not in memo:
            memo[key] = ksec.asof(closes[x["market"]], date)
        return (memo[key].get(x["sector"]) or {}).get("tier") or "미확인"
    t["sector_tier"] = [tier(cd, d) for cd, d in zip(t["code"], t["date"])]
    keys = ("n", "win_rate", "expectancy_r", "avg_ret", "profit_factor", "stop_rate", "target_rate")
    out = {"basis": "신호일 종가 기준 업종 지수 1·3개월 순위 평균. 상위 1/3 주도, 하위 1/3 약세. 업종 분류는 현재 기준.",
           "seconds": round(time.time() - t0),
           "sectors": {mk: len(v) for mk, v in closes.items()}, "mapped": sum(1 for v in smap.values() if v.get("sector"))}
    for variant in ("regime", "all"):
        sub = t[t["variant"] == variant]
        out[variant] = {k: {x: stats(g).get(x) for x in keys}
                        for k in ("주도", "중립", "약세", "미확인") if len(g := sub[sub["sector_tier"] == k])}
    return out


def run(out: Path, bars: int, procs: int) -> dict:
    t0 = time.time()
    index = {m: data.ohlcv(m, bars) for m in ("KOSPI", "KOSDAQ")}
    uni = data.universe()
    meta = {r.code: {"name": r.name, "market": r.market} for r in uni.itertuples()}

    def job(code):
        try:
            return code, data.ohlcv(code, bars)
        except Exception:  # noqa: BLE001
            return code, None
    prices = {}
    with ThreadPoolExecutor(C.WORKERS) as ex:
        for code, df in ex.map(job, list(meta)):
            if df is not None and len(df) >= C.MIN_CANDLES + 60:
                prices[code] = df
    t_fetch = time.time() - t0
    days = index["KOSPI"].index
    test0 = days[min(WARMUP, len(days) - 1)]
    test_days = days[days >= test0]
    P = panels(prices, meta, index, test_days)
    g = {"prices": prices, "meta": meta, "panels": P, "index": index, "test0": test0}
    G.update(g)
    t1 = time.time()
    trades: list[dict] = []
    with Pool(procs) as pool:            # fork로 G를 그대로 물려받는다
        for res in pool.imap_unordered(walk, list(prices), chunksize=8):
            trades += res
    secs = {"fetch": round(t_fetch), "walk": round(time.time() - t1), "total": round(time.time() - t0)}
    rep = summarize(trades, (test_days[0].strftime("%Y-%m-%d"), test_days[-1].strftime("%Y-%m-%d")), len(prices), secs)
    try:
        rep["by_sector"] = sector_edge(trades, bars)
    except Exception as e:  # noqa: BLE001  검증 보조라 실패해도 백테스트 결과는 저장
        print(f"[sector_edge] 실패: {type(e).__name__}: {e}")
        rep["by_sector"] = None
    out.mkdir(parents=True, exist_ok=True)
    (out / "backtest.json").write_text(json.dumps(rep, ensure_ascii=False, default=str))
    return rep


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--bars", type=int, default=1100)
    ap.add_argument("--procs", type=int, default=os.cpu_count() or 2)
    a = ap.parse_args()
    r = run(Path(a.out), a.bars, a.procs)
    print(json.dumps({"by_sector": r.get("by_sector")}, ensure_ascii=False))
    print(json.dumps({"period": r["period"], "stocks": r["stocks"], "seconds": r["seconds"],
                      "regime": {k: {x: v.get(x) for x in ("n", "win_rate", "expectancy_r")} for k, v in r.get("regime", {}).items()}},
                     ensure_ascii=False))
