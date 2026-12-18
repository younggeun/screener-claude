"""가격 레벨 지도 (종목 분석 '한 장'). 정적 SVG, 스크립트 없음 — 좌표는 여기서 미리 계산한다.

python -m tools.levelmap daily.csv --index kospi.csv --name 코리아써키트 --code 007810 --out map.svg \
    --level 84800:저항:res --level 79500:피벗:pivot ...

규격 (kr-stock-analysis 스킬의 '가격 레벨 지도 규격' + 2026-12-18 추가분):
- 최근 N거래일 고저 막대(흐린 회색) + 종가선(굵게). 캔들 없음.
- 레벨 가로 점선 + 오른쪽 라벨 박스(선과 같은 색). 겹치면 아래로 밀고 지시선.
  색: 저항·손절 빨강 / 피벗·이평 주황 / 지지·CHoCH·BOS 초록 / 매물대(POC·VAH·VAL) 보라 / 현재가 회색 실선
- 추가: VCP 수축 구간 음영 + 깊이(T1 −x%) — 스캐너와 같은 zigzag 판정
- 추가: 아래 띠에 RS선 (종목 ÷ 지수, 창 시작 = 100), 창 안 신고가면 점 표시
- 추가: 바닥글 = 기준 시각 · 출처 · 일봉 근사 표시
- 추가: 가격 축 눈금은 깔끔한 숫자(1·2·2.5·5×10^n 간격)
"""
from __future__ import annotations

import argparse
import math
from html import escape
from pathlib import Path

import pandas as pd

from screener import config
from screener.indicators import zigzag

COL = {"fib": "#1D9E75", "res": "#E24B4A", "stop": "#E24B4A", "pivot": "#BA7517", "ma": "#BA7517", "sup": "#1D9E75",
       "choch": "#1D9E75", "vp": "#7F77DD", "now": "#5E5E5E"}
W, PAD_L, PAD_R = 1000, 56, 196
TOP, MAIN_H, GAP, VOL_H, RS_H, FOOT = 64, 400, 30, 70, 80, 46
MA_COL = {10: "#E0A030", 20: "#3FA79B", 50: "#6E8FB8"}   # 흐린 이평선 (레벨 색과 구분)
FONT = "'Noto Sans CJK KR','Noto Sans KR','Apple SD Gothic Neo','Malgun Gothic',sans-serif"


def nice_step(span: float, n: int = 6) -> float:
    raw = span / n
    p = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * p:
            return m * p
    return 10 * p


def volume_profile(df: pd.DataFrame, days: int = 20, bins: int = 60) -> dict:
    """일봉 근사: 각 봉의 거래대금을 저가~고가에 균등 배분. POC = 최대 구간, VA = POC에서 넓혀 70%."""
    d = df.iloc[-days:]
    lo, hi = float(d["low"].min()), float(d["high"].max())
    step = (hi - lo) / bins or 1
    vol = [0.0] * bins
    for _, r in d.iterrows():
        a, b = int((r["low"] - lo) / step), min(bins - 1, int((r["high"] - lo) / step))
        val = float(r.get("value", r["close"] * r["volume"]))
        for k in range(a, b + 1):
            vol[k] += val / (b - a + 1)
    poc = max(range(bins), key=lambda k: vol[k])
    tot, inside, a, b = sum(vol), vol[poc], poc, poc
    while inside < tot * 0.7 and (a > 0 or b < bins - 1):
        up = vol[b + 1] if b < bins - 1 else -1
        dn = vol[a - 1] if a > 0 else -1
        if up >= dn:
            b += 1
            inside += up
        else:
            a -= 1
            inside += dn
    mid = lambda k: lo + (k + 0.5) * step  # noqa: E731
    return {"poc": mid(poc), "vah": lo + (b + 1) * step, "val": lo + a * step}


def contractions(df: pd.DataFrame, lookback: int = 60) -> list[dict]:
    """수축 구간 (고점 날짜, 저점 날짜, 깊이 %). 베이스 시작 규칙은 스캐너 vcp()와 같고(최고 스윙 고점의 97% 이상인 첫 고점),
    스윙 반전폭은 종목 변동성에 맞춤: max(3%, ADR20×2). 변동성 큰 종목의 잔파동을 수축으로 세지 않기 위해.
    마지막 수축이 아직 진행 중이면 open=True (확정 전)."""
    win = df.iloc[-lookback:]
    adr20 = float(((df["high"] / df["low"] - 1) * 100).iloc[-20:].mean())
    pts = zigzag(win, max(config.ZIGZAG_PCT, adr20 * 2))
    highs = [p for p in pts if p[1] == "H"]
    if not highs:
        return []
    top = max(p[2] for p in highs)
    start = next(p for p in highs if p[2] >= top * 0.97)
    seq = [p for p in pts if p[0] >= start[0]]
    out = []
    for a, b in zip(seq, seq[1:]):
        if a[1] == "H" and b[1] == "L":
            out.append({"h": win.index[a[0]], "l": win.index[b[0]], "hi": a[2], "lo": b[2],
                        "depth": round((1 - b[2] / a[2]) * 100, 1), "open": b is seq[-1]})
    if seq and seq[-1][1] == "H" and seq[-1][0] < len(win) - 1:     # 마지막 고점 뒤 아직 스윙이 안 된 조정 = 진행 중 수축
        h = seq[-1]
        j = int(win["low"].iloc[h[0] + 1:].to_numpy().argmin()) + h[0] + 1
        lo = float(win["low"].iloc[j])
        if lo < h[2]:
            out.append({"h": win.index[h[0]], "l": win.index[-1], "hi": h[2], "lo": lo,
                        "depth": round((1 - lo / h[2]) * 100, 1), "open": True})
    return out


def render(df: pd.DataFrame, levels: list[tuple[float, str, str]], name: str, code: str, asof: str,
           source: str, index: pd.DataFrame | None = None, index_name: str = "KOSPI", bars: int = 40,
           title_note: str = "", fibs: list[dict] | None = None, vcp: bool = True, vp_on: bool = True, marks: list[dict] | None = None) -> str:
    """fibs: [{"a": 날짜, "b": 날짜, "kind": "down"|"up", "label": str}] — a→b 스윙의 되돌림 선.
    down = 고점(a)→저점(b) 하락의 되돌림(반등 저항 후보), up = 저점(a)→고점(b) 반등의 되돌림(눌림 지지 후보, 50~61.8% 음영).
    marks: [{"date": 날짜, "price": 가격, "text": str}] — 점 + 글씨."""
    d = df.iloc[-bars:]
    n = len(d)
    vp = volume_profile(df)
    levels = list(levels) + ([(vp["vah"], "VAH(20일)", "vp"), (vp["poc"], "POC(20일)", "vp"), (vp["val"], "VAL(20일)", "vp")] if vp_on else [])
    close = float(d["close"].iloc[-1])
    lo = min(float(d["low"].min()), *(p for p, _, _ in levels))
    hi = max(float(d["high"].max()), *(p for p, _, _ in levels))
    pad = (hi - lo) * 0.06
    lo, hi = lo - pad, hi + pad
    pw = W - PAD_L - PAD_R
    x = lambda i: PAD_L + (i + 0.5) * pw / n  # noqa: E731
    y = lambda p: TOP + (hi - p) / (hi - lo) * MAIN_H  # noqa: E731
    bw = max(2.0, pw / n * 0.45)
    H = TOP + MAIN_H + GAP + VOL_H + (12 + RS_H if index is not None else 0) + FOOT
    mas = {k: df["close"].rolling(k).mean().iloc[-bars:] for k in MA_COL}
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}">',
         f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
         f'<text x="{PAD_L}" y="30" font-size="20" font-weight="700" fill="#111">{escape(name)} ({code}) · 가격 레벨 지도</text>',
         f'<text x="{PAD_L}" y="50" font-size="12.5" fill="#666">최근 {n}거래일 고저 막대 + 종가선 · 종가 {close:,.0f}{escape(title_note)}'
         + "".join(f'<tspan fill="{MA_COL[k]}" font-weight="700"> · {k}일선 {v.iloc[-1]:,.0f}</tspan>' for k, v in mas.items() if not pd.isna(v.iloc[-1]))
         + '</text>',
         f'<defs><clipPath id="pa"><rect x="{PAD_L}" y="{TOP}" width="{W - PAD_L - PAD_R}" height="{MAIN_H}"/></clipPath></defs>']
    # 눈금
    st = nice_step(hi - lo)
    t = math.ceil(lo / st) * st
    while t <= hi:
        s.append(f'<line x1="{PAD_L}" x2="{PAD_L + pw}" y1="{y(t):.1f}" y2="{y(t):.1f}" stroke="#eee"/>'
                 f'<text x="{PAD_L - 6}" y="{y(t) + 4:.1f}" font-size="11" fill="#888" text-anchor="end">{t:,.0f}</text>')
        t += st
    # VCP 수축 음영
    pos = {dt: i for i, dt in enumerate(d.index)}
    for k, c in enumerate(contractions(df) if vcp else [], 1):
        if c["l"] not in pos and c["h"] not in pos:
            continue
        i0, i1 = pos.get(c["h"], 0), pos.get(c["l"], n - 1)
        x0, x1 = x(i0) - pw / n / 2, x(i1) + pw / n / 2
        s.append(f'<rect x="{x0:.1f}" y="{y(c["hi"]):.1f}" width="{x1 - x0:.1f}" height="{y(c["lo"]) - y(c["hi"]):.1f}" '
                 f'fill="#7F77DD" fill-opacity="0.10" stroke="#7F77DD" stroke-opacity="0.35" stroke-dasharray="3 3"/>'
                 f'<text x="{x0 + 4:.1f}" y="{y(c["hi"]) - 5:.1f}" font-size="11.5" font-weight="700" fill="#5d56b8">T{k} −{c["depth"]:.1f}%{" (진행 중)" if c["open"] else ""}</text>')
    # 피보나치 되돌림
    FIB = (0.382, 0.5, 0.618, 0.786)
    fib_txt, fib_side = [], []                       # 하락 라벨은 가격선 위에, 반등 눌림 라벨은 오른쪽 라벨 열
    for f in fibs or []:
        a, b = pd.Timestamp(f["a"]), pd.Timestamp(f["b"])
        pa = float(d.loc[a, "high" if f["kind"] == "down" else "low"])
        pb = float(d.loc[b, "low" if f["kind"] == "down" else "high"])
        col = "#C0392B" if f["kind"] == "down" else "#1D9E75"
        xa, xb, xr = x(pos[a]), x(pos[b]), PAD_L + pw
        s.append(f'<line x1="{xa:.1f}" y1="{y(pa):.1f}" x2="{xb:.1f}" y2="{y(pb):.1f}" stroke="{col}" stroke-width="1.2" stroke-dasharray="2 3"/>')
        if f["kind"] == "up":                        # 눌림 핵심 구간 50~61.8%
            z1, z2 = pb - (pb - pa) * 0.5, pb - (pb - pa) * 0.618
            s.append(f'<rect x="{xb:.1f}" y="{y(z1):.1f}" width="{xr - xb:.1f}" height="{y(z2) - y(z1):.1f}" fill="{col}" fill-opacity="0.10"/>')
        down = f["kind"] == "down"                   # 라벨: 스윙 끝 지점에서 오른쪽으로
        for r in FIB:
            lv = pb + (pa - pb) * r if down else pb - (pb - pa) * r
            w = 1.6 if r in (0.5, 0.618) else 0.9
            s.append(f'<line x1="{xb:.1f}" x2="{xr:.1f}" y1="{y(lv):.1f}" y2="{y(lv):.1f}" stroke="{col}" stroke-width="{w}" stroke-opacity="0.75"/>')
            if not down:
                fib_side.append((lv, f"{f['label']} {r * 100:.1f}%", "fib"))
                continue
            fib_txt.append(f'<text x="{xb + 6:.1f}" y="{y(lv) - 3:.1f}" font-size="11" font-weight="600" fill="{col}" '
                           f'paint-order="stroke" stroke="#fff" stroke-width="3">{escape(f["label"])} {r * 100:.1f}% {lv:,.0f}</text>')
    # 고저 막대 + 종가선
    for i, (_, r) in enumerate(d.iterrows()):
        s.append(f'<rect x="{x(i) - bw / 2:.1f}" y="{y(r["high"]):.1f}" width="{bw:.1f}" height="{max(1, y(r["low"]) - y(r["high"])):.1f}" fill="#cfcfcf" rx="1"/>')
    for k, m in mas.items():                       # 흐린 10·20·50일선 (기울기·정배열·수렴 확인용)
        mp = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(m) if not pd.isna(v))
        if mp:
            s.append(f'<polyline points="{mp}" fill="none" stroke="{MA_COL[k]}" stroke-width="1.4" stroke-opacity="0.75" clip-path="url(#pa)"/>')
    pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(d["close"]))
    s.append(f'<polyline points="{pts}" fill="none" stroke="#111" stroke-width="2.2" stroke-linejoin="round"/>')
    s += fib_txt
    for m in marks or []:
        i = pos[pd.Timestamp(m["date"])]
        ty = y(m["price"]) + (-12 if m.get("above") else 20)
        if m.get("right"):
            ty = y(m["price"]) + 4
        s.append(f'<circle cx="{x(i):.1f}" cy="{y(m["price"]):.1f}" r="5" fill="none" stroke="#111" stroke-width="2"/>'
                 f'<text x="{x(i) + (10 if m.get("right") else 0):.1f}" y="{ty:.1f}" font-size="11.5" font-weight="700" fill="#111" text-anchor="{"start" if m.get("right") else "middle"}" paint-order="stroke" stroke="#fff" stroke-width="3">{escape(m["text"])}</text>')
    # 레벨 + 라벨 (겹치면 아래로)
    items = sorted(levels + fib_side + [(close, "현재가", "now")], key=lambda z: -z[0])
    last = -1e9
    for p, lab, kind in items:
        col = COL.get(kind, "#5E5E5E")
        yy = y(p)
        ly = max(yy, last + 19)
        last = ly
        dash = "" if kind == "now" else ' stroke-dasharray="5 4"'
        if kind != "fib":                          # 피보 선은 위에서 스윙 끝부터 이미 그림
            s.append(f'<line x1="{PAD_L}" x2="{PAD_L + pw}" y1="{yy:.1f}" y2="{yy:.1f}" stroke="{col}" stroke-width="1.3"{dash}/>')
        if abs(ly - yy) > 1:
            s.append(f'<polyline points="{PAD_L + pw},{yy:.1f} {PAD_L + pw + 6},{ly:.1f}" fill="none" stroke="{col}"/>')
        txt = f"{lab} {p:,.0f}"
        s.append(f'<rect x="{PAD_L + pw + 6}" y="{ly - 9:.1f}" width="{PAD_R - 10}" height="17" rx="3" fill="{col}"/>'
                 f'<text x="{PAD_L + pw + 11}" y="{ly + 3.5:.1f}" font-size="11" font-weight="600" fill="#fff">{escape(txt)}</text>')
    # 날짜
    for i in (0, n // 2, n - 1):
        s.append(f'<text x="{x(i):.1f}" y="{TOP + MAIN_H + 16}" font-size="11" fill="#888" text-anchor="middle">{d.index[i]:%m-%d}</text>')
    yb = TOP + MAIN_H
    # 거래량 띠: 양봉 빨강·음봉 파랑(흐리게), 50일 평균 점선, 평균 절반 이하로 마른 날은 초록
    v50 = df["volume"].rolling(50).mean().iloc[-bars:]
    vt = yb + GAP
    vmax = float(max(d["volume"].max(), v50.max() if not v50.isna().all() else 0)) or 1
    vy = lambda v: vt + VOL_H - v / vmax * (VOL_H - 18)  # noqa: E731  (위 18px는 제목 자리)
    rv = float(d["volume"].iloc[-1] / v50.iloc[-1]) if not pd.isna(v50.iloc[-1]) else None
    s.append(f'<text x="{PAD_L + 6}" y="{vt + 12}" font-size="11.5" font-weight="600" fill="#555">거래량'
             f'{f" · 오늘 50일 평균의 {rv:.2f}배" if rv is not None else ""} · <tspan fill="#1D9E75">초록 = 평균 절반 이하(마름)</tspan></text>')
    for i, (dt, r) in enumerate(d.iterrows()):
        dry = not pd.isna(v50.iloc[i]) and r["volume"] <= v50.iloc[i] * 0.5
        col = "#1D9E75" if dry else ("#E24B4A" if r["close"] >= r["open"] else "#4A7BD0")
        s.append(f'<rect x="{x(i) - bw / 2:.1f}" y="{vy(r["volume"]):.1f}" width="{bw:.1f}" height="{vt + VOL_H - vy(r["volume"]):.1f}" fill="{col}" fill-opacity="{0.85 if dry else 0.45}"/>')
    vp50 = " ".join(f"{x(i):.1f},{vy(v):.1f}" for i, v in enumerate(v50) if not pd.isna(v))
    if vp50:
        s.append(f'<polyline points="{vp50}" fill="none" stroke="#555" stroke-width="1.2" stroke-dasharray="4 3"/>')
    yb = vt + VOL_H
    # RS 띠
    if index is not None:
        ic = index["close"].reindex(d.index).ffill()
        rs = (d["close"] / ic)
        rs = rs / rs.iloc[0] * 100
        r0, r1 = float(rs.min()), float(rs.max())
        r0, r1 = r0 - (r1 - r0) * 0.1 - 0.5, r1 + (r1 - r0) * 0.1 + 0.5
        top = yb + 12
        ry = lambda v: top + (r1 - v) / (r1 - r0) * RS_H  # noqa: E731
        s.append(f'<rect x="{PAD_L}" y="{top}" width="{pw}" height="{RS_H}" fill="#fafafa" stroke="#eee"/>'
                 f'<text x="{PAD_L + 6}" y="{top + 14}" font-size="11.5" font-weight="600" fill="#BA7517">RS선 ({index_name} 대비, 시작=100) {rs.iloc[-1]:.0f}</text>'
                 f'<line x1="{PAD_L}" x2="{PAD_L + pw}" y1="{ry(100):.1f}" y2="{ry(100):.1f}" stroke="#ddd" stroke-dasharray="3 3"/>')
        rp = " ".join(f"{x(i):.1f},{ry(v):.1f}" for i, v in enumerate(rs))
        s.append(f'<polyline points="{rp}" fill="none" stroke="#BA7517" stroke-width="1.8"/>')
        if rs.iloc[-1] >= rs.max() - 1e-9:
            s.append(f'<circle cx="{x(n - 1):.1f}" cy="{ry(rs.iloc[-1]):.1f}" r="4" fill="#1D9E75"/>'
                     f'<text x="{x(n - 1) - 6:.1f}" y="{ry(rs.iloc[-1]) - 7:.1f}" font-size="11" fill="#1D9E75" text-anchor="end">창 안 RS 신고가</text>')
        yb = top + RS_H
    s.append(f'<text x="{PAD_L}" y="{yb + 28}" font-size="11.5" fill="#777">기준 {escape(asof)} · 출처 {escape(source)}'
             f'{" · 매물대 20일 일봉 근사" if vp_on else ""}{" · 수축 = 스윙 반전 ADR20×2% 기준" if vcp else ""}'
             f'{" · 피보나치 = 고저 기준" if fibs else ""} · 매수 추천 아님</text>')
    s.append("</svg>")
    return "\n".join(s)


def _csv(p: str) -> pd.DataFrame:
    return pd.read_csv(p, parse_dates=["date"]).set_index("date")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("daily")
    ap.add_argument("--index")
    ap.add_argument("--index-name", default="KOSPI")
    ap.add_argument("--name", required=True)
    ap.add_argument("--code", required=True)
    ap.add_argument("--asof", required=True)
    ap.add_argument("--source", default="한투 KIS")
    ap.add_argument("--bars", type=int, default=40)
    ap.add_argument("--level", action="append", default=[], help="가격:라벨:종류(res/stop/pivot/ma/sup/choch)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    lv = [(float(p), lab, k) for p, lab, k in (x.split(":") for x in a.level)]
    svg = render(_csv(a.daily), lv, a.name, a.code, a.asof, a.source, _csv(a.index) if a.index else None, a.index_name, a.bars)
    Path(a.out).write_text(svg)
