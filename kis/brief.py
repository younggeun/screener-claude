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


def _r(x: float, n: int = 1) -> str:
    """+3.2% / −1.0% (0 으로 반올림되면 부호 없이)."""
    v = round(float(x), n)
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.{n}f}%"


def _amt(v: float) -> str:
    """백만원 → +1.6조 / −3,987억."""
    a, s = abs(v) / 100, "+" if v > 0 else "−" if v < 0 else ""
    return s + (f"{a / 1e4:.1f}조" if a >= 1e4 else f"{a:,.0f}억")


# 텔레그램 요약은 폰에서 훑는 글이다: 한 줄에 하나, 한글 스무 자 안쪽, 묶음마다 다섯 줄까지. 나머지는 사이트에서.
SHOW = 5


def _rest(n: int, k: int = SHOW) -> list[str]:
    return [f"외 {n - k}개"] if n > k else []


def past_lines(rep: dict) -> list[str]:
    """지난 픽 (앞선 날 픽이 손절 자리를 지키는 동안): 많이 오른 셋 + 오늘 깨진 것."""
    hs = rep.get("past") or []
    if not hs:
        return []
    bad = [h for h in hs if h["state"] == "깨짐"]
    ok = sorted((h for h in hs if h["state"] != "깨짐"), key=lambda h: -h["ret"])
    out = []
    if ok:
        out += ["", _b(f"📌 지난 픽 {len(ok)}")] + [f"{_e(h['name'])} {_r(h['ret'])}" for h in ok[:3]] + _rest(len(ok), 3)
    if bad:
        out += ["", _b(f"✂️ 손절 자리 깨짐 {len(bad)}")] + [f"{_e(h['name'])} {_r(h['ret'])}" for h in bad[:SHOW]] + _rest(len(bad))
    return out


def mood_lines(mood: dict | None, series: dict | None, d: str) -> list[str]:
    """시장 전체 수급과 변동성 (kis/moodsnap.py 가 저장한 값). 그날 값이 아니면 날짜를 붙인다."""
    late = lambda x: "" if x == d else f" ({int(x[5:7])}/{int(x[8:10])})"  # noqa: E731
    out = []
    for m, v in ((mood or {}).get("market") or {}).items():
        w = v["w"]
        out += ([""] if out else []) + [MKT.get(m, m) + late(v["d"][-1])]
        for k, t in (("foreign", "외국인"), ("inst", "기관")):
            n = w[k]["run"]
            out.append(f"  {t} {_amt(w[k]['v'][-1])}" + (f" · {abs(n)}일 연속" if abs(n) >= 3 else ""))
    vs = []
    for k, t in (("vkospi", "VKOSPI"), ("vix", "VIX")):
        s = (series or {}).get(k) or {}
        z = [(a, b) for a, b in zip(s.get("d") or [], s.get("v") or []) if a <= d]
        if len(z) > 1:
            vs.append(f"{t} {z[-1][1]:.1f} ({_r((z[-1][1] / z[-2][1] - 1) * 100)}){late(z[-1][0])}")
    if vs:
        out += ([""] if out else []) + vs
    return ["", _b("💰 수급"), *out] if out else []


def flow_lines(rep: dict, mood: dict | None = None) -> list[str]:
    """흐름 (screener/wide.py): 개수와 오늘 돌파한 종목. 연기금·외국인이 사는 종목을 먼저 (목록 안의 순서만, 뽑는 것과 무관)."""
    xs = rep.get("wide") or []
    if not xs:
        return []
    own = (mood or {}).get("own") or {}
    n = lambda st: sum(x["st"] == st for x in xs)  # noqa: E731

    def who(x):
        f, p, _, both = own.get(x.get("code")) or (0, 0, 0, 0)
        return f"연기금 {p}일째" if p else "외국인+연기금" if both else f"외국인 {f}일째" if f else ""
    out = ["", _b(f"📈 흐름 {len(xs)}"), f"뚫기 직전 {n('뚫기 직전')} · 새로 {sum(bool(x['new']) for x in xs)}"]
    bo = sorted((x for x in xs if x["st"] == "오늘 돌파"), key=lambda x: not who(x))
    if bo:
        out += ["", f"오늘 돌파 {len(bo)}"]
        out += [f"  {_e(x['name'])} {_r(x['change_pct'], 0)}" + (f" · {who(x)}" if who(x) else "") for x in bo[:SHOW]]
        out += ["  " + r for r in _rest(len(bo))]
    return out


def cal_lines(rep: dict, cal: dict | None) -> list[str]:
    """우리 목록 종목의 다음 거래일까지 일정 (kis/calsnap.py). 없으면 안 보인다."""
    import datetime as dt
    if not cal or cal.get("date") != rep["date"]:
        return []
    nx = dt.date.fromisoformat(rep["date"]) + dt.timedelta(days=1)
    while nx.weekday() >= 5 or nx.isoformat() in cal["hol"]:
        nx += dt.timedelta(days=1)
    kind = {}
    for k in ("wide", "past", "watch", "picks"):
        kind.update({x["code"]: k for x in rep.get(k) or []})
    on = lambda d, c: c in kind and rep["date"] < d <= nx.isoformat()  # noqa: E731
    out = [(c, k) for d, c, k, *_ in cal["ev"] if on(d, c)] + [(c, "실적 발표" if st == 1 else "실적 예상") for c, (d, st, _) in cal["earn"].items() if st < 2 and on(d, c)]
    out = sorted(dict.fromkeys(out), key=lambda x: ("picks", "watch", "past", "wide").index(kind[x[0]]))
    return ["", _b(f"📅 {nx.month}/{nx.day} 일정 {len(out)}")] + [f"{_e(cal['n'][c])} · {k}" for c, k in out[:SHOW]] + _rest(len(out)) if out else []


def telegram_text(rep: dict, sec: dict | None, site: str = "", groups: dict | None = None,
                  mood: dict | None = None, series: dict | None = None, cal: dict | None = None) -> str:
    """저녁 스캔 요약 (텔레그램 한 통, HTML, 4096자 안)."""
    d = rep["date"]
    import datetime as dt
    day = dt.date.fromisoformat(d)
    wd = "월화수목금토일"[day.weekday()]
    lines = [f"🤖 {_b(f'Claude 스크리너 · {day.month}/{day.day}({wd})')}"]
    pk = picks(rep)
    rg = regime(rep)
    lines += [""] if rg else []
    for m, g in rg.items():
        lines.append(f"{MKT.get(m, m)} {_b(_e(g['state']))} · 비중 {int((g['size'] or 0) * 100)}%")
    if any(p.get("bear") for p in pk):
        lines.append("⚠️ 하락장이라 손절은 꼭 지키기")
    lines += mood_lines(mood, series, d)

    lines += ["", _b(f"⭐ 오늘 픽 {len(pk) or '없음'}")]
    for i, p in enumerate(pk):
        tag = "·".join(p["kinds"])
        lines += ([""] if i else []) + [f"{p['rank']}. {_b(_e(p['name']))}" + (f" · {tag}" if tag else ""),
                                        f"  진입 {_w(p['entry'])} · 손절 {_w(p['stop'])}"]
    bo = [b for b in breakouts(rep) if b["tier"] != "픽"]
    if bo:
        lines += ["", _b(f"🚀 관심 종목 돌파 {len(bo)}")] + [_e(b["name"]) for b in bo[:SHOW]] + _rest(len(bo))
    pw = pullback_waits(rep)
    if pw:
        lines += ["", _b(f"⏳ 눌림 대기 {len(pw)}")]
        for w in pw[:3]:
            lines += [_e(w["name"]), f"  눌림 진입 {_w(w['pullback']['low'])}~{_w(w['pullback']['high'])}"]
        lines += _rest(len(pw), 3)

    lines += past_lines(rep)
    bc = rep.get("breakout_check") or {}
    bad = [x for x in bc.get("items") or [] if x.get("status") == "실패"]
    if bad:
        fd = bc["from_date"]
        lines += ["", _b(f"🧯 {int(fd[5:7])}/{int(fd[8:10])} 돌파 실패 {len(bad)}")] + [_e(x["name"]) for x in bad[:SHOW]] + _rest(len(bad))
    lines += flow_lines(rep, mood)
    lines += cal_lines(rep, cal)

    gl = lead_groups(groups)
    ss = None if gl else sectors(sec)
    if gl:
        lines += ["", _b("🏭 강한 업종")] + [f"{g['rank']}. {_e(g['name'])}" for g in gl[:3]]
    elif ss:
        lines += ["", _b("🏭 강한 업종")]
        for m, v in ss.items():
            lines += [f"{MKT.get(m, m)}"] + [f"  {_e(r['name'])}" for r in v["leaders"][:3]]
    lines += _link(site)
    return _fit(lines)


def lead_groups(groups: dict | None, n: int = 5) -> list[dict]:
    """주도 그룹(groups/DATE.json): '주도' 등급을 순위대로 n개까지 (없으면 빈 목록)."""
    gs = (groups or {}).get("groups") or []
    return sorted((g for g in gs if g.get("tier") == "주도"), key=lambda g: g["rank"])[:n]


# ---------------- 주간 요약 (그 주 마지막 거래일) ----------------
def _md(d: str | None) -> str:
    return f"{int(d[5:7])}/{int(d[8:10])}" if d else "-"


def weekly_text(week: list[str], track: dict | None, sec: dict | None, flows: dict | None, site: str = "",
                reps: list[dict] | None = None) -> str:
    """week: 이번 주 스캔 날짜들(오름차순). track: track.json, sec: 오늘 업종 저장분, flows: 오늘 수급 저장분(cum5)."""
    lo, hi = week[0], week[-1]
    inw = lambda d: bool(d) and lo <= d <= hi  # noqa: E731
    lines = [f"🤖 {_b(f'Claude 스크리너 · 주간 {_md(lo)}~{_md(hi)}')}"]

    recs = [x for x in (track or {}).get("records", []) if x.get("tier") == "픽"]
    new = {x["code"] for x in recs if inw(x.get("date"))}
    wins = [x for x in recs if inw(x.get("win_date"))]
    stops = [x for x in recs if x.get("status") == "패" and inw(x.get("exit_date"))]
    expired = [x for x in recs if x.get("status") == "만기" and inw(x.get("exit_date"))]
    opn = sum(x.get("status") == "진행중" for x in recs)

    lines += ["", _b("⭐ 이번 주 픽"), f"새 픽 {len(new)} · 진행 중 {opn}", f"목표 도달 {len(wins)} · 손절 {len(stops)}"]
    m = (((track or {}).get("groups") or {}).get("픽") or {}).get("all") or {}
    if m.get("n"):
        lines.append(f"지금까지 승률 {_pct(m['win_rate'])} ({m['n']}건)")
    for tag, xs, key in (("✅ 목표 도달", wins, "win_date"), ("❌ 손절", stops, "exit_date"), ("⏱ 20일 지남", expired, "exit_date")):
        if xs:
            xs = sorted(xs, key=lambda x: x[key], reverse=True)
            lines += ["", _b(f"{tag} {len(xs)}")] + [f"{_e(x['name'])} · {_md(x[key])}" for x in xs[:SHOW]] + _rest(len(xs))

    ch = [(r["rank_prev"] - r["rank"], mk, r) for mk, v in ((sec or {}).get("markets") or {}).items()
          for r in v.get("sectors") or [] if r.get("rank") and r.get("rank_prev")]
    for tag, z in (("🔼 순위 오른 업종", sorted((c for c in ch if c[0] >= 3), key=lambda c: -c[0])),
                   ("🔽 순위 내린 업종", sorted((c for c in ch if c[0] <= -3), key=lambda c: c[0]))):
        if z:
            lines += ["", _b(tag)] + [f"{MKT.get(mk, mk)} {_e(r['name'])} {r['rank_prev']}→{r['rank']}위" for _, mk, r in z[:3]]

    cum = (flows or {}).get("cum5") or {}
    for w, wn in (("foreign", "외국인"), ("inst", "기관")):
        z = sorted((x for mk in ("KOSPI", "KOSDAQ") for x in ((cum.get("lists") or {}).get(f"{w}_{mk}") or []) if x.get(f"{w}_amt")),
                   key=lambda x: -x[f"{w}_amt"])
        if z:
            lines += ["", _b(f"💰 {wn} 5일 매수 상위")] + [f"{_e(x['name'])} {_amt(x[f'{w}_amt'])}" for x in z[:3]]
    lines += _link(site)
    return _fit(lines)
