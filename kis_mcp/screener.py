"""스크리너 결과(Cloudflare Pages에 올라간 gh-pages JSON)를 읽어 MCP 도구로 내준다. 한투 키 불필요."""
from __future__ import annotations

import os
import threading
import time

import requests

from kis.brief import held_note

BASE = os.environ.get("SCREENER_BASE", "https://screener-claude.pages.dev").rstrip("/")
_cache: dict[str, tuple[float, object]] = {}
_lock = threading.Lock()


def fetch(path: str, ttl: float = 300):
    now = time.time()
    with _lock:
        hit = _cache.get(path)
        if hit and now - hit[0] < ttl:
            return hit[1]
    r = requests.get(f"{BASE}/{path}", timeout=20)
    if r.status_code == 404:
        raise ValueError(f"스캔 결과 없음: {path}")
    r.raise_for_status()
    val = r.json()
    with _lock:
        if len(_cache) > 100:
            _cache.clear()
        _cache[path] = (now, val)
    return val


def dates() -> list[str]:
    return fetch("dates.json")


def report(date: str = "") -> dict:
    ds = dates()
    d = date or ds[0]
    if d not in ds:
        raise ValueError(f"{d} 스캔 없음. 가능한 날짜(최근): {', '.join(ds[:10])}")
    return fetch(f"reports/{d}.json", ttl=3600 if d != ds[0] else 300)


def _kinds(p: dict) -> list[str]:
    return p.get("kinds") or sorted({s.get("kind") for s in p.get("setups", []) if s.get("kind")})


def _risk(p: dict) -> dict:
    r = p.get("risk") or {}
    out = {k: r.get(k) for k in ("entry", "stop", "stop_pct", "target_2r", "target_3r", "position_pct")}
    if "ATR" in (r.get("stop_basis") or ""):   # 주도주 1.5 ATR 손절 (구조 손절이 8% 초과라 대체)
        out["stop_basis"] = (f"{r['stop_basis']} 손절 (구조 손절 {r.get('struct_stop'):,} −{r.get('struct_stop_pct')}%가 8% 초과라 대체)"
                             if r.get("struct_stop") else r["stop_basis"])
    if p.get("exit_ma10") is not None:   # 청산 = 종가가 10일선 아래면 다음 날 시가. 2R·3R은 참고 눈금
        out["exit"] = f"종가가 10일선({p['exit_ma10']:,}) 아래면 다음 날 시가 청산 · 2R·3R은 참고"
    if p.get("bear_market"):
        out["warning"] = "하락장 진입: 지수가 200일선 아래 (과거 하락장 건당 −0.2~−0.4R)"
    return out


def _mark(rep: dict, code: str) -> dict | None:
    return ((rep.get("diff") or {}).get("marks") or {}).get(code)


def regime_brief(rep: dict) -> dict:
    out = {}
    for m, g in (rep.get("regime") or {}).items():
        out[m] = {k: g.get(k) for k in ("state", "size", "close", "ma50", "ma200", "below200", "breadth_pct", "ftd", "reasons")}
        out[m]["distribution_days"] = len(g.get("distribution_days") or [])
    return out


COST_PCT = 0.20   # 왕복 비용 % (세금만, 증권사 수수료 없음). 스크리너 과거 검증과 같은 값. 정액 수수료는 없음으로 봄


def shares(risk: dict | None, budget: float, cost_pct: float = COST_PCT) -> dict | None:
    """손실 한도 기준 주수 = floor(손실 한도 / 주당 손실), 주당 손실 = |진입 − 손절| + 진입가 × 왕복 비용."""
    if not budget or budget <= 0 or not risk or not risk.get("entry") or risk.get("stop") is None:
        return None
    e, st = float(risk["entry"]), float(risk["stop"])
    per = abs(e - st) + e * max(cost_pct, 0) / 100
    if per <= 0:
        return None
    n = int(budget // per)
    return {"shares": n, "per_share_loss": round(per, 1), "max_loss": round(n * per), "amount": round(n * e),
            "budget": round(budget), "cost_pct": cost_pct,
            "note": None if n else "손실 한도가 1주 손실보다 작아 0주"}


def checks_brief(p: dict) -> dict | None:
    """조건 체크표 요약: 통과·실패·모름 개수와 실패·모름 조건 이름."""
    ck = p.get("checklist")
    if ck:
        rows = [(g["title"], i) for g in ck["groups"] for i in g["items"]]
        return {**ck["counts"],
                "failed": [f"{i['label']} ({i['value']})" for _, i in rows if i["status"] == "fail"],
                "unknown": [i["label"] for _, i in rows if i["status"] == "unknown"]}
    c = p.get("check_counts")
    return dict(c) if c else None


def _followup(rep: dict, code: str) -> dict | None:
    return next((x for x in ((rep.get("breakout_check") or {}).get("items") or []) if x.get("code") == code), None)


def _breakout(p: dict) -> dict | None:
    """돌파 기준선. 새 리포트는 p['breakout'], 그 전 리포트는 돌파 셋업 피벗(EP 제외) 중 최댓값."""
    if p.get("breakout"):
        return p["breakout"]
    xs = [x for x in p.get("setups") or [] if x.get("kind") == "돌파" and x.get("pivot")
          and not str(x.get("setup", "")).startswith("EP")]
    if not xs:
        return None
    x = max(xs, key=lambda x: x["pivot"])
    return {"level": round(x["pivot"]), "setup": x.get("setup"), "method": x.get("method")}


def pending_breakouts(rep: dict) -> list[dict]:
    """이 스캔의 돌파 종목(픽·관심) 중 기준선이 있는 것: 다음 거래일 종가로 실패 여부를 본다."""
    out = []
    for tier, key in (("픽", "picks"), ("관심", "watch")):
        for i, p in enumerate(rep.get(key) or []):
            b = _breakout(p)
            if b:
                out.append({"code": p["code"], "name": p.get("name"), "tier": tier, "rank": i + 1, **b})
    return out


def pick_row(rep: dict, p: dict, rank: int, loss_budget: float = 0, cost_pct: float = COST_PCT) -> dict:
    score = p.get("score")
    return {
        "rank": rank, "code": p["code"], "name": p.get("name"), "market": p.get("market"), "close": p.get("close"),
        "score": score.get("total") if isinstance(score, dict) else score,
        "grade": score.get("grade") if isinstance(score, dict) else p.get("grade"),
        "kinds": _kinds(p), "methods": p.get("methods"), "setup": p.get("main_setup"), "rs": p.get("rs"),
        "summary": (p.get("evidence") or {}).get("summary") or p.get("summary"),
        "risk": _risk(p), "vs_prev": _mark(rep, p["code"]),
        "breakout": _breakout(p), "breakout_followup": _followup(rep, p["code"]),
        "checks": checks_brief(p), "sizing": shares(p.get("risk"), loss_budget, cost_pct),
        "squeeze": _squeeze(p), "pullback_wait": _pullback(p), "held_note": held_note(rep, p["code"]) or None,
    }


def _pullback(p: dict) -> str | None:
    """관심 '눌림 대기': 손절폭만 8%를 넘어 픽에서 빠짐. 구간까지 눌리면 손절폭이 3~8% 안 (픽 아님, 승률 집계 제외)."""
    z = p.get("pullback")
    if not z:
        return None
    return (f"눌림 대기 · 지금 손절폭 −{z['stop_pct_now']}% (8% 상한 초과) → {z['low']:,}~{z['high']:,} 눌림 진입 "
            f"(아래 끝 = {z.get('floor')}) · 손절 {z['stop']:,}")


def _squeeze(p: dict) -> str | None:
    """이평 수렴(5·10·20·50일선 폭 ≤3%). 수렴 후 돌파는 과거 승률이 더 높았던 자리 (하락장에선 예외)."""
    sq = p.get("squeeze")
    if not sq:
        return None
    what = "이평 수렴 후 돌파" if sq.get("breakout") else "이평 수렴 중 (돌파 전)"
    return f"{what} · 5·10·20·50일선 폭 {sq['spread']}%{' (강한 수렴)' if sq.get('strong') else ''}"


def today(date: str = "", tier: str = "picks", limit: int = 10, loss_budget: float = 0,
          cost_pct: float = COST_PCT) -> dict:
    rep = report(date)
    tier = {"픽": "picks", "관심": "watch", "다음": "near", "다음 순위": "near"}.get(tier, tier)
    if tier not in ("picks", "watch", "near"):
        raise ValueError("tier는 picks(픽) / watch(관심) / near(다음 순위)")
    rows = rep.get(tier) or []
    limit = max(1, min(int(limit), 50))
    if tier == "near":
        items = [{"rank": i + 1, **{k: x.get(k) for k in ("code", "name", "market", "close", "change_pct", "rs", "tt",
                                                         "stage", "leader", "from_high_pct", "why")}}
                 for i, x in enumerate(rows[:limit])]
    else:
        items = [pick_row(rep, x, i + 1, loss_budget, cost_pct) for i, x in enumerate(rows[:limit])]
    return {"date": rep["date"], "generated_at": rep.get("generated_at"), "tier": tier, "total": len(rows),
            "counts": rep.get("counts"), "regime": regime_brief(rep), "items": items,
            "breakout_check": rep.get("breakout_check"),
            "sizing_rule": sizing_rule(loss_budget, cost_pct),
            "note": "차트 검토 순서를 정하는 참고 자료. 매수 추천 아님."}


def sizing_rule(loss_budget: float, cost_pct: float) -> str:
    if not loss_budget or loss_budget <= 0:
        return "손실 한도(원)를 loss_budget으로 주면 픽마다 주수를 계산해요 (지금은 비어 있음)"
    return (f"주수 = floor({loss_budget:,.0f}원 / 주당 손실), 주당 손실 = |진입 − 손절| + 진입가 × 왕복 비용 {cost_pct:g}%."
            " 정액 수수료는 없음으로 봄")


def trend_of(rep: dict, code: str) -> dict:
    """이어지는 픽(holding)·이어지는 추세(trend)·오늘 시작(started_today). 없으면 빈 dict."""
    out = {}
    for key, name in (("holding", "holding"), ("going", "trend"), ("started", "started_today")):
        x = next((x for x in rep.get(key) or [] if x.get("code") == code), None)
        if x:
            out[name] = {k: v for k, v in x.items() if k not in ("code", "name", "market") and v not in (None, "")}
    if "trend" in out or "started_today" in out:
        out["trend_note"] = "base = 추세 기준 저점(종가가 이 아래면 추세 끝, 손절가 아님). 지켜보는 정보이고 매수 신호 아님"
    return out


def trends(date: str = "", limit: int = 20) -> dict:
    """이어지는 추세 목록: 오늘 시작 · 진행 · 쉬는 중 · 끝남."""
    rep = report(date)
    g = rep.get("going") or []
    by = {s: [x for x in g if x["state"] == s] for s in ("진행", "쉬는 중", "시세 없음", "끝남")}
    return {"date": rep["date"], "counts": {k: len(v) for k, v in by.items()} | {"오늘 시작": len(rep.get("started") or [])},
            "started_today": (rep.get("started") or [])[:limit], "items": {k: v[:limit] for k, v in by.items() if v},
            "holding": rep.get("holding") or [],
            "note": "지켜보는 목록. 매수 신호 아님. 추세가 깨진 종목은 빠지므로 실제보다 좋아 보일 수 있음"}


def stock(code: str, date: str = "", history: int = 10, loss_budget: float = 0, cost_pct: float = COST_PCT) -> dict:
    """한 종목이 스캔에서 어디에 있는지 + 근거 + 최근 이력 + 실제 승률 기록."""
    rep = report(date)
    out: dict = {"date": rep["date"], "code": code, "tier": None}
    for tier in ("picks", "watch", "near"):
        for i, x in enumerate(rep.get(tier) or []):
            if x.get("code") == code:
                out["tier"], out["rank"], out["name"] = tier, i + 1, x.get("name")
                if tier == "picks":
                    out["detail"] = {**pick_row(rep, x, i + 1, loss_budget, cost_pct),
                                     "checklist": x.get("checklist"),
                                     "evidence": (x.get("evidence") or {}).get("sections"),
                                     "score_parts": (x.get("score") or {}).get("parts"), "fund": x.get("fund"),
                                     "inst": x.get("inst"), "setups": x.get("setups")}
                elif tier == "watch":
                    out["detail"] = pick_row(rep, x, i + 1, loss_budget, cost_pct)
                else:
                    out["detail"] = x
                break
        if out["tier"]:
            break
    fu = _followup(rep, code)
    if fu:
        out["breakout_followup"] = fu
    dropped = [d for d in ((rep.get("diff") or {}).get("dropped") or []) if d.get("code") == code]
    if dropped:
        out["dropped_from_picks"] = dropped[0]
    if not out["tier"] and not dropped:
        out["note"] = "이 날짜 스캔의 픽·관심·다음 순위에 없음 (셋업·추세 조건 미달). 차트는 kis_analyze로 확인"
    out |= trend_of(rep, code)
    if "trend" in out or "holding" in out:
        out.pop("note", None)
    hist = []
    for d in dates()[:max(1, min(int(history), 30))]:
        try:
            r = report(d)
        except Exception:  # noqa: BLE001
            continue
        where = next(((t, i + 1) for t in ("picks", "watch", "near")
                      for i, x in enumerate(r.get(t) or []) if x.get("code") == code), None)
        hist.append({"date": d, "tier": where[0] if where else None, "rank": where[1] if where else None})
    out["history"] = hist
    try:
        tr = fetch("track.json")
        out["track_records"] = [x for x in tr.get("records", []) if x.get("code") == code][:10]
    except Exception:  # noqa: BLE001
        pass
    return out


def changes(date: str = "") -> dict:
    rep = report(date)
    d = rep.get("diff") or {}
    marks = d.get("marks") or {}
    names = {x["code"]: x.get("name") for t in ("picks", "watch") for x in rep.get(t) or []}
    groups: dict[str, list] = {}
    for code, m in marks.items():
        groups.setdefault(m.get("status", "?"), []).append({"code": code, "name": names.get(code), **m})
    return {"date": rep["date"], "prev_date": d.get("prev_date"), "by_status": groups, "dropped": d.get("dropped")}


def performance() -> dict:
    tr = fetch("track.json")
    out = {"updated": tr.get("updated"), "start": tr.get("start"), "rules": tr.get("rules"), "line": tr.get("line"),
           "groups": tr.get("groups")}
    recs = tr.get("records") or []
    out["open_or_waiting"] = [r for r in recs if r.get("status") in ("진행중", "대기중")][:30]
    out["recent_closed"] = [r for r in recs if r.get("status") in ("승", "패")][:20]
    try:
        out["arena"] = fetch("arena.json")
    except Exception:  # noqa: BLE001
        pass
    return out
