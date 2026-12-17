"""스캔 결과·업종 저장분에서 요약을 뽑는 순수 함수 (MCP market_brief, 텔레그램 저녁 요약이 같이 쓴다).

입력은 사이트에 올라가는 JSON 그대로: reports/DATE.json(rep), sectors/DATE.json(sec).
"""
from __future__ import annotations

MKT = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}


def kinds(p: dict) -> list[str]:
    ks = p.get("kinds") or {s.get("kind") for s in p.get("setups", []) if s.get("kind")}
    return [k for k in ("돌파", "눌림", "대기") if k in ks]


def regime(rep: dict) -> dict:
    hl = rep.get("health") or {}
    out = {}
    for m, g in (rep.get("regime") or {}).items():
        out[m] = {"state": g.get("state"), "size": g.get("size"), "reasons": g.get("reasons")}
        h = hl.get(m)
        if h:
            out[m]["health"] = {"good": h.get("good"), "weak": h.get("weak"), "n": h.get("n"),
                                "headline": h.get("headline"),
                                "items": [{k: i.get(k) for k in ("label", "value", "sub", "state")} for i in h.get("items") or []]}
    return out


def _row(p: dict, tier: str, rank: int) -> dict:
    r = p.get("risk") or {}
    sc = p.get("score")
    return {"tier": tier, "rank": rank, "code": p["code"], "name": p.get("name"), "market": p.get("market"),
            "close": p.get("close"), "setup": p.get("main_setup"), "kinds": kinds(p),
            "score": sc.get("total") if isinstance(sc, dict) else sc,
            "grade": sc.get("grade") if isinstance(sc, dict) else p.get("grade"),
            "entry": r.get("entry"), "stop": r.get("stop"), "stop_pct": r.get("stop_pct"), "target_2r": r.get("target_2r"),
            "exit_ma10": p.get("exit_ma10"), "bear": bool(p.get("bear_market")),
            "squeeze": p.get("squeeze"),
            "sector": (p.get("sector") or {}).get("name"), "sector_tier": (p.get("sector") or {}).get("tier")}


def picks(rep: dict, n: int = 10) -> list[dict]:
    return [_row(p, "픽", i + 1) for i, p in enumerate((rep.get("picks") or [])[:n])]


def breakouts(rep: dict) -> list[dict]:
    """오늘 종가 기준 '돌파' 셋업이 나온 픽·관심 종목 (점수 순)."""
    out = [_row(p, "픽", i + 1) for i, p in enumerate(rep.get("picks") or []) if "돌파" in kinds(p)]
    out += [_row(p, "관심", i + 1) for i, p in enumerate(rep.get("watch") or []) if "돌파" in kinds(p)]
    return out


def sectors(sec: dict | None, n: int = 5) -> dict:
    """시장별 주도 업종(강도 순 상위 n)과 약세 업종(하위 3), 지난주 대비 순위 변화."""
    out = {}
    for m, v in ((sec or {}).get("markets") or {}).items():
        rows = [r for r in v.get("sectors") or [] if r.get("rank")]
        rows.sort(key=lambda r: r["rank"])
        slim = lambda r: {k: r.get(k) for k in ("name", "rank", "of", "tier", "rank_prev", "r1m", "r3m", "rel1m", "rel3m")}  # noqa: E731
        out[m] = {"leaders": [slim(r) for r in rows if r.get("tier") == "주도"][:n],
                  "laggards": [slim(r) for r in rows[::-1] if r.get("tier") == "약세"][:3],
                  "rising": [slim(r) for r in sorted(rows, key=lambda r: (r.get("rank_prev") or r["rank"]) - r["rank"],
                                                     reverse=True) if (r.get("rank_prev") or r["rank"]) - r["rank"] >= 3][:3]}
    return out


def _w(x) -> str:
    return "-" if x is None else f"{x:,.0f}"


def telegram_text(rep: dict, sec: dict | None, site: str = "") -> str:
    """저녁 스캔 요약 (텔레그램 한 통, 4096자 안)."""
    d = rep["date"]
    wd = "월화수목금토일"
    import datetime as dt
    day = dt.date.fromisoformat(d)
    lines = ["🤖 Claude 스크리너", f"📊 {day.month}/{day.day}({wd[day.weekday()]}) 장 마감 스캔"]
    rg = regime(rep)
    if rg:
        lines.append(" · ".join(f"{MKT.get(m, m)} {g['state']}(비중 {int((g['size'] or 0) * 100)}%)" for m, g in rg.items()))
        hh = [(m, g["health"]) for m, g in rg.items() if g.get("health")]
        if hh:
            lines.append("체력 " + " · ".join(f"{MKT.get(m, m)} 양호 {h['good']}·약화 {h['weak']}/{h['n']}" for m, h in hh))

    bo = breakouts(rep)
    lines += ["", f"🚀 오늘 돌파 {len(bo)}종목"]
    if not bo:
        lines.append("없음")
    for b in bo[:12]:
        lines.append(f"· {b['name']} ({MKT.get(b['market'], '')}) {b['tier']} {b['rank']}위 · {b['setup']}"
                     f"\n   진입 {_w(b['entry'])} 손절 {_w(b['stop'])} (−{b['stop_pct']}%)")
    if len(bo) > 12:
        lines.append(f"…외 {len(bo) - 12}종목")

    bc = rep.get("breakout_check") or {}
    done = [x for x in bc.get("items") or [] if x.get("status") in ("실패", "유지")]
    if done:
        fd = bc["from_date"]
        lines += ["", f"🧯 {int(fd[5:7])}/{int(fd[8:10])} 돌파 다음 날 종가 확인: {len(done)}종목 중 실패 {sum(x['status'] == '실패' for x in done)}"]
        for x in done:
            mark = "❌ 실패" if x["status"] == "실패" else "✅ 유지"
            lines.append(f"· {x['name']} {mark} · 종가 {_w(x['next_close'])} / 기준선 {_w(x['level'])} ({x['gap_pct']:+.1f}%)")

    ss = sectors(sec)
    if ss:
        lines += ["", "🏭 주도 업종 (1·3개월 강도)"]
        for m, v in ss.items():
            names = ", ".join(r["name"] + (f"↑{r['rank_prev'] - r['rank']}" if (r.get("rank_prev") or r["rank"]) - r["rank"] >= 3 else "")
                              for r in v["leaders"])
            lines.append(f"{MKT.get(m, m)}: {names or '-'}")

    pk = picks(rep)
    lines += ["", f"⭐ 오늘 픽 {len(pk)}"]
    if any(p.get("bear") for p in pk):
        lines.append("⚠️ 지수 200일선 아래 (하락장): 진입은 하되 손절 엄수")
    if not pk:
        lines.append("없음 (조건 통과 종목 없음)")
    for p in pk:
        tag = "·".join(p["kinds"]) or "-"
        st = f" · {p['sector']} {p['sector_tier']}" if p.get("sector_tier") else ""
        sq = p.get("squeeze")
        sq = f" · 🎯{'수렴 후 돌파' if sq['breakout'] else '이평 수렴'} {sq['spread']}%" if sq else ""
        lines.append(f"{p['rank']}. {p['name']} {p['score']}점 {p['grade']} · {tag}{st}{sq}"
                     f"\n   진입 {_w(p['entry'])} 손절 {_w(p['stop'])} · 청산 10일선 {_w(p['exit_ma10'])} 아래"
                     + (" · ⚠️하락장" if p.get("bear") else ""))
    if site:
        lines += ["", site]
    text = "\n".join(lines)
    return text if len(text) <= 4000 else text[:3990] + "\n…"


# ---------------- 금요일 주간 요약 ----------------
def _md(d: str | None) -> str:
    return f"{int(d[5:7])}/{int(d[8:10])}" if d else "-"


def _eok(v) -> str:
    return "-" if v is None else f"{v / 100:+,.0f}억"


def weekly_text(week: list[str], track: dict | None, sec: dict | None, flows: dict | None, site: str = "") -> str:
    """week: 이번 주 스캔 날짜들(오름차순). track: track.json, sec: 오늘 업종 저장분, flows: 오늘 수급 저장분(cum5)."""
    lo, hi = week[0], week[-1]
    inw = lambda d: bool(d) and lo <= d <= hi  # noqa: E731
    lines = ["🤖 Claude 스크리너", f"📅 {_md(lo)}~{_md(hi)} 주간 요약 (스캔 {len(week)}일)"]

    recs = [x for x in (track or {}).get("records", []) if x.get("tier") == "픽"]
    new = [x for x in recs if inw(x.get("date"))]
    wins = [x for x in recs if inw(x.get("win_date"))]
    stops = [x for x in recs if x.get("status") == "패" and inw(x.get("exit_date"))]
    expired = [x for x in recs if x.get("status") == "만기" and inw(x.get("exit_date"))]
    lines += ["", f"📈 이번 주 픽 {len({x['code'] for x in new})}종목"]
    lines.append(f"2R 도달 {len(wins)} · 손절 {len(stops)} · 20일 만기 {len(expired)}")
    for tag, xs, key in (("✅ 2R", wins, "win_date"), ("❌ 손절", stops, "exit_date")):
        if xs:
            lines.append(f"{tag}: " + ", ".join(f"{x['name']}({_md(x.get(key))})" for x in xs[:8]) + (" …" if len(xs) > 8 else ""))
    opn = [x for x in recs if x.get("status") == "진행중"]
    wait = [x for x in recs if x.get("status") == "대기중"]
    lines.append(f"보유 중 {len(opn)} · 진입 전 {len(wait)}")
    m = (((track or {}).get("groups") or {}).get("픽") or {}).get("all") or {}
    if m.get("n"):
        lines.append(f"누적 실제 승률 {m['win_rate']}% ({m['n']}건{', 표본 적음' if m.get('small') else ''}, 기준 {track.get('line', 30)}%)")

    if sec and sec.get("markets"):
        lines += ["", "🏭 업종 (이번 주 강도 순위 변화)"]
        for mk, v in sec["markets"].items():
            rows = [r for r in v.get("sectors") or [] if r.get("rank")]
            lead = [r["name"] for r in sorted(rows, key=lambda r: r["rank"]) if r.get("tier") == "주도"][:5]
            ch = sorted((r for r in rows if r.get("rank_prev")), key=lambda r: r["rank_prev"] - r["rank"], reverse=True)
            up = [f"{r['name']} {r['rank_prev']}→{r['rank']}" for r in ch if r["rank_prev"] - r["rank"] >= 3][:3]
            dn = [f"{r['name']} {r['rank_prev']}→{r['rank']}" for r in ch[::-1] if r["rank"] - r["rank_prev"] >= 3][:3]
            lines.append(f"{MKT.get(mk, mk)} 주도: {', '.join(lead) or '-'}")
            if up:
                lines.append(f"  ▲ {', '.join(up)}")
            if dn:
                lines.append(f"  ▼ {', '.join(dn)}")

    cum = (flows or {}).get("cum5") or {}
    if cum.get("lists"):
        lines += ["", f"💰 5일 누적 순매수 상위 ({_md(cum.get('from'))}~{_md(cum.get('to'))})"]
        for mk in ("KOSPI", "KOSDAQ"):
            for w, wn, col in (("foreign", "외국인", "foreign_amt"), ("inst", "기관", "inst_amt")):
                L = cum["lists"].get(f"{w}_{mk}") or []
                if L:
                    lines.append(f"{MKT[mk]} {wn}: " + ", ".join(f"{x['name']} {_eok(x.get(col))}" for x in L[:5]))
    if site:
        lines += ["", site]
    text = "\n".join(lines)
    return text if len(text) <= 4000 else text[:3990] + "\n…"
