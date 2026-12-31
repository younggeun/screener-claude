"""종목 일정 달력: 한투 예탁원 일정(증자·감자·병합·보호예수·새 주식) + DART 실적 발표일 + 공모주. 보여 주기만 하고 종목을 뽑는 데는 쓰지 않는다.

python -m kis.calsnap --out site
  cal/latest.json  사이트·텔레그램용. 날마다 덮어씀
    {date, hol:[휴장일], n:{코드:이름}, ev:[[날짜, 코드, 종류, 설명, 비율]], earn:{코드:[날짜, 상태, 지난 발표일]}, done:{코드:[날짜, 접수번호]}}
    ipo:[[청약 시작, 끝, 이름, 코드, 공모가(정해지기 전엔 희망가 아래), 희망가 위, 확정이면 1, 증권사, 상장일, DART 접수번호]]
    상태: 1 회사가 알린 날 · 0 작년 발표일로 본 예상 · 2 예상일이 지났는데 아직
    mac:[[날짜, 시각, 짧은 이름, 이름, 나온 값, 예상, 지난번]] 지난 여섯 달부터 석 달 뒤까지 (kis/macro.py)
    us:[[한국 날짜, 때, 이름, 닿는 업종, 상태, 나온 EPS, 예상 EPS, 티커]] 미국 주요 종목 실적 (kis/macro.py)
  cal/past.json    지난 여섯 달. {from, hol, n, ev:[위와 같음], rel:[[실적이 나온 날, 코드, 접수번호]]}
  cal/state.json   쌓아 두는 것 (앞으로 끝날 보호예수, 종목별 지난 발표일, 예고). 처음엔 kis/cal_seed.json 에서 시작
공모주는 앞날은 DART 증권신고서, 지난 것은 한투 (한투는 청약이 닥쳐야 올라온다).
한투 일정은 한 번에 20~100개까지만 오고 다음 쪽이 없어서 날짜를 반씩 나눠 받는다. 보호예수는 맡긴 날로만 찾아져서 새로 맡긴 것만 날마다 더한다.
DART 키는 주소에 들어가므로 예외는 종류만 찍는다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import re
import time
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from .client import KisClient, KisError
from .macro import macro, us_earn

SEED = Path(__file__).with_name("cal_seed.json")
AHEAD = 100            # 앞으로 며칠까지 달력에
BACK = 6               # 지난 몇 달까지 남길지
LIMIT = 90             # 이 초가 지나면 더 부르지 않고 받은 것만 저장 (저녁 스캔을 붙잡지 않게)
MIN_PCT = 1.0          # 보호예수·새 주식은 전체 주식의 1% 이상만 (우리 목록 종목은 새 주식이면 다)
NEW_KIND = ("국내CB행사", "해외CB행사", "국내BW행사", "해외BW행사", "주식전환", "유상증자")
D = lambda s: dt.date.fromisoformat(s)  # noqa: E731


def iso(s: str | None) -> str:
    s = re.sub(r"\D", "", s or "")[:8]
    try:
        return D(f"{s[:4]}-{s[4:6]}-{s[6:]}").isoformat()
    except ValueError:
        return ""


def num(s) -> float:
    try:
        return float(str(s).strip() or 0)
    except ValueError:
        return 0.0


def limited(f, until: float):
    """시간이 다 되면 부르지 않고 바로 실패."""
    def g(*a, **k):
        if time.time() > until:
            raise TimeoutError
        return f(*a, **k)
    return g


def split(ask, a: dt.date, b: dt.date, cap: int) -> list[dict]:
    """개수 제한에 걸리면 날짜를 반으로 나눠 다시. ask(a, b) → 빈 줄을 뺀 행들."""
    r = ask(a, b)
    if len(r) < cap or a >= b:
        return r
    m = a + (b - a) // 2
    return split(ask, a, m, cap) + split(ask, m + dt.timedelta(days=1), b, cap)


# ---------- 한투 일정 ----------
def kis_events(ksd, day: dt.date, names: dict, mine: set, old: list | None = None, end: dt.date | None = None) -> list[list]:
    """ksd: KisClient.ksd. 못 받은 종류는 지난번 것(old)을 이어 쓴다."""
    new_end = end or day + dt.timedelta(days=30)             # 새 주식은 2~3일 앞까지만 나온다
    end = end or day + dt.timedelta(days=AHEAD)
    back = day - dt.timedelta(days=60)                       # 기준일은 지났어도 청약·다시 거래 시작은 앞으로일 수 있음
    get = lambda k, a, b, cap=100, **x: split(lambda p, q: ksd(k, p, q, **x), a, b, cap)  # noqa: E731
    out: dict[tuple, list] = {}
    bad = []

    def add(d, code, kind, text, pct=0.0):
        if code in names and day.isoformat() <= d <= end.isoformat():
            out[(d, code, kind, text)] = [d, code, kind, text, round(pct, 2)]

    def part(f, *kinds):
        try:
            f()
        except Exception as e:  # noqa: BLE001  하나를 못 받아도 나머지는 저장
            bad.append(f"{kinds[0]} {getattr(e, 'msg_cd', '') or type(e).__name__}")
            for x in old or []:
                if x[2] in kinds:
                    add(*x)

    def paid():
        for x in get("paidin-capin", back, end, GB1="1") + get("paidin-capin", back, end, GB1="2"):
            r = num(x["fix_rate"])
            add(iso(x["right_dt"]), x["sht_cd"], "유상증자", f"권리락 · 1주당 {r / 100:.2f}주", r)
            add(iso(x["sub_term_ft"]), x["sht_cd"], "유상증자", "청약 시작", r)

    def bonus():
        for x in get("bonus-issue", back, end):
            r = num(x["fix_rate"])
            add(iso(x["right_dt"]), x["sht_cd"], "무상증자", f"권리락 · 1주당 {round(r / 100, 2):g}주", r)

    def stop(k, kind):
        def f():
            for x in get(k, back, end):
                t = kind(x)
                add(iso(x["td_stop_dt"]), x["sht_cd"], t, "거래정지 시작", 100)
                add(iso(x["list_dt"]), x["sht_cd"], t, "다시 거래 시작", 0)
        return f

    def listed():
        q: Counter = Counter()
        for x in get("list-info", day, new_end):
            if (x.get("issue_type") or "").strip() in NEW_KIND:
                q[(iso(x["list_dt"]), x["sht_cd"])] += num(x["issue_stk_qty"]) / max(1.0, num(x["tot_issue_stk_qty"])) * 100
        for (d, code), p in q.items():
            if p >= MIN_PCT or code in mine:
                add(d, code, "새 주식 상장", share(p), p)

    part(paid, "유상증자")
    part(bonus, "무상증자")
    part(stop("cap-dcrs", lambda x: "감자"), "감자")
    part(stop("rev-split", lambda x: "주식 병합" if num(x["inter_af_face_amt"]) > num(x["inter_bf_face_amt"]) else "주식 분할"), "주식 병합", "주식 분할")
    part(stop("merger-split", lambda x: "회사 분할" if "분할" in (x.get("merge_type") or "") else "합병"), "합병", "회사 분할")
    part(listed, "새 주식 상장")
    if bad:
        print("[calsnap] 못 받음:", ", ".join(bad))
    return sorted(out.values())


def share(p: float) -> str:
    return "아주 적음" if p < .05 else f"전체 주식의 {p:.0f}%" if p >= 10 else f"전체 주식의 {p:.1f}%"


def deposits(ksd, st: dict, day: dt.date) -> None:
    """새로 맡긴 보호예수를 더하고 끝난 것은 지운다. dep: {코드: {"시작|끝|주식수": 비율%}}"""
    a = min(D(st["dep_to"]), day) - dt.timedelta(days=5)     # 늦게 올라오는 것까지 며칠 겹쳐 받음
    for x in split(lambda p, q: ksd("mand-deposit", p, q), a, day, 20):
        s, _, e = (x.get("depo_date") or "").partition("~")
        if iso(e):
            st["dep"].setdefault(x["sht_cd"], {})[f"{iso(s)}|{iso(e)}|{num(x['stk_qty']):.0f}"] = num(x["tot_issue_qty_per_rate"]) / 100
    st["dep_to"] = day.isoformat()


def dep_events(st: dict, day: dt.date, names: dict) -> list[list]:
    t = day.isoformat()
    for code in list(st["dep"]):
        st["dep"][code] = {k: v for k, v in st["dep"][code].items() if k.split("|")[1] >= t}
        if not st["dep"][code]:
            del st["dep"][code]
    q: Counter = Counter()
    for code, z in st["dep"].items():
        for k, p in z.items():
            q[(k.split("|")[1], code)] += p
    last = (day + dt.timedelta(days=AHEAD)).isoformat()
    return [[d, code, "보호예수 끝", share(p), round(p, 2)] for (d, code), p in sorted(q.items()) if p >= MIN_PCT and code in names and d <= last]


# ---------- DART 실적 ----------
QS = (("4Q", (1, 1), (3, 31)), ("1Q", (4, 1), (5, 31)), ("2Q", (7, 1), (8, 31)), ("3Q", (10, 1), (11, 30)))


def quarter(d: dt.date) -> str | None:
    """그날 나온 실적이 몇 분기 것인지 (4분기는 다음 해 1~3월). 실적 철이 아니면 None."""
    return next((q for q, a, b in QS if a <= (d.month, d.day) <= b), None)


def is_result(nm: str) -> bool:
    return ("잠정)실적" in nm or "손익구조30%" in nm) and "자회사" not in nm and "정정" not in nm


def first_dates(rows: list[dict]) -> dict[str, dict[str, list]]:
    """공시 목록 → {코드: {"2026-4Q": [발표일, 접수번호]}} (발표한 해-분기). 분기마다 첫 공시.
    달마다 매출을 내는 곳(현대차·이마트 등)은 첫 공시가 월별 자료라 분기 실적으로 보이는 것만 고른다."""
    prov: dict[str, list] = {}
    pl: dict[str, list] = {}
    for x in rows:
        if is_result(x["nm"]):
            (prov if "잠정)실적" in x["nm"] else pl).setdefault(x["code"], []).append((x["d"], x["no"]))
    out: dict[str, dict[str, list]] = {}
    for code in prov.keys() | pl.keys():
        by: dict[str, tuple[list, list]] = {}
        for i, z in enumerate((prov.get(code, []), pl.get(code, []))):
            for d, no in sorted(set(z)):
                q = quarter(D(d))
                if q:
                    by.setdefault(f"{d[:4]}-{q}", ([], []))[i].append((d, no))
        months = {d[:7] for d, _ in prov.get(code, [])}
        nx = lambda m, i: f"{(y := int(m[:4]) * 12 + int(m[5:]) - 1 + i) // 12}-{y % 12 + 1:02d}"  # noqa: E731
        monthly = any({nx(m, 1), nx(m, 2)} <= months for m in months)                                    # 석 달 내리 냄
        for k, (a, b) in by.items():
            if monthly:
                n = Counter(d for d, _ in a)
                a = [x for x in a if n[x[0]] > 1] or next((v[1:] for v in ([x for x in a if x[0][:7] == m] for m in sorted({d[:7] for d, _ in a})) if len(v) > 1), [])
            z = sorted(a + b)
            if z:
                out.setdefault(code, {})[k] = list(z[0])
    return out


def plan_date(text: str) -> str:
    """예고 공시의 예정일, 또는 '실적 발표'가 목적인 기업설명회 날짜 (2026년 1~2월에 미리 알린 96건 중 83건이 실제 발표와 하루 안)."""
    m = re.search(r"공시예정일\s*(\d{4}-\d\d-\d\d)", text)
    if m:
        return iso(m[1])
    p = re.search(r"(?:개최목적|실시목적)(.{0,120}?) \d\. ", text)
    m = re.search(r"(?:일시 및 장소 일시|종료시간)\s*(\d{4}-\d\d-\d\d)", text)
    return iso(m[1]) if m and p and re.search(r"실적\s*(발표|공시)", p[1]) else ""


class Dart:
    B = "https://opendart.fss.or.kr/api/"

    def __init__(self, key: str):
        self.key, self.s = key, requests.Session()

    def get(self, path: str, **p) -> requests.Response:
        why = "?"
        for i in range(3):
            try:
                r = self.s.get(self.B + path, params={"crtfc_key": self.key, **p}, timeout=(10, 30))
                if r.status_code == 200:
                    return r
                why = f"http{r.status_code}"
            except requests.RequestException as e:
                why = type(e).__name__
            time.sleep(1 + i)
        raise RuntimeError(why)

    def listing(self, a: dt.date, b: dt.date) -> list[dict]:
        out = []
        for cls in "YK":
            n = 1
            while True:
                j = self.get("list.json", bgn_de=f"{a:%Y%m%d}", end_de=f"{b:%Y%m%d}", corp_cls=cls, pblntf_ty="I", page_no=n, page_count=100).json()
                if j.get("status") == "013":                  # 없음
                    break
                if j.get("status") != "000":
                    raise RuntimeError(f"status {j.get('status')}")
                out += [{"code": x["stock_code"].strip(), "nm": re.sub(r"\s+", "", x["report_nm"]), "d": iso(x["rcept_dt"]), "no": x["rcept_no"]} for x in j["list"]]
                if n >= int(j["total_page"]):
                    break
                n += 1
        return out

    def filings(self, a: dt.date, b: dt.date, **p) -> list[dict]:
        """공시 목록 그대로 (공모주용). 회사를 정하지 않으면 석 달까지만 된다."""
        out, n = [], 1
        while True:
            j = self.get("list.json", bgn_de=f"{a:%Y%m%d}", end_de=f"{b:%Y%m%d}", page_no=n, page_count=100, **p).json()
            if j.get("status") == "013":
                return out
            if j.get("status") != "000":
                raise RuntimeError(f"status {j.get('status')}")
            out += j["list"]
            if n >= int(j["total_page"]):
                return out
            n += 1

    def text(self, no: str) -> str:
        z = zipfile.ZipFile(io.BytesIO(self.get("document.xml", rcept_no=no).content))
        raw = z.read(z.namelist()[0])
        try:
            t = raw.decode("utf-8")
        except UnicodeDecodeError:
            t = raw.decode("cp949", "replace")
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<style.*?</style>", " ", t)))


def earnings(dart, st: dict, day: dt.date) -> None:
    """새 공시를 더한다. rows 는 월별로 내는 곳을 가려내려고 넉 달 치 실적 공시를 남겨 둔다."""
    a = min(D(st["dart_to"]), day) - dt.timedelta(days=3)
    got = [x for x in dart.listing(a, day) if x["code"]]
    have = {x["no"] for x in st["rows"]}
    st["rows"] += [x for x in got if is_result(x["nm"]) and x["no"] not in have]
    for code, q in first_dates(st["rows"]).items():
        st["last"].setdefault(code, {}).update(q)
    keep = (day - dt.timedelta(days=130)).isoformat()
    st["rows"] = [x for x in st["rows"] if x["d"] >= keep]
    st["plan"] = {k: v for k, v in st["plan"].items() if v[0] >= day.isoformat()}
    pre = [x for x in got if ("결산실적공시예고" in x["nm"] or "기업설명회(IR)개최" in x["nm"]) and x["no"] > st["seen"]]

    def read(x):
        try:
            return x, plan_date(dart.text(x["no"]))
        except (RuntimeError, zipfile.BadZipFile, IndexError):
            return x, ""
    with ThreadPoolExecutor(3) as ex:                        # 설명회를 먼저, 예고를 나중에: 둘 다 있으면 예고가 남는다
        for x, d in ex.map(read, sorted(pre, key=lambda x: ("예고" in x["nm"], x["no"]))):
            if d >= day.isoformat():
                st["plan"][x["code"]] = [d, x["no"]]
    st["seen"] = max([st["seen"], *(x["no"] for x in pre)])
    st["dart_to"] = day.isoformat()


# ---------- 공모주 ----------
FILE = lambda s: "증권신고서(지분증권)" in s  # noqa: E731
won = lambda s: int(re.sub(r"\D", "", s or "") or 0)  # noqa: E731


def ipo_name(s: str) -> str:
    s = re.sub(r"\(주\)|㈜|주식회사", "", s).strip()
    return re.sub(r"스팩(\d+)호$", r"\1호스팩", s.replace("기업인수목적", "스팩"))


def brokers(names: list[str]) -> str:
    z = list(dict.fromkeys(x.replace("케이비", "KB").replace("아이비케이", "IBK").replace("엔에이치", "NH").strip() for x in names))
    z = [x for x in z if x not in ("", "-")]
    return " · ".join(z[:2]) + (f" 외 {len(z) - 2}" if len(z) > 2 else "")


def top(z: list):
    return Counter(z).most_common(1)[0][0] if z else 0


def band_top(text: str, lo: int) -> int:
    """희망 공모가 범위의 위쪽. 정정 전 값도 적혀 있어서 아래쪽이 지금 값(lo)과 같은 것만."""
    return top([b for a, b in ((won(m[1]), won(m[2])) for m in re.finditer(r"([\d,]{4,})\s*원?\s*[~∼～]\s*([\d,]{4,})\s*원", text)) if a == lo < b <= lo * 3])


def fixed_price(text: str) -> int:
    return top([won(m[1]) for m in re.finditer(r"확정\s*공모\s*가(?:액|격)?[^\d~]{0,30}?([\d,]{4,})\s*원", text)])


def ipo_dart(dart, st: dict, day: dt.date) -> None:
    """앞으로 청약할 회사. st["ipo"]: {회사코드: {no 마지막 신고서, row}}. 미뤄지거나 거둬들인 것은 날마다 다시 확인해서 뺀다."""
    z, t = st.setdefault("ipo", {}), day.isoformat()
    a = min(D(st["ipo_to"]), day) - dt.timedelta(days=3) if st.get("ipo_to") else day - dt.timedelta(days=88)
    a = max(a, day - dt.timedelta(days=88))                  # 회사를 안 정하면 석 달까지만
    todo = {x["corp_code"] for x in dart.filings(a, day, pblntf_detail_ty="C001") if FILE(x["report_nm"].replace(" ", "")) and x["corp_cls"] in "EN"} | set(z)

    def one(c):
        L = sorted((x["rcept_no"], x["report_nm"].replace(" ", "")) for x in dart.filings(day - dt.timedelta(days=300), day, corp_code=c, pblntf_ty="C"))
        L = [x for x in L if FILE(x[1]) or "철회" in x[1]]
        if not L or "철회" in L[-1][1]:
            return c, None
        if z.get(c, {}).get("no") == L[-1][0]:
            return c, z[c]
        g = {x["title"]: x["list"] for x in dart.get("estkRs.json", corp_code=c, bgn_de=f"{day - dt.timedelta(days=300):%Y%m%d}", end_de=f"{day:%Y%m%d}").json().get("group", [])}
        rows = [(x["rcept_no"], [f"{y}-{int(m):02d}-{int(d):02d}" for y, m, d in re.findall(r"(\d{4})\D+(\d+)\D+(\d+)", x.get("sbd") or "")], x["corp_name"]) for x in g.get("일반사항", [])]
        rows = [x for x in rows if x[1]]
        if not rows:
            return c, None
        no, ds, name = max(rows)
        if ds[-1] < t:
            return c, None
        pr = [won(x["slprc"]) for x in g.get("증권의종류", []) if x["rcept_no"] == no and "일반공모" in x["slmthn"] and "주주" not in x["slmthn"]]
        if not pr:
            return c, None
        lo, hi, fix = pr[-1], 0, int("스팩" in ipo_name(name))
        done = [n for n, s in L if "발행조건확정" in s and n > no]
        if done and (p := fixed_price(dart.text(done[-1]))):
            lo, fix = p, 1
        if not fix:
            hi = band_top(dart.text(no), lo)
        who = brokers([x["actnmn"] for x in g.get("인수인정보", []) if x["rcept_no"] == no])
        return c, {"no": L[-1][0], "row": [ds[0], ds[-1], ipo_name(name), "", lo, hi, fix, who, "", L[-1][0]]}

    def safe(c):
        try:
            return one(c)
        except (RuntimeError, TimeoutError, zipfile.BadZipFile, IndexError, KeyError, ValueError) as e:
            bad.append(type(e).__name__)
            return c, z.get(c)
    bad: list = []
    with ThreadPoolExecutor(3) as ex:
        got = dict(ex.map(safe, sorted(todo)))
    st["ipo"] = {c: v for c, v in got.items() if v and v["row"][1] >= t}
    if bad:                                                  # 못 읽은 회사가 있으면 다음에 같은 날부터 다시
        print(f"[calsnap] 공모주 신고서 못 읽음 {len(bad)} {dict(Counter(bad))}")
    else:
        st["ipo_to"] = t


def ipo_kis(ksd, day: dt.date) -> list[list]:
    """한투에 올라온 공모주 (지난 여섯 달 + 청약이 닥친 것). 공모가는 정해진 값."""
    m = day.year * 12 + day.month - 1 - BACK
    out = {}
    for x in split(lambda p, q: ksd("pub-offer", p, q), dt.date(m // 12, m % 12 + 1, 1), day + dt.timedelta(days=30), 40):
        a, _, b = (x.get("subscr_dt") or "").partition("~")
        if iso(a) and num(x["fix_subscr_pri"]):
            out[x["sht_cd"]] = [iso(a), iso(b) or iso(a), ipo_name(x["isin_name"]), x["sht_cd"], int(num(x["fix_subscr_pri"])), 0, 1, brokers(x["lead_mgr"].split("/")), iso(x["list_dt"]), ""]
    return list(out.values())


def ipo_all(kis: list[list], st: dict, day: dt.date) -> list[list]:
    """한투에 있으면 한투 것, 없으면 신고서. 청약일이 지났는데 한투에 없는 회사는 미룬 것이라 뺀다."""
    key = lambda s: re.sub(r"\s", "", s)  # noqa: E731
    have = {key(x[2]) for x in kis}
    return sorted(kis + [v["row"] for v in st.get("ipo", {}).values() if v["row"][1] >= day.isoformat() and key(v["row"][2]) not in have])


def workday(d: dt.date, hol: set) -> dt.date:
    """쉬는 날이면 가까운 거래일 (토요일은 금요일, 일요일·휴장은 뒤로)."""
    if d.weekday() == 5 and (d - dt.timedelta(days=1)).isoformat() not in hol:
        return d - dt.timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in hol:
        d += dt.timedelta(days=1)
    return d


def expect(last: dict, plan: list | None, day: dt.date, hol: set) -> tuple[list | None, list | None]:
    """한 종목의 (다음 실적 [날짜, 상태, 지난 발표일], 최근 나온 실적 [날짜, 접수번호])."""
    t = day.isoformat()
    z = sorted(last.values())
    done = z[-1] if z and (day - D(z[-1][0])).days <= 14 else None
    if plan and plan[0] >= t and f"{plan[0][:4]}-{quarter(D(plan[0]))}" not in last:
        return [plan[0], 1, ""], done
    y = day.year
    for yy, (q, (m1, d1), (m2, d2)) in ((yy, x) for yy in (y, y + 1) for x in QS):
        if dt.date(yy, m2, d2) < day or f"{yy}-{q}" in last:
            continue
        p = last.get(f"{yy - 1}-{q}")
        if not p:
            if dt.date(yy, m1, d1) > day + dt.timedelta(days=AHEAD):
                return None, done
            continue
        b = D(p[0])
        e = workday(dt.date(yy, b.month, min(b.day, 28) if b.month == 2 else b.day), hol)
        if e < day:
            return [e.isoformat(), 2, p[0]], done
        return ([e.isoformat(), 0, p[0]] if (e - day).days <= AHEAD else None), done
    return None, done


def holidays(ask, st: dict, day: dt.date) -> list[str]:
    """평일 휴장일. 한 번에 24일쯤만 오므로 받은 데까지(hol_to) 적어 두고 모자란 뒤쪽만 더 받는다."""
    end, rows = (day + dt.timedelta(days=AHEAD)).isoformat(), ask(day)
    got = {r["date"]: r["open"] for r in rows}
    to = max([st.get("hol_to", ""), *got])
    for _ in range(6):
        if to >= end:
            break
        more = {r["date"]: r["open"] for r in ask(D(to) + dt.timedelta(days=1))}
        if not more or max(more) <= to:
            break
        got.update(more)
        to = max(more)
    keep = {h for h in st.get("hol", []) if h >= day.isoformat() and h not in got}
    st["hol"], st["hol_to"] = sorted(keep | {d for d, o in got.items() if not o and D(d).weekday() < 5}), to
    return st["hol"]


# ---------- 저장 ----------
def load(p: Path, default=None):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def past(st: dict, day: dt.date, names: dict, was: dict, old: dict, hol: list) -> dict:
    """지난 여섯 달 달력. 지난번 앞으로의 일정(old) 가운데 날짜가 지난 것을 옮겨 담고, 실적은 실제로 나온 날."""
    m = day.year * 12 + day.month - 1 - BACK
    a, t = f"{m // 12}-{m % 12 + 1:02d}-01", day.isoformat()
    ev = {tuple(e[:4]): e for e in was.get("ev", []) + old.get("ev", []) if a <= e[0] < t}
    rel = sorted([d, code, no] for code, q in st["last"].items() for d, no in q.values() if a <= d <= t)
    n = {**was.get("n", {}), **old.get("n", {}), **names}
    keep = {e[1] for e in ev.values()} | {r[1] for r in rel}
    return {"from": a, "hol": sorted(h for h in {*was.get("hol", []), *old.get("hol", []), *hol} if a <= h < t),
            "n": {k: n[k] for k in sorted(keep) if k in n}, "ev": sorted(ev.values()), "rel": rel}


def ours(rep: dict) -> set:
    return {x["code"] for k in ("picks", "watch", "wide", "past") for x in rep.get(k) or []}


def run(out: Path, day: str, c, dart) -> str:
    t = D(day)
    names = {k: v[0] for k, v in ((load(out / "snap" / f"{day}.json") or {}).get("c") or {}).items()}
    if not names:
        raise RuntimeError("종목 이름 없음")
    d = out / "cal"
    st = load(d / "state.json") or load(SEED)
    if "ipo_to" not in st:                                   # 공모주를 넣기 전부터 쌓던 자료면 출발점만 가져옴
        st.update({k: v for k, v in load(SEED).items() if k.startswith("ipo")})
    old = load(d / "latest.json", {})
    mine = ours(load(out / "reports" / f"{day}.json", {}))
    note = []
    until = time.time() + LIMIT
    ksd = limited(c.ksd, until)
    try:
        hol = holidays(limited(c.holidays, until), st, t)
    except Exception as e:  # noqa: BLE001
        note.append(f"휴장일 {type(e).__name__}")
        hol = st.get("hol", [])
    ev = kis_events(ksd, t, names, mine, old.get("ev"))
    try:
        deposits(ksd, st, t)
    except Exception as e:  # noqa: BLE001
        note.append(f"보호예수 {type(e).__name__}")
    if dart:
        dart.listing = limited(dart.listing, until)
        try:
            earnings(dart, st, t)
        except Exception as e:  # noqa: BLE001
            note.append(f"DART {type(e).__name__} {e if isinstance(e, RuntimeError) else ''}")
    else:
        note.append("DART 키 없음")
    try:
        offer = ipo_kis(ksd, t)
    except Exception as e:  # noqa: BLE001
        note.append(f"공모주(한투) {type(e).__name__}")
        offer = [x for x in old.get("ipo", []) if x[3]]
    if dart:
        try:
            dart.get = limited(dart.get, time.time() + 60)
            ipo_dart(dart, st, t)
        except Exception as e:  # noqa: BLE001
            note.append(f"공모주(DART) {type(e).__name__}")
    offer = ipo_all(offer, st, t)
    m = t.year * 12 + t.month - 1 - BACK
    try:
        mac = macro(dt.date(m // 12, m % 12 + 1, 1), t + dt.timedelta(100), hol)
    except Exception as e:  # noqa: BLE001
        note.append(f"매크로 {type(e).__name__}")
        mac = old.get("mac", [])
    try:
        us = us_earn(dt.date(m // 12, m % 12 + 1, 1), t + dt.timedelta(100), old.get("us", []))
    except Exception as e:  # noqa: BLE001
        note.append(f"미국 실적 {type(e).__name__}")
        us = old.get("us", [])
    ev = sorted(ev + dep_events(st, t, names))
    earn, done = {}, {}
    for code in names:
        a, b = expect(st["last"].get(code, {}), st["plan"].get(code), t, set(hol))
        if a:
            earn[code] = a
        if b:
            done[code] = b
    d.mkdir(parents=True, exist_ok=True)
    J = lambda p, x: p.write_text(json.dumps(x, ensure_ascii=False, separators=(",", ":")))  # noqa: E731
    J(d / "state.json", st)
    J(d / "past.json", past(st, t, names, load(d / "past.json", {}), old, hol))
    J(d / "latest.json", {"date": day, "hol": hol, "n": {x: names[x] for x in sorted({e[1] for e in ev} | earn.keys() | done.keys())}, "ev": ev, "earn": earn, "done": done, "ipo": offer, "mac": mac, "us": us})
    return (f"[calsnap] {day} 일정 {len(ev)}건 {dict(Counter(e[2] for e in ev))} · 실적 확정 {sum(v[1] == 1 for v in earn.values())} 예상 {sum(v[1] == 0 for v in earn.values())}"
            f" 최근 발표 {len(done)} · 공모주 {len(offer)} (앞으로 {sum(x[1] >= day for x in offer)}) · 매크로 {len(mac)} · 미국 실적 {len(us)} · 우리 종목 일정 {sum(e[1] in mine for e in ev)} · 조회 {getattr(c, 'calls', '-')}" + (" · 못 받음: " + ", ".join(note) if note else ""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--force", action="store_true", help="오늘 스캔이 없어도 마지막 스캔 날짜로")
    a = ap.parse_args(argv)
    out = Path(a.out)
    from screener.day import label
    day = (load(out / "dates.json") or [None])[0]
    if not day or (day != label() and not a.force):
        print(f"[calsnap] 오늘 스캔 없음 (최신 {day}) → 건너뜀")
        return 0
    try:
        c = KisClient()
    except KisError as e:
        print(f"[calsnap] 키 없음 → 건너뜀 ({e.msg_cd})")
        return 0
    key = os.environ.get("DART_API_KEY", "").strip()
    t0 = time.time()
    print(run(out, day, c, Dart(key) if key else None), f"· {time.time() - t0:.0f}초")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
