"""종목별 근거와 차트 데이터.

근거는 '어떤 방법이, 어떤 조건을, 실제 숫자 몇으로 통과했는지'를 항목별로 남긴다.
각 항목: {"label", "value"(숫자를 넣은 문장), "ok": True/False/None(판정 없음·미확인)}.
"""
from __future__ import annotations

import pandas as pd

from . import config as C
from .indicators import sma


def _w(x: float) -> str:
    return f"{x:,.0f}"


def _p(x: float | None, sign: bool = True) -> str:
    if x is None:
        return "미확인"
    return f"{x:+.1f}%" if sign else f"{x:.1f}%"


def trend_items(df: pd.DataFrame, rs: int | None) -> list[dict]:
    c = df["close"]; last = float(c.iloc[-1])
    ma50, ma150, ma200 = (float(sma(c, n).iloc[-1]) for n in (50, 150, 200))
    ma200_m = float(sma(c, 200).iloc[-22])
    hi52, lo52 = float(df["high"].iloc[-252:].max()), float(df["low"].iloc[-252:].min())
    return [
        {"label": "주가 > 150·200일선", "value": f"종가 {_w(last)} · 150일 {_w(ma150)} · 200일 {_w(ma200)}",
         "ok": last > ma150 and last > ma200},
        {"label": "150일선 > 200일선", "value": f"{_w(ma150)} vs {_w(ma200)}", "ok": ma150 > ma200},
        {"label": "200일선 1개월 상승", "value": f"한 달 전 {_w(ma200_m)} → {_w(ma200)} ({_p((ma200 / ma200_m - 1) * 100)})",
         "ok": ma200 > ma200_m},
        {"label": "50일선 > 150·200일선", "value": f"50일 {_w(ma50)}", "ok": ma50 > ma150 and ma50 > ma200},
        {"label": "주가 > 50일선", "value": f"50일선 대비 {_p((last / ma50 - 1) * 100)}", "ok": last > ma50},
        {"label": "52주 저점 +30% 이상", "value": f"저점 {_w(lo52)} 대비 {_p((last / lo52 - 1) * 100)}",
         "ok": last >= lo52 * 1.30},
        {"label": "52주 고점 -25% 이내", "value": f"고점 {_w(hi52)} 대비 {_p((last / hi52 - 1) * 100)}",
         "ok": last >= hi52 * 0.75},
        {"label": "RS 70 이상", "value": f"RS {rs}" if rs is not None else "미확인", "ok": rs is not None and rs >= 70},
    ]


def rs_items(df: pd.DataFrame, s: dict) -> list[dict]:
    c = df["close"]
    rets = {n: (float(c.iloc[-1] / c.iloc[-1 - d] - 1) * 100) for n, d in (("1개월", 21), ("3개월", 63), ("6개월", 126), ("12개월", 251))}
    return [
        {"label": "RS 순위", "value": f"{s['rs']} / 99 (전 종목 중 상위 {100 - s['rs']}%)", "ok": s["rs"] >= C.RS_MIN},
        {"label": "기간 수익률", "value": " · ".join(f"{k} {_p(v)}" for k, v in rets.items()), "ok": None},
        {"label": "RS선 신고가 선행", "value": "주가보다 RS선이 먼저 신고가" if s["rs_line_lead"] else "아님",
         "ok": s["rs_line_lead"] or None},
        {"label": "주도 모멘텀주 (쿨라메기)",
         "value": ("해당" if s["leader"] else "아님") + f" (1·3·6개월 수익률 상위 {C.LEADER_TOP_PCT}% 중 ADR20 {C.LEADER_ADR_MIN}% 이상, 이 종목 ADR20 {s['adr'][20]}%)",
         "ok": s["leader"]},
    ]


def _setup_item(x: dict, close: float) -> dict:
    d = x.get("detail", {})
    dist = (close / x["pivot"] - 1) * 100 if x["pivot"] else 0
    setup = x["setup"]
    if setup.startswith("VCP"):
        cs = " → ".join(f"{v:.1f}%" for v in d.get("수축", []))
        txt = (f"{d.get('베이스시작', '')}부터 {d.get('베이스일수')}일 베이스, 수축 {cs} "
               f"(마지막 수축 {C.MAX_LAST_DEPTH}% 이하 조건). 피벗 {_w(x['pivot'])}, 현재 피벗 대비 {_p(dist)}")
    elif setup.startswith("컵핸들"):
        txt = (f"컵 {d.get('컵일수')}일·깊이 {d.get('컵깊이')}%, 손잡이 깊이 {d.get('손잡이깊이')}%. "
               f"피벗 {_w(x['pivot'])}, 현재 {_p(dist)}")
    elif setup.startswith("플랫베이스"):
        txt = f"{d.get('베이스일수')}일 횡보, 고저폭 {d.get('깊이')}%. 피벗 {_w(x['pivot'])}, 현재 {_p(dist)}"
    elif setup.startswith("플래그"):
        txt = (f"선행 상승 {d.get('선행상승')}% 뒤 {d.get('깃발일수')}일 깃발, 깃발 깊이 {d.get('깃발깊이')}%. "
               f"피벗 {_w(x['pivot'])}, 현재 {_p(dist)}")
    elif setup.startswith("EP"):
        txt = f"오늘 {_p(d.get('상승률'))}, 거래량 50일 평균의 {d.get('거래량배수')}배 (기준 +{C.EP_GAIN:.0f}% · {C.EP_VOL:.0f}배)"
    elif setup.startswith("눌림 진입"):
        txt = (f"{d.get('눌림 대기 시작')}에 손절폭만 8%를 넘어 눌림 대기였던 {x.get('origin')} 셋업. "
               f"오늘 종가가 눌림 구간까지 내려와 같은 손절가로 손절폭이 3~8% 안에 들어옴")
    elif "눌림" in setup:
        txt = (f"정배열(10일 > 20일, 20일선 상승) 중 {d.get('이평선')} {_w(d.get('이평선 값', 0))} 근처로 눌린 뒤 "
               f"종가가 {d.get('이평선 이격')}% 위에서 마감 (기준 0~{C.PULLBACK_MAX_ABOVE_MA:.0f}%)")
        if d.get("EP 날짜"):
            txt += f". 직전 EP {d['EP 날짜']} {_p(d.get('EP 상승률'))}, 거래량 {d.get('EP 거래량배수')}배"
    elif setup.startswith("2단계"):
        txt = (f"최근 {d.get('베이스일수')}일 횡보 베이스(고저폭 {d.get('깊이')}%) 상단 {_w(x['pivot'])}를 30주선 "
               f"{_w(d.get('30주선', 0))}(한 달 {_p(d.get('30주선 기울기'))}) 위에서 넘는 자리. 맨스필드 RS {_p(d.get('맨스필드 RS'))}, "
               f"돌파 거래량 기준 직전 20일 평균의 {C.WS_VOL:g}배. 현재 {_p(dist)}")
    elif "신고가 돌파" in setup:
        txt = f"종가가 직전 {C.TURTLE_DAYS}일 최고가 {_w(x['pivot'])}를 넘음. N(20일 ATR) {_w(d.get('N', 0))}, 손절은 진입가 − {C.TURTLE_STOP_N:g}N"
    else:
        txt = f"피벗 {_w(x['pivot'])}"
    return {"label": f"{x['method']} · {setup}", "value": txt + f". 구조 손절 {_w(x['stop'])}", "ok": True}


def volume_items(df: pd.DataFrame, s: dict) -> list[dict]:
    v = df["volume"]; vol50 = float(v.rolling(50).mean().iloc[-2])
    today = float(v.iloc[-1] / vol50) if vol50 else None
    a = s["adr"]
    return [
        {"label": "오늘 거래량", "value": f"50일 평균의 {today:.1f}배" if today else "미확인",
         "ok": (today >= C.BREAKOUT_VOL) if (today and s["action"] == "돌파") else None},
        {"label": "거래량 마름 (VDU)", "value": f"최근 10일 평균 = 50일 평균의 {s['vdu']:.2f}배 (기준 {C.VDU_MAX} 이하)",
         "ok": s["vdu"] <= C.VDU_MAX},
        {"label": "상승일/하락일 거래량", "value": f"{s['updown_vol']:.2f}배 (1.2 이상이면 매집 우위)", "ok": s["updown_vol"] >= 1.2},
        {"label": "변동폭 수축 (ADR)", "value": f"20일 {a[20]}% → 10일 {a[10]}% → 5일 {a[5]}%",
         "ok": s["adr_contracting"]},
        {"label": "거래대금", "value": f"20일 평균 {s['turnover_eok']:,.0f}억", "ok": None},
    ]


def earnings_items(f: dict) -> list[dict]:
    q = f.get("quarter") or "최근 분기"
    def ok(x, th):
        return None if x is None else x >= th
    return [
        {"label": f"분기 EPS ({q}, 전년 동기)", "value": _p(f.get("eps_q_yoy")) + f" (오닐 C 기준 +{C.CANSLIM_EPS_MIN:.0f}%)",
         "ok": ok(f.get("eps_q_yoy"), C.CANSLIM_EPS_MIN)},
        {"label": f"분기 매출 ({q}, 전년 동기)", "value": _p(f.get("sales_q_yoy")) + f" (기준 +{C.CANSLIM_SALES_MIN:.0f}%)",
         "ok": ok(f.get("sales_q_yoy"), C.CANSLIM_SALES_MIN)},
        {"label": "연간 EPS (전년 대비)", "value": _p(f.get("eps_a_yoy")) + f" (오닐 A 기준 +{C.CANSLIM_EPS_MIN:.0f}%)",
         "ok": ok(f.get("eps_a_yoy"), C.CANSLIM_EPS_MIN)},
    ]


def supply_items(inst: dict, close: float) -> list[dict]:
    def row(label, x, amt=None):
        if x is None:
            return {"label": label, "value": "미확인", "ok": None}
        return {"label": label, "value": f"{x:+,.0f}주 (약 {x * close / 1e8 if amt is None else amt:+,.0f}억)", "ok": x > 0}
    return [row("기관 20일 순매수", inst.get("inst_20d"), inst.get("inst_amt")),
            row("외국인 20일 순매수", inst.get("foreign_20d"), inst.get("foreign_amt"))]


def plan_items(s: dict, regime: dict) -> list[dict]:
    r = s["risk"]
    pb = s.get("pullback")
    if pb:
        how = (f"손절폭이 지금 −{pb['stop_pct_now']}%라 8% 상한을 넘어 픽에서 빠졌어요. "
               f"{_w(pb['low'])}~{_w(pb['high'])}까지 눌리면 손절폭이 3~8% 안에 들어와 진입 자리예요 "
               f"(아래쪽 끝 = {pb['floor']}). 그 전엔 기다려요")
    elif s["action"] == "대기":
        how = f"종가가 {_w(r['entry'])}(피벗 +{C.BREAKOUT_BUFFER * 100:.1f}%)를 거래량 {C.BREAKOUT_VOL}배 이상으로 넘으면 진입"
    elif s["action"] == "돌파":
        how = f"오늘 돌파 확인. 다음 날 {_w(r['entry'])} 근처, 시가가 손절가 위일 때만 진입"
    else:
        how = f"이평선 지지 확인. {_w(r['entry'])} 근처 진입, 다음 날 시가가 손절가 아래면 취소"
    return [
        {"label": "진입", "value": how, "ok": None},
        {"label": "손절", "value": (f"{_w(r['stop'])} (진입가 대비 -{r['stop_pct']}%, 주도주 {r['stop_basis']} 손절: "
                                   f"구조 손절 {_w(r['struct_stop'])}(−{r['struct_stop_pct']}%)이 8%를 넘어 ATR {_w(r['atr'])} × {C.ATR_STOP_N:g}로 대신)"
                                   if "ATR" in (r.get("stop_basis") or "") else
                                   f"{_w(r['stop'])} (진입가 대비 -{r['stop_pct']}%, 구조 손절 아래)")
                                  + (f" · 구간 위쪽 끝 {_w(pb['high'])}에서 산 기준" if pb else ""), "ok": None},
        {"label": "청산", "value": f"종가가 10일선(오늘 {_w(s['exit_ma10'])}) 아래면 다음 날 시가에 청산. 고정 목표 없이 추세를 따라가요"
                                  if s.get("exit_ma10") else "종가가 10일선 아래면 다음 날 시가에 청산", "ok": None},
        {"label": "참고", "value": f"2R {_w(r['target_2r'])} · 3R {_w(r['target_3r'])} (목표가 아니라 손익비 눈금. 닿아도 팔지 않아요. "
                                  "과거 검증 2021-07~2026-12: 10일선 청산 +98R, 3R 목표 −189R, 2R 절반 익절 −33R)", "ok": None},
    ] + ([{"label": "하락장 경고", "value": "지수가 200일선 아래예요. 과거 하락장(2021 하반기~2022)에서 이 신호들은 건당 −0.2~−0.4R이었어요. "
                                         "비중을 절반으로 줄였고(현금도 포지션), 진입하면 손절을 꼭 지키세요", "ok": False}] if s.get("bear_market") else []) + [
        {"label": "비중", "value": f"{r['position_pct']}% (기본 10% × 시장 '{regime['state']}' {int(regime['size'] * 100)}%), "
                                  f"계좌 위험 {r['account_risk_pct']}%", "ok": None},
    ]


SCORE_WHY = {
    "추세(트렌드 템플릿)": "트렌드 템플릿 8개 중 통과 수 × 2.5",
    "RS": "RS 50~99를 0~17점 + RS선 선행 3점",
    "셋업": "셋업 1개 12점, 방법이 하나 늘 때 +4, 오늘 돌파 +4",
    "거래량·변동성 수축": "ADR 수축 6 + 거래량 마름 5 + 매집 우위 4",
    "실적(C·A)": "분기 EPS 4 + 분기 매출 3 + 연간 EPS 3 (미확인이면 5)",
    "수급(I)": "기관 순매수 3 + 외국인 순매수 2 (미확인이면 2.5)",
    "타점·손익비": "10 - 손절폭(%)",
    "업종(L)": "업종 지수 1·3개월 순위 상위 1/3 +5, 하위 1/3 −5, 그 밖·미확인 0",
}


def sector_items(x: dict | None) -> list[dict]:
    if not x or not x.get("name"):
        return [{"label": "업종", "value": "미확인 (한투 업종 정보 없음)", "ok": None}]
    if not x.get("tier"):
        return [{"label": "업종", "value": f"{x['name']} (업종 지수 순위 없음)", "ok": None}]
    rel = " · ".join(f"지수 대비 {k} {v:+.1f}%p" for k, v in (("1개월", x.get("rel1m")), ("3개월", x.get("rel3m"))) if v is not None)
    return [{"label": "업종", "value": f"{x['name']} · {x['rank']}/{x['of']}위 {x['tier']}" + (f" · {rel}" if rel else ""),
             "ok": True if x["tier"] == "주도" else False if x["tier"] == "약세" else None}]


def build(df: pd.DataFrame, s: dict, regime: dict) -> dict:
    close = float(df["close"].iloc[-1])
    tt = trend_items(df, s["rs"])
    sections = [
        {"title": "셋업", "items": [_setup_item(x, close) for x in s["setups"]]},
        {"title": f"추세 템플릿 {sum(1 for i in tt if i['ok'])}/8 (미너비니)", "items": tt},
        {"title": "상대강도", "items": rs_items(df, s)},
        {"title": "거래량·변동성", "items": volume_items(df, s)},
        {"title": "실적 (오닐 C·A)", "items": earnings_items(s.get("fund") or {})},
        {"title": "수급 (오닐 I)", "items": supply_items(s.get("inst") or {}, close)},
        {"title": "업종 강도 (오닐 L)", "items": sector_items(s.get("sector"))},
        {"title": "매매 계획", "items": plan_items(s, regime)},
        {"title": f"점수 {s['score']['total']} ({s['score']['grade']})",
         "items": [{"label": k, "value": f"{v}점 · {SCORE_WHY[k]}", "ok": None} for k, v in s["score"]["parts"].items()]},
    ]
    return {"summary": summary(s, tt), "sections": sections}


def summary(s: dict, tt: list[dict]) -> str:
    main = next((x for x in s["setups"] if x["setup"] == s["main_setup"]), s["setups"][0])
    parts = [f"{'·'.join(s['methods'])} {s['main_setup']}", f"추세 템플릿 {sum(1 for i in tt if i['ok'])}/8", f"RS {s['rs']}"]
    f = s.get("fund") or {}
    if f.get("eps_q_yoy") is not None:
        parts.append(f"분기 EPS {_p(f['eps_q_yoy'])}")
    r = s["risk"]
    pb = s.get("pullback")
    if pb:
        parts.append(f"눌림 대기 {_w(pb['low'])}~{_w(pb['high'])} (지금 손절 -{pb['stop_pct_now']}%)")
    else:
        parts.append(f"손절 -{r['stop_pct']}%" + (f" ({r['stop_basis']})" if "ATR" in (r.get("stop_basis") or "") else ""))
    return ", ".join(parts)


def chart_base(df: pd.DataFrame, bars: int = 120, full_dates: bool = False) -> dict:
    """최근 bars개 봉(시고저종·거래량) + 10·20·50·200일선. 숫자는 정수로 줄여 파일을 작게."""
    c = df["close"]
    w = df.iloc[-bars:]
    out = {"d": [x.strftime("%Y-%m-%d" if full_dates else "%m-%d") for x in w.index],
           "o": w["open"].round().astype(int).tolist(), "h": w["high"].round().astype(int).tolist(),
           "l": w["low"].round().astype(int).tolist(), "c": w["close"].round().astype(int).tolist(),
           "v": w["volume"].astype(int).tolist()}
    for n in (10, 20, 50, 200):
        out[f"ma{n}"] = [None if pd.isna(x) else int(round(x)) for x in sma(c, n).iloc[-bars:]]
    return out


def chart(df: pd.DataFrame, s: dict, bars: int = 120) -> dict:
    """최근 bars개 봉 + 이평선 + 표시선. 숫자는 정수로 줄여 파일을 작게."""
    c = df["close"]
    mas = {n: sma(c, n) for n in (10, 20, 50, 200)}
    w = df.iloc[-bars:]
    out = {"d": [x.strftime("%m-%d") for x in w.index],
           "o": w["open"].round().astype(int).tolist(), "h": w["high"].round().astype(int).tolist(),
           "l": w["low"].round().astype(int).tolist(), "c": w["close"].round().astype(int).tolist(),
           "v": w["volume"].astype(int).tolist()}
    for n, m in mas.items():
        out[f"ma{n}"] = [None if pd.isna(x) else int(round(x)) for x in m.iloc[-bars:]]
    r = s["risk"]
    main = next((x for x in s["setups"] if x["setup"] == s["main_setup"]), s["setups"][0])
    out["lines"] = {"entry": r["entry"], "stop": r["stop"], "target_2r": r["target_2r"],
                    "pivot": round(main["pivot"]) if main["kind"] != "눌림" else None}
    marks = []
    for x in s["setups"]:
        d = x.get("detail", {})
        if d.get("베이스시작"):
            marks.append({"date": d["베이스시작"][5:], "text": "베이스 시작"})
        if d.get("EP 날짜"):
            marks.append({"date": d["EP 날짜"][5:], "text": "EP"})
    out["marks"] = marks
    return out


# ---------------- 조건 체크표 ----------------
def _st(ok: bool | None) -> str:
    return "unknown" if ok is None else "pass" if ok else "fail"


def _row(label: str, value: str, ok: bool | None) -> dict:
    return {"label": label, "value": value, "status": _st(ok)}


def checklist(df: pd.DataFrame, s: dict, regime: dict) -> dict:
    """픽이 판정받은 조건을 한 줄씩: 통과(pass) · 실패(fail) · 모름(unknown).

    모름은 데이터가 없어 판정 못 한 것이고 통과로 치지 않는다. 숫자는 스캔이 실제로 쓴 값.
    """
    v = df["volume"]; vol50 = float(v.rolling(50).mean().iloc[-2])
    r = s["risk"]; liq_min = (C.LIQ_KOSPI if s["market"] == "KOSPI" else C.LIQ_KOSDAQ) / 1e8
    vr = float(v.iloc[-1] / vol50) if vol50 and vol50 == vol50 else None
    tt_n = sum(bool(x) for x in s["tt"])
    groups = [{"title": "기본 필터", "items": [
        _row(f"20일 평균 거래대금 ≥ {liq_min:,.0f}억", f"{s['turnover_eok']:,.0f}억", s["turnover_eok"] >= liq_min),
        _row(f"52주 고점 {C.NEAR_HIGH_MIN:g}% 이내", _p(s["from_high_pct"]), s["from_high_pct"] >= C.NEAR_HIGH_MIN),
        _row(f"신호일 거래량 ≤ 50일 평균 × {C.CLIMAX_VOL:g} (과열 아님)", f"{vr:.1f}배" if vr else "미확인",
             None if vr is None else vr <= C.CLIMAX_VOL),
        _row(f"손절폭 {C.MIN_STOP_PCT:g}~{C.MAX_STOP_PCT:g}%", f"−{r['stop_pct']}%"
             + (f" ({r['stop_basis']} 손절 · 구조 손절은 −{r['struct_stop_pct']}%)" if "ATR" in (r.get("stop_basis") or "") else ""),
             C.MIN_STOP_PCT <= r["stop_pct"] <= C.MAX_STOP_PCT)
        if not s.get("pullback") else
        _row(f"손절폭 {C.MIN_STOP_PCT:g}~{C.MAX_STOP_PCT:g}% (오늘 종가 기준)",
             f"−{s['pullback']['stop_pct_now']}% → {_w(s['pullback']['low'])}~{_w(s['pullback']['high'])} 눌림이면 안에 들어옴", False),
        _row("시장 국면이 신규 진입 허용", f"{'코스피' if s['market'] == 'KOSPI' else '코스닥'} {regime['state']} · 비중 {int(regime['size'] * 100)}%",
             regime["size"] > 0),
    ]}]
    order = sorted(s["setups"], key=lambda x: x["setup"] != s["main_setup"])
    for x in order:
        items = list(x.get("checks") or [])
        if x["setup"].startswith("10일선 눌림"):
            items.append(_row(f"트렌드 템플릿 {C.PULLBACK_TT_MIN}/8 이상 (10일선 눌림 조건)", f"{tt_n}/8", tt_n >= C.PULLBACK_TT_MIN))
        if items:
            groups.append({"title": f"셋업 · {x['method']} {x['setup']}", "items": items})
    groups.append({"title": f"추세 템플릿 {tt_n}/8 (미너비니)",
                   "items": [_row(i["label"], i["value"], i["ok"]) for i in trend_items(df, s["rs"])]})
    groups.append({"title": "상대강도", "items": [
        _row(f"RS ≥ {C.RS_MIN}", f"RS {s['rs']}" if s["rs"] is not None else "미확인",
             None if s["rs"] is None else s["rs"] >= C.RS_MIN),
        _row("RS선이 주가보다 먼저 신고가", "예" if s["rs_line_lead"] else "아니요", bool(s["rs_line_lead"])),
        _row(f"주도 모멘텀주 (수익률 상위 {C.LEADER_TOP_PCT}% · ADR20 ≥ {C.LEADER_ADR_MIN:g}%)",
             f"ADR20 {s['adr'][20]}%", bool(s["leader"])),
    ]})
    a = s["adr"]
    groups.append({"title": "거래량·변동성", "items": [
        _row(f"거래량 마름 (10일/50일 ≤ {C.VDU_MAX})", f"{s['vdu']:.2f}배", s["vdu"] <= C.VDU_MAX),
        _row("상승일 거래량 ≥ 하락일 × 1.2 (매집)", f"{s['updown_vol']:.2f}배", s["updown_vol"] >= 1.2),
        _row("변동폭 수축 (ADR 20 > 10 > 5일)", f"{a[20]}% → {a[10]}% → {a[5]}%", bool(s["adr_contracting"])),
    ]})
    f = s.get("fund") or {}; inst = s.get("inst") or {}; sec = s.get("sector") or {}

    def ge(x, th):
        return None if x is None else x >= th

    def pos(x):
        return None if x is None else x > 0
    tier = sec.get("tier")
    groups.append({"title": "실적·수급·업종 (오닐 C·A·I·L)", "items": [
        _row(f"분기 EPS 전년 대비 ≥ +{C.CANSLIM_EPS_MIN:g}%", _p(f.get("eps_q_yoy")), ge(f.get("eps_q_yoy"), C.CANSLIM_EPS_MIN)),
        _row(f"분기 매출 전년 대비 ≥ +{C.CANSLIM_SALES_MIN:g}%", _p(f.get("sales_q_yoy")), ge(f.get("sales_q_yoy"), C.CANSLIM_SALES_MIN)),
        _row(f"연간 EPS 전년 대비 ≥ +{C.CANSLIM_EPS_MIN:g}%", _p(f.get("eps_a_yoy")), ge(f.get("eps_a_yoy"), C.CANSLIM_EPS_MIN)),
        _row("기관 20일 순매수", "미확인" if inst.get("inst_20d") is None else f"{inst['inst_20d']:+,.0f}주", pos(inst.get("inst_20d"))),
        _row("외국인 20일 순매수", "미확인" if inst.get("foreign_20d") is None else f"{inst['foreign_20d']:+,.0f}주", pos(inst.get("foreign_20d"))),
        _row("주도 업종 (업종 지수 순위 상위 1/3)",
             "미확인" if not tier else f"{sec.get('name')} {sec.get('rank')}/{sec.get('of')}위 {tier}",
             None if not tier else tier == "주도"),
    ]})
    n = {"pass": 0, "fail": 0, "unknown": 0}
    for g in groups:
        for i in g["items"]:
            n[i["status"]] += 1
    return {"counts": n, "groups": groups}


# ---------------- 돌파 뒤 다음 종가 ----------------
def breakout_level(s: dict) -> dict | None:
    """돌파 픽이 넘은 기준선: 돌파 셋업 중 가장 높은 기준선(오늘 봉 뺀 직전 봉까지 고가). EP는 기준선이 없어 뺀다."""
    xs = [x for x in s.get("setups", []) if x.get("kind") == "돌파" and not x["setup"].startswith("EP")]
    if not xs:
        return None
    x = max(xs, key=lambda x: x["pivot"])
    return {"level": round(x["pivot"]), "setup": x["setup"], "method": x["method"]}


def breakout_followup(prev: dict | None, live: dict) -> dict | None:
    """직전 스캔의 돌파 픽(픽·관심)이 그다음 확정 종가에서 기준선을 지켰는지. 실패 = 종가가 기준선 아래."""
    if not prev:
        return None
    out = []
    for tier, key in (("픽", "picks"), ("관심", "watch")):
        for i, p in enumerate(prev.get(key) or []):
            b = p.get("breakout") or (breakout_level(p) if p.get("setups") else None)
            if not b:
                continue
            d = live.get(p["code"])
            after = None if d is None else d[d.index > pd.Timestamp(prev["date"])]
            row = {"code": p["code"], "name": p["name"], "tier": tier, "rank": i + 1, "setup": b["setup"],
                   "level": b["level"], "signal_close": round(p.get("close") or 0)}
            if after is None or after.empty:
                row |= {"status": "확인 전", "next_date": None, "next_close": None, "gap_pct": None}
            else:
                c = float(after["close"].iloc[0])
                row |= {"next_date": after.index[0].strftime("%Y-%m-%d"), "next_close": round(c),
                        "gap_pct": round((c / b["level"] - 1) * 100, 2),
                        "status": "실패" if c < b["level"] else "유지"}
            out.append(row)
    return {"from_date": prev["date"], "rule": "돌파 다음 거래일 확정 종가가 돌파 기준선(직전 봉까지 고가) 아래면 실패",
            "items": out, "failed": sum(x["status"] == "실패" for x in out), "n": len(out)}
