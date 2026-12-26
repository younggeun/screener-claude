"""스캔 결과·업종 저장분에서 요약을 뽑는 순수 함수 (MCP market_brief, 텔레그램 저녁 요약이 같이 쓴다).

입력은 사이트에 올라가는 JSON 그대로: reports/DATE.json(rep), sectors/DATE.json(sec).
"""
from __future__ import annotations

MKT = {"KOSPI": "코스피", "KOSDAQ": "코스닥"}


def kinds(p: dict) -> list[str]:
    ks = p.get("kinds") or {s.get("kind") for s in p.get("setups", []) if s.get("kind")}
    return [k for k in ("돌파", "눌림", "대기", "눌림 대기") if k in ks]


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
            "stop_basis": r.get("stop_basis"),
            "exit_ma10": p.get("exit_ma10"), "bear": bool(p.get("bear_market")),
            "squeeze": p.get("squeeze"), "pullback": p.get("pullback"),
            "sector": (p.get("sector") or {}).get("name"), "sector_tier": (p.get("sector") or {}).get("tier")}


def picks(rep: dict, n: int = 10) -> list[dict]:
    return [_row(p, "픽", i + 1) for i, p in enumerate((rep.get("picks") or [])[:n])]


def pullback_waits(rep: dict) -> list[dict]:
    """관심 중 '눌림 대기': 손절폭만 8%를 넘어 픽에서 빠진 종목. 구간까지 눌리면 진입 자리 (점수 순)."""
    return [_row(p, "관심", i + 1) for i, p in enumerate(rep.get("watch") or []) if p.get("pullback")]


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


# 텔레그램 글은 parse_mode=HTML 로 보낸다 (screener.telegram.send). 섹션 제목은 <b>, 항목은 • 한 줄, 섹션 사이 빈 줄 하나.
def _e(x) -> str:
    from html import escape
    return escape(str(x if x is not None else "-"), quote=False)


def _b(x: str) -> str:
    return f"<b>{x}</b>"


def _link(site: str) -> list[str]:
    if not site:
        return []
    from html import escape
    shown = site.split("://", 1)[-1].rstrip("/")
    return ["", f'🔗 <a href="{escape(site)}">{escape(shown)}</a>']


def _fit(lines: list[str]) -> str:
    """4000자 안으로. 태그는 한 줄 안에서 닫히므로 줄 단위로 자르면 HTML이 깨지지 않는다."""
    text = "\n".join(lines)
    if len(text) <= 4000:
        return text
    out, n = [], 0
    for ln in lines:
        if n + len(ln) + 1 > 3980:
            break
        out.append(ln)
        n += len(ln) + 1
    return "\n".join(out) + "\n…"


def _pct(x) -> str:
    return f"{x:g}%" if isinstance(x, (int, float)) else f"{x}%"


def past_note(rep: dict, code: str) -> str:
    """오늘 픽이 지난 픽과 겹칠 때의 안내 (사이트 pastNote 와 같은 문구). 겹치지 않으면 빈 문자열."""
    h = next((h for h in rep.get("past") or [] if h["code"] == code), None)
    if not h or not any(p["code"] == code for p in rep.get("picks") or []):
        return ""
    day = _md(h["pick_date"])
    return f"{day} 픽은 손절 자리를 깼고, 오늘 새로 나온 픽" if h["state"] == "깨짐" else f"{day}에도 픽 · 그 뒤 {h['ret']:+.1f}%"


def past_lines(rep: dict) -> list[str]:
    """지난 픽 (앞선 날 픽이 손절 자리를 지키는 동안): 개수 + 많이 오른 순 이름 + 오늘 깨진 것."""
    hs = rep.get("past") or []
    if not hs:
        return []
    bad = [h for h in hs if h["state"] == "깨짐"]
    ok = [h for h in hs if h["state"] != "깨짐"]
    names = lambda xs: ", ".join(f"{_e(h['name'])} {h['ret']:+.1f}%" for h in xs[:8]) + (f" 외 {len(xs) - 8}" if len(xs) > 8 else "")  # noqa: E731
    out = ["", _b(f"📌 지난 픽 {len(ok)}") + " (픽한 날 종가 대비)"]
    if ok:
        out.append("• " + names(ok))
    if bad:
        out.append(f"• 손절 자리 깨짐 {len(bad)}: " + names(bad))
    return out


def _amt(v: float) -> str:
    """백만원 → +1.6조 / −3,987억."""
    a, s = abs(v) / 100, "+" if v > 0 else "−" if v < 0 else ""
    return s + (f"{a / 1e4:.1f}조" if a >= 1e4 else f"{a:,.0f}억")


def mood_lines(mood: dict | None, series: dict | None, d: str) -> list[str]:
    """시장 전체 수급과 변동성 (kis/moodsnap.py 가 저장한 값). 그날 값이 아니면 날짜를 붙인다."""
    late = lambda x: "" if x == d else f" ({int(x[5:7])}/{int(x[8:10])})"  # noqa: E731
    out = []
    for m, v in ((mood or {}).get("market") or {}).items():
        w = v["w"]
        out.append(f"• {MKT.get(m, m)}{late(v['d'][-1])} " + " · ".join(
            f"{t} {_amt(w[k]['v'][-1])}" + (f"({abs(w[k]['run'])}일째)" if abs(w[k]["run"]) >= 3 else "")
            for k, t in (("foreign", "외국인"), ("inst", "기관"), ("pension", "연기금"))))
    vs = []
    for k, t in (("vkospi", "VKOSPI"), ("vix", "VIX")):
        s = (series or {}).get(k) or {}
        z = [(a, b) for a, b in zip(s.get("d") or [], s.get("v") or []) if a <= d]
        if len(z) > 1:
            vs.append(f"{t} {z[-1][1]:.1f} ({(z[-1][1] / z[-2][1] - 1) * 100:+.1f}%)".replace("(-", "(−") + late(z[-1][0]))
    if vs:
        out.append("• " + " · ".join(vs))
    return ["", _b("💰 수급·변동성"), *out] if out else []


def own_lines(rep: dict, mood: dict | None) -> list[str]:
    """흐름 종목 중 연기금이 이어 사는 것, 외국인과 연기금이 같이 산 것."""
    own = (mood or {}).get("own") or {}
    xs = [(x["name"], own[x["code"]]) for x in rep.get("wide") or [] if x["code"] in own]
    p = sorted((x for x in xs if x[1][1]), key=lambda x: -x[1][1])
    b = [x for x in xs if x[1][3]]
    more = lambda z: f" 외 {len(z) - 6}" if len(z) > 6 else ""  # noqa: E731
    return ([f"• 연기금 매수 {len(p)}: " + ", ".join(f"{_e(n)} {o[1]}일째" for n, o in p[:6]) + more(p)] if p else []) + (
        [f"• 외국인+연기금 {len(b)}: " + ", ".join(_e(n) for n, _ in b[:6]) + more(b)] if b else [])


def flow_lines(rep: dict) -> list[str]:
    """흐름 (screener/wide.py): 몇 종목인지 + 오늘 돌파·뚫기 직전·새로 들어온 것의 이름 (직접 골라 보는 목록)."""
    xs = rep.get("wide") or []
    if not xs:
        return []
    out = ["", _b(f"📈 흐름 {len(xs)}") + " (골라 보는 목록)"]
    for lab, z in (("오늘 돌파", [x for x in xs if x["st"] == "오늘 돌파"]), ("뚫기 직전", [x for x in xs if x["st"] == "뚫기 직전"]),
                   ("새로 들어옴", [x for x in xs if x["new"] and x["st"] not in ("오늘 돌파", "뚫기 직전")])):
        if z:
            out.append(f"• {lab} {len(z)}: " + ", ".join(f"{_e(x['name'])} {x['change_pct']:+.0f}%" for x in z[:6])
                       + (f" 외 {len(z) - 6}" if len(z) > 6 else ""))
    return out


def telegram_text(rep: dict, sec: dict | None, site: str = "", groups: dict | None = None,
                  mood: dict | None = None, series: dict | None = None) -> str:
    """저녁 스캔 요약 (텔레그램 한 통, HTML, 4096자 안)."""
    d = rep["date"]
    wd = "월화수목금토일"
    import datetime as dt
    day = dt.date.fromisoformat(d)
    lines = [f"🤖 {_b(f'Claude 스크리너 · {day.month}/{day.day}({wd[day.weekday()]}) 마감')}", ""]
    rg = regime(rep)
    if rg:
        lines.append(_b("시장") + " " + " · ".join(f"{MKT.get(m, m)} {_e(g['state'])} {int((g['size'] or 0) * 100)}%"
                                                 for m, g in rg.items()))
        hh = [(m, g["health"]) for m, g in rg.items() if g.get("health")]
        if hh:
            ns = {h["n"] for _, h in hh}
            tail = f" (/{ns.pop()})" if len(ns) == 1 else ""
            lines.append(_b("체력") + " " + " · ".join(
                f"{MKT.get(m, m)} 양호 {h['good']}·약화 {h['weak']}" + ("" if tail else f"/{h['n']}") for m, h in hh) + tail)

    bo = breakouts(rep)
    pk = picks(rep)
    pw = pullback_waits(rep)
    lines.append(f"{_b('돌파')} {len(bo) or '없음'} · {_b('픽')} {len(pk) or '없음'}"
                 + (f" · {_b('눌림 대기')} {len(pw)}" if pw else ""))
    lines += mood_lines(mood, series, d)

    if bo:
        lines += ["", _b(f"🚀 오늘 돌파 {len(bo)}종목")]
        for b in bo[:12]:
            lines.append(f"• {_b(_e(b['name']))} {MKT.get(b['market'], '')} {b['tier']} {b['rank']}위 · {_e(b['setup'])}")
            lines.append(f"   진입 {_w(b['entry'])} · 손절 {_w(b['stop'])} (−{b['stop_pct']}%)")
        if len(bo) > 12:
            lines.append(f"…외 {len(bo) - 12}종목")

    bc = rep.get("breakout_check") or {}
    done = [x for x in bc.get("items") or [] if x.get("status") in ("실패", "유지")]
    if done:
        fd = bc["from_date"]
        lines += ["", _b(f"🧯 {int(fd[5:7])}/{int(fd[8:10])} 돌파 다음 날 종가 확인")
                  + f" {len(done)}종목 중 실패 {sum(x['status'] == '실패' for x in done)}"]
        for x in done:
            mark = "❌ 실패" if x["status"] == "실패" else "✅ 유지"
            lines.append(f"• {_e(x['name'])} {mark} · 종가 {_w(x['next_close'])} / 기준선 {_w(x['level'])} ({x['gap_pct']:+.1f}%)")

    if pk:
        lines += ["", _b(f"⭐ 오늘 픽 {len(pk)}")]
        if any(p.get("bear") for p in pk):
            lines.append("⚠️ 지수 200일선 아래 (하락장): 진입은 하되 손절 엄수")
        for p in pk:
            tag = "·".join(p["kinds"]) or "-"
            lines.append(f"{p['rank']}. {_b(_e(p['name']))} {p['score']}점 {_e(p['grade'])} · {tag}"
                         + (" · ⚠️하락장" if p.get("bear") else ""))
            lines.append(f"   진입 {_w(p['entry'])} · 손절 {_w(p['stop'])}"
                         + (f" ({_e(p['stop_basis'])})" if "ATR" in (p.get("stop_basis") or "") else "")
                         + (f" · 청산 10일선 {_w(p['exit_ma10'])} 아래" if p.get("exit_ma10") is not None else ""))
            note = past_note(rep, p["code"])
            if note:
                lines.append("   ↪ " + _e(note))
            extra = []
            if p.get("sector_tier"):
                extra.append(f"{_e(p['sector'])} {_e(p['sector_tier'])}")
            sq = p.get("squeeze")
            if sq:
                extra.append(f"🎯{'수렴 후 돌파' if sq['breakout'] else '이평 수렴'} {sq['spread']}%")
            if extra:
                lines.append("   " + " · ".join(extra))

    lines += past_lines(rep)
    fl = flow_lines(rep)
    lines += fl + (own_lines(rep, mood) if fl else [])

    if pw:
        lines += ["", _b(f"⏳ 눌림 대기 {len(pw)}") + " (손절폭만 8% 초과 · 픽 아님)"]
        for w in pw[:8]:
            z = w["pullback"]
            lines.append(f"• {_b(_e(w['name']))} {MKT.get(w['market'], '')} · {_e(z.get('setup'))} · 지금 손절 −{z['stop_pct_now']}%")
            lines.append(f"   눌림 진입 {_w(z['low'])}~{_w(z['high'])} · 손절 {_w(z['stop'])}")
        if len(pw) > 8:
            lines.append(f"…외 {len(pw) - 8}종목")

    gl = lead_groups(groups)
    if gl:
        lines += ["", _b("🏭 주도 그룹") + f" ({gl[0]['of']}그룹 중)"]
        for g in gl:
            mv = (g.get("rank_prev") or g["rank"]) - g["rank"]
            c = g.get("counts") or {}
            mine = " · ".join(f"{k} {c[s]}" for s, k in (("P", "픽"), ("W", "관심")) if c.get(s))
            lines.append(f"{g['rank']}. {_b(_e(g['name']))}" + (f" ↑{mv}" if mv >= 3 else "")
                         + f" · RS 중앙 {g['rs_med']:.0f} · 50일선 위 {g['above50']:.0f}%" + (f" · {mine}" if mine else ""))
    ss = None if gl else sectors(sec)
    if ss:
        lines += ["", _b("🏭 주도 업종") + " (1·3개월 강도)"]
        for m, v in ss.items():
            names = ", ".join(_e(r["name"]) + (f"↑{r['rank_prev'] - r['rank']}" if (r.get("rank_prev") or r["rank"]) - r["rank"] >= 3 else "")
                              for r in v["leaders"])
            lines.append(f"• {MKT.get(m, m)}: {names or '-'}")
    lines += _link(site)
    return _fit(lines)


def lead_groups(groups: dict | None, n: int = 5) -> list[dict]:
    """주도 그룹(groups/DATE.json): '주도' 등급을 순위대로 n개까지 (없으면 빈 목록)."""
    gs = (groups or {}).get("groups") or []
    return sorted((g for g in gs if g.get("tier") == "주도"), key=lambda g: g["rank"])[:n]


# ---------------- 금요일 주간 요약 ----------------
def _md(d: str | None) -> str:
    return f"{int(d[5:7])}/{int(d[8:10])}" if d else "-"


def _eok(v) -> str:
    return "-" if v is None else f"{v / 100:,.0f}억"


def _by_date(xs: list[dict], key: str, per_line: int = 3) -> list[str]:
    """날짜별(최근 먼저)로 묶어 • 한 줄씩. 한 날짜에 종목이 많으면 per_line개씩 다음 줄로 이어 쓴다."""
    out = []
    for d in sorted({x.get(key) for x in xs}, key=lambda d: d or "", reverse=True):
        names = [_e(x["name"]) for x in xs if x.get(key) == d]
        for i in range(0, len(names), per_line):
            head = f"• {_md(d)} " if i == 0 else "   "
            out.append(head + ", ".join(names[i:i + per_line]))
    return out


def weekly_text(week: list[str], track: dict | None, sec: dict | None, flows: dict | None, site: str = "",
                reps: list[dict] | None = None) -> str:
    """week: 이번 주 스캔 날짜들(오름차순). track: track.json, sec: 오늘 업종 저장분, flows: 오늘 수급 저장분(cum5)."""
    lo, hi = week[0], week[-1]
    inw = lambda d: bool(d) and lo <= d <= hi  # noqa: E731
    lines = [f"🤖 {_b(f'Claude 스크리너 · 주간 {_md(lo)}~{_md(hi)}')} ({len(week)}일)", ""]

    recs = [x for x in (track or {}).get("records", []) if x.get("tier") == "픽"]
    new = [x for x in recs if inw(x.get("date"))]
    wins = [x for x in recs if inw(x.get("win_date"))]
    stops = [x for x in recs if x.get("status") == "패" and inw(x.get("exit_date"))]
    expired = [x for x in recs if x.get("status") == "만기" and inw(x.get("exit_date"))]
    opn = [x for x in recs if x.get("status") == "진행중"]
    wait = [x for x in recs if x.get("status") == "대기중"]

    m = (((track or {}).get("groups") or {}).get("픽") or {}).get("all") or {}
    if m.get("n"):
        lines.append(f"{_b('실제 승률')} {_pct(m['win_rate'])} ({m['n']}건) · 기준 {_pct(track.get('line', 30))}"
                     + (" ⚠ 표본 적음" if m.get("small") else ""))
    summ = [f"{_b('이번 주 픽')} {len({x['code'] for x in new})}", f"2R {len(wins)}", f"손절 {len(stops)}"]
    if expired:
        summ.append(f"만기 {len(expired)}")
    summ.append(f"보유 {len(opn)}")
    if wait:
        summ.append(f"진입 전 {len(wait)}")
    lines.append(" · ".join(summ))

    for tag, xs, key in (("✅ 2R 도달", wins, "win_date"), ("❌ 손절", stops, "exit_date"), ("⏱ 20일 만기", expired, "exit_date")):
        if xs:
            lines += ["", _b(tag)] + _by_date(xs, key)


    if sec and sec.get("markets"):
        ch_lines = []
        for mk, v in sec["markets"].items():
            rows = [r for r in v.get("sectors") or [] if r.get("rank")]
            ch = sorted((r for r in rows if r.get("rank_prev")), key=lambda r: r["rank_prev"] - r["rank"], reverse=True)
            up = [f"{_e(r['name'])} {r['rank_prev']}→{r['rank']}" for r in ch if r["rank_prev"] - r["rank"] >= 3][:3]
            dn = [f"{_e(r['name'])} {r['rank_prev']}→{r['rank']}" for r in ch[::-1] if r["rank"] - r["rank_prev"] >= 3][:3]
            if up:
                ch_lines.append(f"• {MKT.get(mk, mk)} ▲ {', '.join(up)}")
            if dn:
                ch_lines.append(f"• {MKT.get(mk, mk)} ▼ {', '.join(dn)}")
        lines += ["", _b("🏭 업종 순위 변화")] + (ch_lines or ["• 큰 변화 없음"])

    cum = (flows or {}).get("cum5") or {}
    if cum.get("lists"):
        fl = []
        for mk in ("KOSPI", "KOSDAQ"):
            for w, wn, col in (("foreign", "외국인", "foreign_amt"), ("inst", "기관", "inst_amt")):
                L = cum["lists"].get(f"{w}_{mk}") or []
                if L:
                    fl.append(f"• {MKT[mk]} {wn}: " + ", ".join(f"{_e(x['name'])} {_eok(x.get(col))}" for x in L[:3]))
        if fl:
            lines += ["", _b("💰 5일 순매수 상위") + f" ({_md(cum.get('from'))}~{_md(cum.get('to'))})"] + fl
    lines += _link(site)
    return _fit(lines)
