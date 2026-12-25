"""20주선(주봉 20이평) 전략 연구. 페이지에 올리지 않는다. 한투 키 안 씀 (네이버 일봉 → 주봉).

python -m screener.weekly20 --bars 1650 --out weekly20.json

신호 (주봉 종가 기준, 진입은 다음 주 첫 거래일 시가):
  돌파  : 지난주 종가 < 20주선, 이번 주 종가 > 20주선
  눌림  : 20주선 위 8주 이상 유지 중, 이번 주 저가가 20주선 +3% 안까지 내려왔다가 종가는 20주선 위·양봉
  신고가: 종가 > 20주선, 종가가 직전 10주 고가 돌파 (주봉 박스 돌파)
공통: 거래대금 기준 통과. 특징: 20주선 상승(4주 전보다), 40주선(≈200일선) 위, 이평 수렴, 주간 거래량.
손절: 그 주 저가 −0.5% (최대 15%; 주봉 전략이라 일봉 8% 보다 넓게).
청산: w20 주 종가 20주선 아래 / w10 주 종가 10주선 아래 / ma10 일 종가 10일선 아래 / d50 일 종가 50일선 아래
      / h13 13주 보유 / r3 3R 목표(26주 안). 손절은 매일 저가로 체크. 비용 왕복 0.20% (세금만).
지수 200일선 위/아래 × 발견(≤2022)/검증(2023~) 네 칸 모두 R ≥ 0.1 인 조건만 후보. 섞은 결과(우연)와 비교.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from . import data
from .indicators import sma

TEST0 = "2021-07-01"
from .costfix import COST  # noqa: E402
MAX_STOP = 15.0
MAX_HOLD = 260          # 일 (약 52주)
EX = ("w20", "w10", "ma10", "d50", "h13", "r3")


def weekly(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(df.index.to_period("W-FRI"))
    w = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                      "close": g["close"].last(), "volume": g["volume"].sum(), "last": g.apply(lambda x: x.index[-1])})
    return w.set_index("last")


def exits(df: pd.DataFrame, i: int, stop0: float, wk_end: np.ndarray, w20: np.ndarray, w10: np.ndarray,
          m10: np.ndarray, m50: np.ndarray) -> dict | None:
    """i = 신호 주의 마지막 거래일(일봉 위치). i+1 시가 진입. 청산 규칙별 R. 안 끝난 규칙 있으면 None."""
    n = len(df)
    if i + 1 >= n:
        return None
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    e = o[i + 1]
    if e <= stop0:
        return {"cancel": True}
    stop = max(stop0, e * (1 - MAX_STOP / 100))
    r = e - stop
    sp = r / e * 100

    def R(px):
        return ((px / e - 1) * 100 - COST) / sp

    def run(rule):
        """rule(k) True → 다음 날 시가 청산. (R, 보유일)"""
        for k in range(i + 1, min(i + 1 + MAX_HOLD, n)):
            if l[k] <= stop:
                return R(min(stop, o[k]) if k > i + 1 else stop), k - i
            if rule(k):
                return (R(o[k + 1]), k - i) if k + 1 < n else (None, 0)
        if i + MAX_HOLD >= n:
            return None, 0
        return R(c[i + MAX_HOLD]), MAX_HOLD

    def target(mult, hold):
        t = e + mult * r
        for k in range(i + 1, min(i + 1 + hold, n)):
            if l[k] <= stop:
                return R(min(stop, o[k]) if k > i + 1 else stop)
            if h[k] >= t:
                return R(max(t, o[k]) if k > i + 1 else t)
        return None if i + hold >= n else R(c[i + hold])

    out, days = {}, {}
    out["w20"], days["w20"] = run(lambda k: wk_end[k] and c[k] < w20[k])
    out["w10"], days["w10"] = run(lambda k: wk_end[k] and c[k] < w10[k])
    out["ma10"], days["ma10"] = run(lambda k: c[k] < m10[k])
    out["d50"], days["d50"] = run(lambda k: c[k] < m50[k])
    out["h13"], days["h13"] = run(lambda k: k - i >= 65)
    out["r3"] = target(3, 130)
    if any(v is None for v in out.values()):
        return None
    return {k: round(v, 3) for k, v in out.items()} | {"hold_w20": days["w20"], "stop_pct": round(sp, 2),
                                                      "end": i + max(days.values())}


def signals(df: pd.DataFrame, liq_min: float) -> list[dict]:
    if len(df) < 300:
        return []
    w = weekly(df)
    wc, wl, wh, wo, wv = w["close"], w["low"], w["high"], w["open"], w["volume"]
    w20, w10, w40 = sma(wc, 20), sma(wc, 10), sma(wc, 40)
    above = wc > w20
    run_above = above.groupby((~above).cumsum()).cumsum()               # 20주선 위 연속 주 수
    mas = pd.concat([sma(wc, n) for n in (5, 10, 20)], axis=1)
    wspread = (mas.max(axis=1) - mas.min(axis=1)) / wc * 100
    sig = {
        "돌파": (wc.shift(1) < w20.shift(1)) & above,
        "눌림": (run_above.shift(1) >= 8) & (wl <= w20 * 1.03) & above & (wc > wo),
        "신고가": above & (wc > wh.shift(1).rolling(10).max()),
    }
    feats = {"w20_up": w20 > w20.shift(4), "above40": wc > w40, "w40_up": w40 > w40.shift(4),
             "wsq5": wspread.shift(1) <= 5, "wsq8": wspread.shift(1) <= 8,
             "wvol2": wv > wv.shift(1).rolling(10).mean() * 1.5}
    # 일봉 쪽 배열
    pos = pd.Series(np.arange(len(df)), index=df.index)
    wk_end = np.zeros(len(df), bool)
    wk_end[pos.loc[w.index].to_numpy()] = True
    w20d = w20.reindex(df.index).ffill().to_numpy(float)
    w10d = w10.reindex(df.index).ffill().to_numpy(float)
    c = df["close"]
    m10, m50 = sma(c, 10).to_numpy(float), sma(c, 50).to_numpy(float)
    liq = (c * df["volume"]).rolling(20).mean()
    hi252 = df["high"].rolling(252, min_periods=120).max()
    out = []
    for name, s in sig.items():
        busy = -1
        for d in w.index[s.fillna(False).to_numpy()]:
            if d < pd.Timestamp(TEST0) or liq.loc[d] < liq_min or pd.isna(w20.loc[d]):
                continue
            i = int(pos.loc[d])
            if i <= busy:
                continue
            x = exits(df, i, float(wl.loc[d]) * 0.995, wk_end, w20d, w10d, m10, m50)
            if not x or x.get("cancel"):
                continue
            busy = x.pop("end")
            out.append({"sig": name, "date": d.strftime("%Y-%m-%d"),
                        **{k: bool(v.loc[d]) for k, v in feats.items()},
                        "w20_gap": round(float((wc.loc[d] / w20.loc[d] - 1) * 100), 2),
                        "from_high": round(float((wc.loc[d] / hi252.loc[d] - 1) * 100), 1) if not pd.isna(hi252.loc[d]) else None,
                        **x})
    return out


def st(x: pd.DataFrame) -> dict:
    if not len(x):
        return {"n": 0}
    return {"n": int(len(x)), **{k: round(float(x[k].mean()), 3) for k in EX},
            "win_w20": round(float((x["w20"] > 0).mean() * 100), 1),
            "big_w20": round(float((x["w20"] >= 3).mean() * 100), 1),          # 3R 이상 큰 수익 비율
            "hold_w20": int(x["hold_w20"].median()), "stop_pct": round(float(x["stop_pct"].median()), 2)}


def conditions(t: pd.DataFrame) -> dict:
    fh = t["from_high"].fillna(-100)
    base = {s: t["sig"] == s for s in ("돌파", "눌림", "신고가")}
    feat = {"": t["sig"] != "", "20주선 상승": t["w20_up"], "40주선 위": t["above40"],
            "20주선 상승 & 40주선 위·상승": t["w20_up"] & t["above40"] & t["w40_up"],
            "주봉 수렴 ≤5%": t["wsq5"], "주봉 수렴 ≤8%": t["wsq8"], "주간 거래량 1.5배+": t["wvol2"]}
    extra = {"": t["sig"] != "", "고점 −15% 안": fh >= -15, "20주선 +10% 이내": t["w20_gap"] <= 10}
    out = {}
    for bn, bm in base.items():
        for fn, fm in feat.items():
            for en, em in extra.items():
                out[" & ".join(x for x in (bn, fn, en) if x)] = bm & fm & em
    return out


MIN_D, MIN_V, MIN_R = 40, 30, 0.10


def study(t: pd.DataFrame) -> dict:
    conds = conditions(t)
    up = t["idx_above200"]
    cells = {"위·발견": up & (t["date"] <= "2022-12-31"), "위·검증": up & (t["date"] >= "2023-01-01"),
             "아래·발견": ~up & (t["date"] <= "2022-12-31"), "아래·검증": ~up & (t["date"] >= "2023-01-01")}

    def find(tt):
        res = []
        for name, m in conds.items():
            sub = {k: tt[m & c] for k, c in cells.items()}
            if min(len(sub[k]) for k in ("위·발견", "아래·발견")) < MIN_D or min(len(sub[k]) for k in ("위·검증", "아래·검증")) < MIN_V:
                continue
            for ex in EX:
                rs = {k: float(s[ex].mean()) for k, s in sub.items()}
                if min(rs.values()) >= MIN_R:
                    res.append({"조건": name, "청산": ex, **{k: {"n": len(sub[k]), "R": round(rs[k], 3)} for k in cells}})
        return res
    found = find(t)
    found.sort(key=lambda c: -min(c[k]["R"] for k in cells))
    rng = np.random.default_rng(7)
    noise = []
    for _ in range(5):
        sh = t.copy()
        for c in cells.values():
            idx = sh.index[c]
            sh.loc[idx, list(EX)] = sh.loc[idx, list(EX)].to_numpy()[rng.permutation(len(idx))]
        noise.append(len(find(sh)))
    table = {name: {k: st(t[m & c]) for k, c in cells.items()} for name, m in conds.items() if "고점" not in name and "이내" not in name}
    years = {}
    for name in ("돌파", "눌림", "신고가", "돌파 & 20주선 상승", "눌림 & 20주선 상승 & 40주선 위·상승", "신고가 & 20주선 상승"):
        m = conds[name]
        years[name] = {y: st(t[m & (t["date"].str[:4] == y)]) for y in sorted(t["date"].str[:4].unique())}
    return {"요약": table, "연도별": years, "후보": found[:30], "후보 수": len(found), "우연 기준 후보 수(5회)": noise,
            "n_시험": len(conds) * len(EX), "기준": f"지수 위·아래 × 발견·검증 네 칸 모두 R ≥ {MIN_R} (발견 n≥{MIN_D}, 검증 n≥{MIN_V})"}


def run(bars: int) -> dict:
    index = {m: data.ohlcv(m, bars) for m in ("KOSPI", "KOSDAQ")}
    above = {m: (d["close"] > sma(d["close"], 200)) for m, d in index.items()}
    uni = data.universe()
    meta = {r.code: r.market for r in uni.itertuples()}

    def job(code):
        try:
            df = data.ohlcv(code, bars)
        except Exception:  # noqa: BLE001
            return []
        if df is None or len(df) < 300:
            return []
        m = meta[code]
        try:
            rows = signals(df, C.LIQ_KOSPI if m == "KOSPI" else C.LIQ_KOSDAQ)
        except Exception as e:  # noqa: BLE001
            print(f"[w20] {code} {e}")
            return []
        for r in rows:
            r |= {"code": code, "market": m, "idx_above200": bool(above[m].get(pd.Timestamp(r["date"]), False))}
        return rows
    rows = []
    with ThreadPoolExecutor(C.WORKERS) as ex:
        for res in ex.map(job, list(meta)):
            rows += res
    t = pd.DataFrame(rows)
    return {"n": len(t), "period": [t["date"].min(), t["date"].max()], "study": study(t)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", type=int, default=1650)
    ap.add_argument("--out", default="weekly20.json")
    a = ap.parse_args()
    rep = run(a.bars)
    Path(a.out).write_text(json.dumps(rep, ensure_ascii=False))
    for k, v in rep.items():
        print(f"## {k}: {json.dumps(v, ensure_ascii=False)}")
