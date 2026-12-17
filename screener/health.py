"""시장 체력: 장 마감 기준 근거 6가지 (코스피·코스닥 각각). 스캔이 받은 전 종목 일봉으로만 계산한다 (추가 호출 없음).

항목과 판정 (양호 / 중립 / 약화). 기준 숫자는 정해 둔 기본값이며 백테스트로 맞춘 값이 아니다.
- 지수 추세      : 20·50·200일선 위 + 50일선 5일 상승, 4개 모두면 양호, 1개 이하면 약화
- 상승·하락 종목 : 최근 10일 (상승 − 하락) 합 ÷ (10 × 종목 수). +5% 넘으면 양호, −5% 밑이면 약화
- 52주 신고·신저 : 최근 10일 평균 (신고가 − 신저가) 가 플러스이고 오늘도 신고가 ≥ 신저가면 양호, 반대면 약화
- 50일선 위 종목 : 50% 이상이고 20일 전보다 늘면 양호, 40% 미만이거나 50% 미만에서 줄면 약화
- 지수 변동성    : 20일 실현 변동성(연율)이 최근 1년 중 상위 20%면 약화, 하위 40%면 양호
- 분포일         : 최근 25일 분포일 5일 이상 약화, 2일 이하 양호
"""
from __future__ import annotations

import math

import pandas as pd

HIST = 20


def _r(x, n=1):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), n)


def _hist(s: pd.Series, n=1) -> list:
    return [_r(v, n) for v in s.iloc[-HIST:]]


def panel(prices: dict[str, pd.DataFrame], days: pd.DatetimeIndex, col: str) -> pd.DataFrame:
    return pd.DataFrame({k: d[col] for k, d in prices.items()}).reindex(days)


def market(prices: dict[str, pd.DataFrame], idx: pd.DataFrame, dist_days: int) -> dict:
    days = idx.index
    C = panel(prices, days, "close")
    H = panel(prices, days, "high")
    L = panel(prices, days, "low")
    traded = C.notna()
    chg = C.diff()
    adv = ((chg > 0) & traded).sum(axis=1)
    dec = ((chg < 0) & traded).sum(axis=1)
    unch = ((chg == 0) & traded).sum(axis=1)
    n = traded.sum(axis=1).clip(lower=1)
    net = adv - dec
    ad10 = net.rolling(10).sum() / (10 * n) * 100
    nh = ((H >= H.rolling(252, min_periods=200).max()) & traded).sum(axis=1)
    nl = ((L <= L.rolling(252, min_periods=200).min()) & traded).sum(axis=1)
    hl10 = (nh - nl).rolling(10).mean()
    ma50 = C.rolling(50).mean()
    ma200 = C.rolling(200).mean()
    b50 = ((C > ma50) & ma50.notna()).sum(axis=1) / ma50.notna().sum(axis=1).clip(lower=1) * 100
    b200 = ((C > ma200) & ma200.notna()).sum(axis=1) / ma200.notna().sum(axis=1).clip(lower=1) * 100
    ic = idx["close"]
    i20, i50, i200 = ic.rolling(20).mean(), ic.rolling(50).mean(), ic.rolling(200).mean()
    vol = ic.pct_change().rolling(20).std() * math.sqrt(252) * 100
    vol_pct = float((vol.iloc[-252:] <= vol.iloc[-1]).mean() * 100)

    last = float(ic.iloc[-1])
    checks = [last > i20.iloc[-1], last > i50.iloc[-1], last > i200.iloc[-1], i50.iloc[-1] > i50.iloc[-6]]
    k = sum(bool(x) for x in checks)
    items = []

    def add(key, label, value, sub, state, hist=None):
        items.append({"key": key, "label": label, "value": value, "sub": sub, "state": state, **({"hist": hist} if hist else {})})

    add("trend", "지수 추세", f"{k}/4", f"20일선 {'위' if checks[0] else '아래'} · 50일선 {'위' if checks[1] else '아래'} · "
        f"200일선 {'위' if checks[2] else '아래'} · 50일선 {'상승' if checks[3] else '하락'}",
        "양호" if k == 4 else "약화" if k <= 1 else "중립", _hist(ic, 2))
    a = _r(ad10.iloc[-1])
    add("ad", "상승·하락 종목", f"{int(adv.iloc[-1]):,} · {int(dec.iloc[-1]):,}",
        f"오늘 상승 {int(adv.iloc[-1]):,} · 하락 {int(dec.iloc[-1]):,} · 보합 {int(unch.iloc[-1]):,} · 10일 순상승 {a:+.1f}%",
        "양호" if a > 5 else "약화" if a < -5 else "중립", [int(x) for x in net.iloc[-HIST:]])
    h, t_nh, t_nl = _r(hl10.iloc[-1]), int(nh.iloc[-1]), int(nl.iloc[-1])
    add("hl", "52주 신고가·신저가", f"{t_nh} · {t_nl}", f"오늘 신고가 {t_nh} · 신저가 {t_nl} · 10일 평균 차 {h:+.1f}",
        "양호" if h > 0 and t_nh >= t_nl else "약화" if h < 0 and t_nl > t_nh else "중립",
        [int(x) for x in (nh - nl).iloc[-HIST:]])
    b, b_prev = _r(b50.iloc[-1]), _r(b50.iloc[-21])
    add("breadth", "50일선 위 종목", f"{b:.0f}%", f"20일 전 {b_prev:.0f}% · 200일선 위 {b200.iloc[-1]:.0f}%",
        "양호" if b >= 50 and b > b_prev else "약화" if b < 40 or (b < 50 and b < b_prev) else "중립", _hist(b50))
    v = _r(vol.iloc[-1])
    add("vol", "지수 변동성", f"{v:.1f}%", f"20일 실현 변동성(연율) · 최근 1년 중 {vol_pct:.0f}% 위치",
        "약화" if vol_pct >= 80 else "양호" if vol_pct <= 40 else "중립", _hist(vol))
    add("dist", "분포일", f"{dist_days}일", "최근 25거래일 중 지수가 거래량 늘며 0.2% 넘게 내린 날",
        "약화" if dist_days >= 5 else "양호" if dist_days <= 2 else "중립")
    good = sum(i["state"] == "양호" for i in items)
    weak = sum(i["state"] == "약화" for i in items)
    head = ("강세 근거가 우세해요" if good >= 4 and weak <= 1 else "약세 근거가 우세해요" if weak >= 4 and good <= 1
            else "강세·약세 근거가 섞여 있어요")
    return {"date": days[-1].strftime("%Y-%m-%d"), "stocks": int(n.iloc[-1]), "good": good, "weak": weak,
            "n": len(items), "headline": head, "items": items,
            "hist_dates": [d.strftime("%Y-%m-%d") for d in days[-HIST:]]}


def compute(prices: dict[str, pd.DataFrame], meta: dict, index: dict, regimes: dict) -> dict:
    out = {}
    for m in ("KOSPI", "KOSDAQ"):
        ps = {k: d for k, d in prices.items() if meta.get(k, {}).get("market") == m}
        if not ps:
            continue
        try:
            out[m] = market(ps, index[m], len((regimes.get(m) or {}).get("distribution_days") or []))
        except Exception as e:  # noqa: BLE001  보조 정보라 실패해도 스캔은 계속
            print(f"[health] {m} 실패: {type(e).__name__}: {e}")
    return out


def line(h: dict | None) -> str:
    """텔레그램·브리핑용 한 줄."""
    if not h:
        return ""
    return f"양호 {h['good']} · 약화 {h['weak']} / {h['n']}"

