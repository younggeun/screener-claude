"""실제 승률: 이 스캐너가 실제로 내놓은 픽(과 관심)을 그날 이후 매일 채점한다.

과거 데이터로 다시 돌린 백테스트가 아니라, 페이지에 올라간 그대로의 픽을 앞으로 따라간다.
매 스캔 뒤 저장된 reports/DATE.json 전부를 처음부터 다시 채점하므로(가격은 일봉 캐시)
따로 기록 파일이 없어도 결과가 늘 같다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from . import config as C
from . import data
from .indicators import swing_lows

START = "2026-12-15"     # 이 날짜 픽부터 센다
HOLD = 20                # 최대 보유 거래일
HOLD10 = 40              # 10일선 청산 기준 최대 보유 거래일
WAIT = 10                # 대기 종목이 진입가를 넘을 때까지 기다리는 거래일
LINE = 30.0              # 사용자 기준 승률
MIN_N = 30               # 이보다 적으면 '표본 적음'
TIERS = ("픽", "관심")

RULES = [
    "오늘 픽(상위 10)과 관심(11~40위)에 올라간 종목을 그날부터 따라가요. 2026년 12월 15일 픽부터 셉니다.",
    "진입: 돌파·눌림은 다음 거래일 시가에 사요. 대기는 이후 10거래일 안에 카드의 진입가(피벗 위)를 처음 넘는 날 그 가격에 사요"
    " (시가가 이미 위면 시가). 그 전에 손절가에 먼저 닿거나 10거래일 안에 못 넘으면 '미진입'으로 빼요.",
    "손절은 카드에 적힌 손절가 그대로예요. 1R은 실제 진입가에서 손절가까지, 목표 2R·3R은 실제 진입가에서 1R의 2배·3배 위예요."
    " 시가가 이미 손절가 이하면 '미진입'이에요.",
    "승: 손절가보다 2R에 먼저 닿으면 승이에요. 손절가에 먼저 닿거나 20거래일 동안 둘 다 안 닿으면 승이 아니에요."
    " 같은 날 손절가와 2R이 함께 닿으면 손절로 쳐요.",
    "10일선 청산 손익(지금 카드의 청산 규칙): 같은 진입·손절로, 종가가 10일선 아래면 다음 날 시가에 판 손익을 R로 세요"
    " (최대 40거래일, 손절가에 닿으면 손절). 2R 승률과 따로 매겨요.",
    "CHoCH 청산 손익(비교용): 같은 진입·손절로, 진입 전 마지막 스윙 저점(좌우 5봉 최저)을 기준으로 잡고 새 스윙 저점이 생기면 올려요."
    " 종가가 기준 아래면 다음 날 시가에 판 손익이에요 (최대 40거래일). '절반씩'은 10일선과 CHoCH에 절반씩 나눠 판 평균이에요.",
    "20일 플러스 비율: 손절을 지키며 20거래일을 들고 있었을 때 수익이 난 비율이에요 (손절에 걸리면 마이너스).",
    "같은 종목이 며칠 연달아 픽에 오르면, 앞의 기록이 끝나기 전까지는 한 번으로 셉니다.",
    "여러 기법에 걸린 종목은 기법별 승률에 각각 들어가요. 수수료·세금은 빼지 않았어요.",
    "주도주(RS 90 이상·트렌드 템플릿 8/8) 돌파가 1.5 ATR 손절로 픽이 됐으면 그 손절가로 1R을 세요.",
    "관심의 '눌림 대기'(손절폭만 8%를 넘어 픽에서 빠진 종목)는 아직 진입 신호가 아니라서 승률에 넣지 않아요.",
]


def follow(df: pd.DataFrame | None, date: str, kind: str, plan_entry: float, stop: float) -> dict:
    """한 픽의 결과. status: 대기중·미진입·진행중·승·패·만기."""
    if df is None:
        return {"status": "대기중", "end": None}
    after = df[df.index > pd.Timestamp(date)]
    if after.empty:
        return {"status": "대기중", "end": None}
    day = lambda i: after.index[i].strftime("%Y-%m-%d")  # noqa: E731

    # 1) 진입
    i0, entry = None, None
    if kind == "대기":
        for i in range(min(WAIT, len(after))):
            b = after.iloc[i]
            if b["open"] >= plan_entry:
                i0, entry = i, float(b["open"])
            elif b["high"] >= plan_entry:
                i0, entry = i, float(plan_entry)
            elif b["low"] <= stop:
                return {"status": "미진입", "why": "진입가 전에 손절가", "end": day(i)}
            if i0 is not None:
                break
        if i0 is None:
            if len(after) >= WAIT:
                return {"status": "미진입", "why": f"{WAIT}거래일 안에 진입가 못 넘음", "end": day(WAIT - 1)}
            return {"status": "대기중", "end": None}
    else:
        i0, entry = 0, float(after["open"].iloc[0])
    if entry <= stop:
        return {"status": "미진입", "why": "시가가 손절가 아래", "end": day(i0)}

    r = entry - stop
    t2, t3 = entry + 2 * r, entry + 3 * r
    out = {"entry_date": day(i0), "entry": round(entry), "t2": round(t2), "t3": round(t3)}
    out |= exit10(df, after, i0, entry, stop)
    out |= exit_choch(df, after, i0, entry, stop)
    if "r10" in out and "rch" in out:                  # 절반 10일선 + 절반 CHoCH
        out["rmix"] = round((out["r10"] + out["rch"]) / 2, 2)
    elif "r10" in out or "rch" in out:
        a, b = out.get("r10", out.get("r10_now")), out.get("rch", out.get("rch_now"))
        if a is not None and b is not None:
            out["rmix_now"] = round((a + b) / 2, 2)

    # 2) 손절·2R·3R·20일
    won, hit3, stop_i, stop_px = None, False, None, None
    for k in range(HOLD):
        i = i0 + k
        if i >= len(after):
            break
        b = after.iloc[i]
        o, h, lo = float(b["open"]), float(b["high"]), float(b["low"])
        if k > 0 and o <= stop:                        # 갭하락 손절
            stop_i, stop_px = i, o
        elif lo <= stop:                               # 장중 손절 (같은 날 2R과 겹쳐도 손절)
            stop_i, stop_px = i, stop
        if stop_i is not None:
            if won is None:
                won = False
            break
        if won is None and h >= t2:
            won, out["win_date"] = True, day(i)
        if h >= t3:
            hit3 = True
    days_held = min(HOLD, len(after) - i0)
    out["hit3"] = hit3
    if stop_i is not None:
        out |= {"exit_date": day(stop_i), "exit": round(stop_px), "ret20": round((stop_px / entry - 1) * 100, 2),
                "days": stop_i - i0 + 1}
        out["status"] = "승" if won else "패"
        out["end"] = day(stop_i)
        return out
    if days_held >= HOLD:
        px = float(after["close"].iloc[i0 + HOLD - 1])
        out |= {"exit_date": day(i0 + HOLD - 1), "exit": round(px), "ret20": round((px / entry - 1) * 100, 2),
                "days": HOLD}
        out["status"] = "승" if won else "만기"
        out["end"] = out["exit_date"]
        return out
    last = float(after["close"].iloc[-1])
    out |= {"now": round(last), "now_ret": round((last / entry - 1) * 100, 2), "days": days_held}
    out["status"] = "승" if won else "진행중"           # 승은 이미 정해짐 (20일 수익은 아직)
    out["end"] = None
    return out


def exit10(df: pd.DataFrame, after: pd.DataFrame, i0: int, entry: float, stop: float, limit: int | None = HOLD10) -> dict:
    """10일선 청산: 손절가에 닿으면 손절, 종가가 10일선 아래면 다음 날 시가. 결과 R (r10) 또는 진행 중 R (r10_now).
    limit: 최대 보유 거래일 (승률 채점은 40일, 이어지는 픽은 None = 추세가 이어지는 한 계속)."""
    limit = limit or len(after) + 1
    ma10 = df["close"].rolling(10).mean().reindex(after.index)
    r = entry - stop
    for k in range(limit):
        i = i0 + k
        if i >= len(after):
            break
        b = after.iloc[i]
        o, lo, c = float(b["open"]), float(b["low"]), float(b["close"])
        px = o if (k > 0 and o <= stop) else stop if lo <= stop else None
        if px is not None:
            return {"r10": round((px - entry) / r, 2), "exit10_date": after.index[i].strftime("%Y-%m-%d"), "exit10_why": "손절"}
        if c < float(ma10.iloc[i]):
            if i + 1 >= len(after):
                return {"r10_now": round((c - entry) / r, 2), "exit10_why": "내일 시가 청산"}
            px = float(after["open"].iloc[i + 1])
            return {"r10": round((px - entry) / r, 2), "exit10_date": after.index[i + 1].strftime("%Y-%m-%d"), "exit10_why": "10일선 이탈"}
    if len(after) - i0 >= limit:
        px = float(after["close"].iloc[i0 + limit - 1])
        return {"r10": round((px - entry) / r, 2), "exit10_date": after.index[i0 + limit - 1].strftime("%Y-%m-%d"), "exit10_why": "40일"}
    return {"r10_now": round((float(after["close"].iloc[-1]) - entry) / r, 2)}


def exit_choch(df: pd.DataFrame, after: pd.DataFrame, i0: int, entry: float, stop: float, k: int = 5) -> dict:
    """CHoCH 5봉 청산 (비교용): 기준 = 진입 전 확정된 마지막 스윙 저점, 이후 새 스윙 저점이 확정되면 올림(내리지 않음).
    종가가 기준 아래면 다음 날 시가. 손절가에 닿으면 손절. 결과 R (rch) 또는 진행 중 R (rch_now)."""
    off = len(df) - len(after)
    piv = swing_lows(df["low"].to_numpy(float), k)
    p0 = off + i0
    ref, pi = None, 0
    while pi < len(piv) and piv[pi][2] <= p0 - 1:
        ref, pi = piv[pi][1], pi + 1
    r = entry - stop
    for kk in range(HOLD10):
        i = i0 + kk
        if i >= len(after):
            break
        b = after.iloc[i]
        o, lo, c = float(b["open"]), float(b["low"]), float(b["close"])
        px = o if (kk > 0 and o <= stop) else stop if lo <= stop else None
        if px is not None:
            return {"rch": round((px - entry) / r, 2), "exitch_date": after.index[i].strftime("%Y-%m-%d"), "exitch_why": "손절"}
        if ref is not None and ref > stop and c < ref:
            if i + 1 >= len(after):
                return {"rch_now": round((c - entry) / r, 2), "exitch_why": "내일 시가 청산", "choch": round(ref)}
            px = float(after["open"].iloc[i + 1])
            return {"rch": round((px - entry) / r, 2), "exitch_date": after.index[i + 1].strftime("%Y-%m-%d"), "exitch_why": "스윙 저점 이탈"}
        while pi < len(piv) and piv[pi][2] <= off + i:
            ref = piv[pi][1] if ref is None else max(ref, piv[pi][1])
            pi += 1
    if len(after) - i0 >= HOLD10:
        px = float(after["close"].iloc[i0 + HOLD10 - 1])
        return {"rch": round((px - entry) / r, 2), "exitch_date": after.index[i0 + HOLD10 - 1].strftime("%Y-%m-%d"), "exitch_why": "40일"}
    return {"rch_now": round((float(after["close"].iloc[-1]) - entry) / r, 2), "choch": round(ref) if ref else None}


def _cands(rep: dict):
    for tier, rows in (("픽", rep.get("picks", [])), ("관심", rep.get("watch", []))):
        for i, s in enumerate(rows):
            risk = s.get("risk") or {}
            if risk.get("entry") is None or risk.get("stop") is None:
                continue
            if s.get("pullback") or s.get("action") == "눌림 대기":   # 진입 신호 전 (눌려야 진입) → 승률에 안 넣음
                continue
            yield {"date": rep["date"], "tier": tier, "rank": i + 1, "code": s["code"], "name": s["name"],
                   "market": s.get("market", ""), "close": s.get("close"), "kind": s.get("action") or "눌림", "methods": s.get("methods", []),
                   "setup": s.get("main_setup"), "plan_entry": risk["entry"], "stop": risk["stop"],
                   "stop_basis": risk.get("stop_basis") or "구조",
                   "sector_tier": (s.get("sector") or {}).get("tier") or "미확인", "flow": flow_kind(s.get("inst"))}


SECTOR_TIERS = ("주도", "중립", "약세", "미확인")
FLOW_KINDS = ("둘 다 순매수", "엇갈림", "둘 다 순매도", "미확인")


def flow_kind(inst: dict | None) -> str:
    """픽 당일 기준 20일 기관·외국인 순매매 방향."""
    i, f = (inst or {}).get("inst_20d"), (inst or {}).get("foreign_20d")
    if i is None or f is None:
        return "미확인"
    return "둘 다 순매수" if i > 0 and f > 0 else "둘 다 순매도" if i < 0 and f < 0 else "엇갈림"


def records(site: Path, prices: dict) -> list[dict]:
    p = site / "dates.json"
    dates = sorted(d for d in (json.loads(p.read_text()) if p.exists() else []) if d >= START)
    out, open_until = [], {}            # (code, tier) → 앞 기록이 끝난 날 (None = 아직 안 끝남)
    for d in dates:
        f = site / "reports" / f"{d}.json"
        if not f.exists():
            continue
        rep = json.loads(f.read_text())
        for c in _cands(rep):
            key = (c["code"], c["tier"])
            if key in open_until and (open_until[key] is None or open_until[key] > d):
                continue
            res = follow(prices.get(c["code"]), d, c["kind"], c["plan_entry"], c["stop"])
            open_until[key] = res.pop("end")
            out.append(c | res)
    return out


LIVE = ("유지", "내일 매도", "진입 대기", "시세 없음")   # 아직 안 끝난 상태


def holding(site: Path, prices: dict, updated: str) -> list[dict]:
    """이어지는 픽: updated 보다 앞선 날의 픽 중 카드 규칙(손절가·종가 10일선)으로 아직 끝나지 않은 것 + 직전 스캔 뒤에 끝난 것.
    state: LIVE (2R은 참고선이라 팔지 않음 → hit2r 로만 표시) / 끝남: 손절·매도 완료·미진입.
    승률 기록(records)은 20일 규칙으로 중복을 빼므로 따로 센다. 같은 종목이 다시 픽이 되면:
    들고 있는 중 → 첫 픽 그대로 · 아직 못 산 대기 → 새 픽으로 바꿈 · 팔기로 한 날부터 → 새로 이어짐."""
    p = site / "dates.json"
    dates = sorted(d for d in (json.loads(p.read_text()) if p.exists() else []) if START <= d < updated)
    reps = {d: json.loads(f.read_text()) for d in dates if (f := site / "reports" / f"{d}.json").exists()}
    last = dates[-1] if dates else ""
    rows: list[dict] = []
    cur: dict[str, dict] = {}                          # code → 마지막 픽의 줄
    for d, rep in reps.items():
        for c in _cands(rep | {"watch": []}):
            df = prices.get(c["code"])
            df = None if df is None else df[df.index <= pd.Timestamp(updated)]
            if df is None or df.empty:
                continue
            old = cur.get(c["code"])
            if old:
                if old.get("entry_date", "9999") > d and (old["end"] is None or old["end"] > d):
                    rows.remove(old)                   # 그날까지 아직 못 산 대기
                elif old["decided"] is None or old["decided"] > d:
                    continue                           # 들고 있는 중
            cur[c["code"]] = _hold_row(c, df)
            rows.append(cur[c["code"]])
    out = [{k: v for k, v in x.items() if k not in ("end", "decided")} for x in rows if x["end"] is None or x["end"] > last]
    for h in (reps.get(last) or {}).get("holding") or []:      # 들고 있던 종목의 시세가 통째로 빠지면 조용히 사라지지 않게
        gone = (pd.Timestamp(updated) - pd.Timestamp(h.get("close_date") or updated)).days
        if h["state"] in LIVE and h["code"] not in cur and gone <= 14:
            out.append({k: v for k, v in h.items() if k not in ("ma10", "ma10_gap", "ma10_prev")} | {"state": "시세 없음"})
    order = {"내일 매도": 0, "유지": 1, "진입 대기": 2, "시세 없음": 3}
    return sorted(out, key=lambda x: (order.get(x["state"], 4), -(x.get("ret") or 0)))


def _rebase(c: dict, df: pd.DataFrame) -> dict:
    """픽 뒤에 액면분할·증자로 수정주가가 바뀌었으면 (픽 날 종가가 3% 넘게 다름) 진입가·손절가를 같은 비율로 맞춘다."""
    ts = pd.Timestamp(c["date"])
    if not c.get("close") or ts not in df.index:
        return c
    k = float(df.at[ts, "close"]) / c["close"]
    return c if abs(k - 1) <= 0.03 else c | {"plan_entry": c["plan_entry"] * k, "stop": round(c["stop"] * k)}


def _hold_row(c: dict, df: pd.DataFrame) -> dict:
    """decided: 끝내기로 정해진 날 (10일선 이탈은 종가가 내려간 날, 실제 매도 end 는 그다음 거래일)."""
    c = _rebase(c, df)
    x = {k: c[k] for k in ("code", "name", "market", "kind", "setup", "stop")} | {"pick_date": c["date"], "end": None, "decided": None}
    last = df.index[-1]
    x |= {"close": round(float(df["close"].iloc[-1])), "close_date": last.strftime("%Y-%m-%d")}
    if len(df) >= 10:
        ma = float(df["close"].iloc[-10:].mean())
        x |= {"ma10": round(ma), "ma10_gap": round((float(df["close"].iloc[-1]) / ma - 1) * 100, 1)}
        if len(df) >= 11:
            x["ma10_prev"] = round(float(df["close"].iloc[-11:-1].mean()))      # 파는 선이 어제보다 오르내린 폭 표시용
    r = follow(df, c["date"], c["kind"], c["plan_entry"], c["stop"])
    if r["status"] == "대기중":
        return x | {"state": "진입 대기", "entry": round(c["plan_entry"])}
    if r["status"] == "미진입":
        return x | {"state": "미진입", "why": r.get("why"), "entry": round(c["plan_entry"]), "end": r["end"], "decided": r["end"]}
    held = df[df.index >= pd.Timestamp(r["entry_date"])]
    entry = r["entry"]
    after = df[df.index > pd.Timestamp(c["date"])]
    r = {k: v for k, v in r.items() if k not in ("r10", "r10_now", "exit10_date", "exit10_why")} \
        | exit10(df, after, len(after) - len(held), entry, c["stop"], limit=None)      # 보유 기간 제한 없음
    x |= {"entry": entry, "entry_date": r["entry_date"], "days": len(held), "t2": r["t2"]}
    if "r10" in r:                                     # 카드 규칙으로 끝남 (R 을 판 가격으로 되돌림)
        end = r["exit10_date"]
        px = entry + r["r10"] * (entry - c["stop"])
        why = r["exit10_why"]
        dec = end if why == "손절" else held.index[held.index < pd.Timestamp(end)][-1].strftime("%Y-%m-%d")
        return x | {"state": "손절" if why == "손절" else "매도 완료", "why": why, "r": r["r10"], "decided": dec,
                    "ret": round((px / entry - 1) * 100, 2), "days": int((held.index <= pd.Timestamp(end)).sum()), "end": end}
    x |= {"r": r["r10_now"], "ret": round((x["close"] / entry - 1) * 100, 2)}
    hit = bool((held["high"] >= r["t2"]).any())
    if r.get("exit10_why"):
        return x | {"state": "내일 매도", "hit2r": hit, "decided": last.strftime("%Y-%m-%d")}
    return x | {"state": "유지", "hit2r": hit}


def stats(rs: list[dict]) -> dict:
    done = [x for x in rs if x["status"] in ("승", "패", "만기")]
    wins = sum(x["status"] == "승" for x in done)
    p20 = [x for x in rs if "ret20" in x]
    out = {"n": len(done), "wins": wins, "win_rate": round(100 * wins / len(done), 1) if done else None,
           "n20": len(p20), "pos20": round(100 * sum(x["ret20"] > 0 for x in p20) / len(p20), 1) if p20 else None,
           "avg20": round(sum(x["ret20"] for x in p20) / len(p20), 2) if p20 else None,
           "open": sum(x["status"] == "진행중" for x in rs), "waiting": sum(x["status"] == "대기중" for x in rs),
           "skipped": sum(x["status"] == "미진입" for x in rs), "total": len(rs)}
    r10 = [x["r10"] for x in rs if "r10" in x]
    out |= {"n10": len(r10), "sum_r10": round(sum(r10), 2) if r10 else None,
            "avg_r10": round(sum(r10) / len(r10), 2) if r10 else None,
            "win10": round(100 * sum(v > 0 for v in r10) / len(r10), 1) if r10 else None,
            "open10": sum(1 for x in rs if "r10_now" in x)}
    for key, f in (("ch", "rch"), ("mix", "rmix")):
        v = [x[f] for x in rs if f in x]
        out |= {f"n_{key}": len(v), f"sum_{key}": round(sum(v), 2) if v else None,
                f"avg_{key}": round(sum(v) / len(v), 2) if v else None,
                f"win_{key}": round(100 * sum(z > 0 for z in v) / len(v), 1) if v else None,
                f"open_{key}": sum(1 for x in rs if f"{f}_now" in x)}
    out["small"] = out["n"] < MIN_N
    out["pass"] = None if not done else out["win_rate"] >= LINE
    return out


def summarize(recs: list[dict], updated: str) -> dict:
    groups = {}
    for t in TIERS:
        rs = [x for x in recs if x["tier"] == t]
        groups[t] = {"all": stats(rs),
                     "by_method": {m: stats([x for x in rs if m in x["methods"]]) for m in C.METHODS},
                     "by_kind": {k: stats([x for x in rs if x["kind"] == k]) for k in ("돌파", "눌림", "대기")},
                     "by_sector": {k: stats([x for x in rs if x.get("sector_tier", "미확인") == k]) for k in SECTOR_TIERS},
                     "by_flow": {k: stats([x for x in rs if x.get("flow", "미확인") == k]) for k in FLOW_KINDS}}
    keep = ("date", "tier", "rank", "code", "name", "kind", "methods", "sector_tier", "flow", "plan_entry", "stop", "stop_basis", "status", "why",
            "entry_date", "entry", "t2", "t3", "hit3", "win_date", "exit_date", "exit", "ret20", "now", "now_ret", "days",
            "r10", "r10_now", "exit10_date", "exit10_why", "rch", "rch_now", "exitch_date", "exitch_why", "choch",
            "rmix", "rmix_now")
    recent = sorted(recs, key=lambda x: (x["date"], x["tier"] == "픽", -x["rank"]), reverse=True)[:150]
    return {"updated": updated, "start": START, "line": LINE, "min_n": MIN_N, "hold": HOLD, "wait": WAIT,
            "rules": RULES, "groups": groups,
            "records": [{k: x[k] for k in keep if k in x} for x in recent]}


def update(site: Path, cache: Path, updated: str, prices: dict | None = None) -> dict:
    prices = prices if prices is not None else data.load_cache(cache)
    out = summarize(records(site, prices), updated)
    (site / "track.json").write_text(json.dumps(out, ensure_ascii=False))
    return out
