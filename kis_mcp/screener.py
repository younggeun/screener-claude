"""스크리너 결과(gh-pages의 JSON)를 읽어 MCP 도구로 내준다. 한투 키 불필요."""
from __future__ import annotations

import os
import threading
import time

import requests

BASE = os.environ.get("SCREENER_BASE", "https://raw.githubusercontent.com/younggeun/screener-claude/gh-pages").rstrip("/")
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
    return {k: r.get(k) for k in ("entry", "stop", "stop_pct", "target_2r", "target_3r", "position_pct")}


def _mark(rep: dict, code: str) -> dict | None:
    return ((rep.get("diff") or {}).get("marks") or {}).get(code)


def regime_brief(rep: dict) -> dict:
    out = {}
    for m, g in (rep.get("regime") or {}).items():
        out[m] = {k: g.get(k) for k in ("state", "size", "close", "ma50", "breadth_pct", "ftd", "reasons")}
        out[m]["distribution_days"] = len(g.get("distribution_days") or [])
    return out


def pick_row(rep: dict, p: dict, rank: int) -> dict:
    score = p.get("score")
    return {
        "rank": rank, "code": p["code"], "name": p.get("name"), "market": p.get("market"), "close": p.get("close"),
        "score": score.get("total") if isinstance(score, dict) else score,
        "grade": score.get("grade") if isinstance(score, dict) else p.get("grade"),
        "kinds": _kinds(p), "methods": p.get("methods"), "setup": p.get("main_setup"), "rs": p.get("rs"),
        "summary": (p.get("evidence") or {}).get("summary") or p.get("summary"),
        "risk": _risk(p), "vs_prev": _mark(rep, p["code"]),
    }


def today(date: str = "", tier: str = "picks", limit: int = 10) -> dict:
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
        items = [pick_row(rep, x, i + 1) for i, x in enumerate(rows[:limit])]
    return {"date": rep["date"], "generated_at": rep.get("generated_at"), "tier": tier, "total": len(rows),
            "counts": rep.get("counts"), "regime": regime_brief(rep), "items": items,
            "note": "차트 검토 순서를 정하는 참고 자료. 매수 추천 아님."}


def stock(code: str, date: str = "", history: int = 10) -> dict:
    """한 종목이 스캔에서 어디에 있는지 + 근거 + 최근 이력 + 실제 승률 기록."""
    rep = report(date)
    out: dict = {"date": rep["date"], "code": code, "tier": None}
    for tier in ("picks", "watch", "near"):
        for i, x in enumerate(rep.get(tier) or []):
            if x.get("code") == code:
                out["tier"], out["rank"], out["name"] = tier, i + 1, x.get("name")
                if tier == "picks":
                    out["detail"] = {**pick_row(rep, x, i + 1), "evidence": (x.get("evidence") or {}).get("sections"),
                                     "score_parts": (x.get("score") or {}).get("parts"), "fund": x.get("fund"),
                                     "inst": x.get("inst"), "setups": x.get("setups")}
                elif tier == "watch":
                    out["detail"] = pick_row(rep, x, i + 1)
                else:
                    out["detail"] = x
                break
        if out["tier"]:
            break
    dropped = [d for d in ((rep.get("diff") or {}).get("dropped") or []) if d.get("code") == code]
    if dropped:
        out["dropped_from_picks"] = dropped[0]
    if not out["tier"] and not dropped:
        out["note"] = "이 날짜 스캔의 픽·관심·다음 순위에 없음 (셋업·추세 조건 미달). 차트는 kis_analyze로 확인"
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
