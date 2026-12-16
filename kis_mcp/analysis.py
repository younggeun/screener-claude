"""받은 OHLCV로 기술지표를 직접 계산 (트레이딩뷰 의존 줄이기)."""
from __future__ import annotations

import math

import pandas as pd


def _r(x, nd=2):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(x) or math.isinf(x) else round(x, nd)


def _ret(c: pd.Series, n: int):
    return _r((c.iloc[-1] / c.iloc[-n - 1] - 1) * 100) if len(c) > n else None


def summarize(df: pd.DataFrame, index: pd.DataFrame | None = None, index_name: str = "") -> dict:
    """일봉(open/high/low/close/volume, 오래된→최신) → 추세·변동성·거래량·상대강도 요약."""
    if df is None or len(df) < 20:
        return {"warning": "봉이 20개 미만이라 지표 계산 불가", "bars": 0 if df is None else len(df)}
    c, h, l, v = df["close"], df["high"], df["low"], df["volume"]
    ma = {n: c.rolling(n).mean() for n in (10, 20, 50, 150, 200)}
    last = c.iloc[-1]
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr14 = tr.rolling(14).mean().iloc[-1]
    w = df.iloc[-252:]
    hi52, lo52 = w["high"].max(), w["low"].min()
    v50 = v.rolling(50).mean().iloc[-1]

    def m(n):
        return _r(ma[n].iloc[-1]) if len(c) >= n else None

    out = {
        "date": df.index[-1].strftime("%Y-%m-%d"), "bars": len(df), "close": _r(last),
        "ma": {str(n): m(n) for n in ma},
        "pct_from_ma": {str(n): _r((last / ma[n].iloc[-1] - 1) * 100) if len(c) >= n else None for n in (20, 50, 200)},
        "ma200_slope_20d_pct": _r((ma[200].iloc[-1] / ma[200].iloc[-21] - 1) * 100) if len(c) >= 221 else None,
        "atr14": _r(atr14), "atr14_pct": _r(atr14 / last * 100),
        "adr20_pct": _r(((h / l - 1) * 100).iloc[-20:].mean()),
        "high_52w": _r(hi52), "low_52w": _r(lo52),
        "pct_below_52w_high": _r((1 - last / hi52) * 100), "pct_above_52w_low": _r((last / lo52 - 1) * 100),
        "volume": _r(v.iloc[-1], 0), "volume_vs_50d": _r(v.iloc[-1] / v50) if v50 else None,
        "return_pct": {k: _ret(c, n) for k, n in (("1w", 5), ("1m", 21), ("3m", 63), ("6m", 126), ("12m", 252))},
    }
    if len(c) >= 200:
        m50, m150, m200 = ma[50].iloc[-1], ma[150].iloc[-1], ma[200].iloc[-1]
        checks = {
            "close>ma150&ma200": bool(last > m150 and last > m200),
            "ma150>ma200": bool(m150 > m200),
            "ma200_rising_1m": bool(len(c) >= 221 and m200 > ma[200].iloc[-21]),
            "ma50>ma150>ma200": bool(m50 > m150 > m200),
            "close>ma50": bool(last > m50),
            "30%+_above_52w_low": bool(last >= lo52 * 1.3),
            "within_25%_of_52w_high": bool(last >= hi52 * 0.75),
        }
        out["trend_template"] = {"passed": sum(checks.values()), "of": len(checks), "checks": checks,
                                 "note": "미너비니 8개 중 RS 순위(전 종목 비교)는 제외"}
    if index is not None and len(index) > 21:
        ic = index["close"].reindex(df.index).ffill()
        rel = {}
        for k, n in (("1m", 21), ("3m", 63), ("6m", 126), ("12m", 252)):
            a, b = _ret(c, n), _ret(ic.dropna(), n)
            rel[k] = _r(a - b) if a is not None and b is not None else None
        line = c / ic
        rs_hi = bool(len(line.dropna()) >= 252 and line.iloc[-1] >= line.iloc[-252:].max() * 0.999)
        out["vs_index"] = {"index": index_name, "excess_return_pct": rel, "rs_line_at_52w_high": rs_hi}
    return out


def streak(s: pd.Series) -> int:
    """최근부터 같은 부호가 이어진 날 수. 순매수 연속 +N, 순매도 연속 -N, 0이면 0."""
    s = s.dropna()
    if s.empty or s.iloc[-1] == 0:
        return 0
    sign = 1 if s.iloc[-1] > 0 else -1
    n = 0
    for v in reversed(s.tolist()):
        if v * sign > 0:
            n += 1
        else:
            break
    return sign * n


def flow_summary(inv: pd.DataFrame, prog: pd.DataFrame | None = None) -> dict:
    """투자자(외국인·기관·개인) + 프로그램 순매수: 연속 일수, 1·5·10·20일 합계(백만원)."""
    cols = {"foreign": "foreign_amt", "inst": "inst_amt", "retail": "retail_amt"}
    df = inv[[c for c in cols.values() if c in inv]].copy()
    if prog is not None and not prog.empty:
        df = df.join(prog[["program_net_amt"]], how="outer")
        cols["program"] = "program_net_amt"
    df = df.sort_index()
    df = df[(df.fillna(0) != 0).any(axis=1)]  # 장중이라 당일분이 전부 0/빈 값이면 그 줄은 뺀다
    out = {"last_date": df.index[-1].strftime("%Y-%m-%d") if len(df) else None, "unit": "백만원",
           "streak_days": {}, "sum": {}}
    for k, c in cols.items():
        if c not in df:
            continue
        s = df[c]
        out["streak_days"][k] = streak(s)
        out["sum"][k] = {f"{n}d": _r(s.iloc[-n:].sum(), 0) for n in (1, 5, 10, 20)}
    return out
