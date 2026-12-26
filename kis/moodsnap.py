"""시장 분위기·시장 수급·연속 매수를 날마다 저장 (사이트 '시장' 탭). 보여 주기만 하고 픽·관심을 고르는 데는 쓰지 않는다.

  mood/YYYY-MM-DD.json  그날의 시장별 투자자 순매수 20일 + 연속 매수 종목 (날마다 한 파일씩 쌓임)
  mood/series.json      VKOSPI·VIX·환율·금리·예탁금·신용 종가. 한 파일에 날짜를 이어 붙임

flowsnap 이 종목별 확정치를 받은 뒤 그대로 넘겨받아 쓰므로 종목 조회는 늘지 않는다 (추가 조회는 10번 안팎).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import requests

WHO = {"foreign": "foreign_amt", "pension": "pension_fund_amt", "invtrust": "invtrust_amt"}
MIN_RUN, MIN_AMT = 3, 3000        # 3일 이상, 합계 30억 이상 (백만원)
BOTH_DAYS, BOTH_MIN = 5, 1000     # 최근 5거래일 합계가 외국인·연기금 각각 10억 이상
TOP = 30
SHOW = 20                         # 막대로 보여 주는 거래일
KEEP = 600                        # 시계열에 남기는 날 수
NAVER = {"vix": "index/.VIX/price", "usdkrw": "marketindex/exchange/FX_USDKRW/prices",
         "us10y": "marketindex/bond/US10YT=RR/prices", "kr3y": "marketindex/bond/KR3YT=RR/prices"}


def run(v: list) -> int:
    """마지막 날부터 거꾸로 같은 방향이 이어진 날 수. 산 쪽이면 +, 판 쪽이면 −."""
    if not v or not v[-1]:
        return 0
    s, n = (1 if v[-1] > 0 else -1), 0
    for x in reversed(v):
        if x * s <= 0:
            break
        n += 1
    return n * s


def lists(frames: dict, names: dict, day: str) -> dict:
    """frames: {코드: 종목별 투자자 일별 (확정치)}. 그날 값이 없는 종목은 뺀다."""
    out, both = {w: [] for w in WHO}, []
    for code, df in frames.items():
        d = df[df.index <= day]
        if not len(d) or str(d.index[-1])[:10] != day:
            continue
        close = [float(x) for x in d["close"]]
        chg = lambda n: round((close[-1] / close[-n - 1] - 1) * 100, 1) if n < len(close) and close[-n - 1] else None  # noqa: E731
        base = {"c": code, "n": names.get(code) or code, "px": int(close[-1])}
        g = {w: [int(x) for x in d[c].fillna(0)] for w, c in WHO.items() if c in d and d[c].notna().any()}
        for w, v in g.items():
            n = run(v)
            if n >= MIN_RUN and sum(v[-n:]) >= MIN_AMT:
                out[w].append({**base, "run": n, "amt": sum(v[-n:]), "chg": chg(n), "b": v[-SHOW:]})
        if "foreign" in g and "pension" in g and len(close) > BOTH_DAYS:
            a, b = g["foreign"][-BOTH_DAYS:], g["pension"][-BOTH_DAYS:]
            if sum(a) >= BOTH_MIN and sum(b) >= BOTH_MIN:
                both.append({**base, "f": sum(a), "p": sum(b), "days": sum(x > 0 and y > 0 for x, y in zip(a, b)), "chg": chg(BOTH_DAYS)})
    for w in out:
        out[w] = sorted(out[w], key=lambda x: (-x["run"], -x["amt"]))[:TOP]
    out["both"] = sorted(both, key=lambda x: -(x["f"] + x["p"]))[:TOP]
    return out


def market(df, day: str) -> dict | None:
    """시장 전체 투자자별 순매수. 아직 안 나온 날(모두 0)은 빼고, 실제 마지막 날짜를 d 에 남긴다."""
    d = df[(df.index <= day) & (df.fillna(0) != 0).any(axis=1)]
    if not len(d):
        return None
    w = {k: [int(x) for x in d[f"{k}_amt"].fillna(0)] for k in ("foreign", "inst", "pension", "invtrust", "securities", "indiv")}
    return {"d": [str(x)[:10] for x in d.index[-SHOW:]], "w": {k: {"v": v[-SHOW:], "run": run(v)} for k, v in w.items()}}


def naver(path: str, pages: int = 1) -> dict:
    out = {}
    for p in range(1, pages + 1):
        L = requests.get(f"https://api.stock.naver.com/{path}?page={p}&pageSize=60", headers={"User-Agent": "Mozilla/5.0"}, timeout=15).json()
        out.update({x["localTradedAt"][:10]: float(str(x["closePrice"]).replace(",", "")) for x in L})
        if len(L) < 60:
            break
    return out


def series(c, day: str, old: dict, fetch=naver) -> tuple[dict, list]:
    """이어 붙인 시계열과 못 받은 이름들. 하나가 실패해도 나머지는 저장하고, 실패한 것은 어제까지 값이 남는다."""
    out, bad = {}, []
    end = dt.date.fromisoformat(day)
    short = lambda k: len((old.get(k) or {}).get("v") or []) < 200  # noqa: E731  처음이면 1년치를 받는다
    funds: dict = {}

    def fund(k):
        if not funds:
            funds.update(c.market_funds(end))
        return funds[k]
    get = {"vkospi": lambda: c.vkospi(end, 260 if short("vkospi") else 30), "deposit": lambda: fund("deposit"), "credit": lambda: fund("credit"),
           **{k: (lambda k=k, p=p: fetch(p, 6 if short(k) else 1)) for k, p in NAVER.items()}}
    for k, f in get.items():
        o = old.get(k) or {}
        m = dict(zip(o.get("d") or [], o.get("v") or []))
        try:
            new = {a: b for a, b in f().items() if b and b == b and a <= day}
            if not new:
                raise ValueError("빈 값")
            m.update(new)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{k}({type(e).__name__})")
        if m:
            ds = sorted(m)[-KEEP:]
            out[k] = {"d": ds, "v": [m[x] for x in ds]}
    return out, bad


def save(out: Path, c, frames: dict, names: dict, day: str) -> str:
    """mood/ 에 저장하고 기록용 한 줄을 돌려준다."""
    d = out / "mood"
    d.mkdir(parents=True, exist_ok=True)
    mk, bad = {}, []
    for m in ("KOSPI", "KOSDAQ"):
        try:
            x = market(c.market_investor(m, dt.date.fromisoformat(day)), day)
            if x:
                mk[m] = x
            else:
                bad.append(m)
        except Exception as e:  # noqa: BLE001
            bad.append(f"{m}({type(e).__name__})")
    L = lists(frames, names, day)
    if not mk and not any(L.values()):
        return f"[moodsnap] {day} 받은 자료가 없음 → 저장 안 함 {bad}"
    (d / f"{day}.json").write_text(json.dumps({"date": day, "market": mk, "lists": L}, ensure_ascii=False, separators=(",", ":")))
    f = d / "series.json"
    try:
        old = json.loads(f.read_text())
    except (OSError, ValueError):
        old = {}
    S, b = series(c, day, old)
    if S:
        f.write_text(json.dumps(S, separators=(",", ":")))
    return (f"[moodsnap] {day} 저장: 시장 {[(k, v['d'][-1], v['w']['foreign']['run']) for k, v in mk.items()]}, "
            + ", ".join(f"{k} {len(v)}" for k, v in L.items()) + ", 마지막 날 " + " ".join(f"{k} {v['d'][-1][5:]}" for k, v in S.items())
            + (f", 못 받음 {bad + b}" if bad + b else ""))
