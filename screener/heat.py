"""업종 탭이 쓰는 파일: 히트맵(업종·시총·시장) · 테마 · ETF. 보여 주기만 하고 픽·관심·흐름과 무관하다.

  snap/map.json     {g: [업종], c: {코드: [업종 번호(-1 없음), 시총 억, 0 코스피 | 1 코스닥]}}
  snap/themes.json  {t: [[이름, [코드…]]]}  네이버 테마 + 네이버에 없는 한투 테마(KIS_THEMES). 우리 범위 종목이 10개 이상인 것만, 캐시 7일.
  etf/날짜.json      {date, flow(순유입 기준일), k: [칸 이름], e: [[칸…]]}  거래대금 10억 이상, 레버리지·인버스·채권·금리형·커버드콜 제외.
    ok 1 = 종가 > 50일선 이고 20일선 > 50일선 (0 아님, null 60봉 미만). rep = 비슷한 ETF 중 대표의 코드 (오르는 것끼리), all = 전체에서의 대표 (같은 지수거나 담긴 상위 종목 비중이 절반 이상 겹치면
    한 묶음, 거래대금 큰 것이 대표). 담긴 종목·순유입은 네이버 값이고 순유입은 하루 늦다. 수익을 시험한 기준이 아니라 추려 보는 용도.
ETF 시세는 네이버의 '지금' 값이라 그날 저녁에만 저장한다 (지난 날짜로 다시 돌리면 건너뜀).
"""
from __future__ import annotations

import io
import json
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

import pandas as pd

from . import data, groups as G

THEMES = "https://m.stock.naver.com/api/stocks/theme"
KIS = "https://new.real.download.dws.co.kr/common/master/theme_code.mst.zip"     # 한투 공개 파일 (로그인·토큰 없음)
KIS_THEMES = ("유리기판", "광통신", "3D낸드", "LNG", "바이오시밀러", "반도체재료", "탈모")   # 나머지는 네이버와 겹치거나 오래된 테마
ETF = "https://finance.naver.com/api/sise/etfItemList.nhn"
ETF_KIND = {2: "kr", 4: "us"}      # 1 국내 지수(거의 다 코스피200), 3 레버리지·인버스, 5 원자재, 6 채권, 7 기타는 뺌
ETF_BAD = re.compile("레버리지|인버스|2X|채권|금리|머니마켓|혼합|국채|회사채|단기채|미국채|커버드콜")
ETF_MIN = 1000                               # 거래대금 백만원 = 10억
TIME_P = ("M1", "M3", "M6", "Y1", "Y3")       # 네이버 기간 수익률. Y3 는 연평균
BM_NAME = {"069500": "코스피200", "277630": "코스피", "229200": "코스닥150", "495850": "밸류업지수", "360750": "S&P500", "133690": "나스닥100", "371160": "항셍테크"}   # 비교할 지수 ETF
TIME_BM = {"426030": "133690", "456600": "133690", "385720": "277630", "0162Y0": "229200", "495060": "495850", "0043Y0": "371160"}      # 나머지는 해외 S&P500, 국내 코스피200
MOVE = .05                                   # 주식 수가 이만큼 바뀌면 늘림·줄임
SAME = .5                                    # 담긴 종목이 이만큼 겹치면 비슷한 ETF
ETF_K = ("code", "name", "kind", "close", "chg", "value", "mcap", "r1w", "r1m", "r3m", "ok", "rep", "all", "in1d", "in1w", "in1m", "hold", "line")
MIN_N = 10                                   # 적은 테마는 한 종목이 평균을 끌고 감
DAYS = 7


def sector_map(live, meta: dict, groups: dict) -> dict:
    names = sorted({groups[c] for c in live if groups.get(c)})
    ix = {n: i for i, n in enumerate(names)}
    out = {}
    for c in live:
        m = meta.get(c) or {}
        cap = m.get("mcap_eok")
        out[c] = [ix.get(groups.get(c), -1), round(float(cap)) if cap is not None and cap == cap else None, int(m.get("market") == "KOSDAQ")]
    return {"g": names, "c": out}


def parse_kis(lines: list[str]) -> dict[str, list[str]]:
    """한 줄 = 번호 3자리 + 이름 + 종목코드 10자리."""
    t: dict[str, list[str]] = {}
    for x in lines:
        t.setdefault(x[3:-10].strip(), []).append(x[-10:].strip())
    return t


def fetch_themes() -> dict[str, list[str]]:
    L, page = [], 1
    while True:
        g = G._get(THEMES, {"page": page, "pageSize": 100}).get("groups") or []
        L += g
        if len(g) < 100:
            break
        page += 1

    def one(x):
        s, p = [], 1
        while True:
            q = G._get(f"{THEMES}/{x['no']}", {"page": p, "pageSize": 100}).get("stocks") or []
            s += [k["itemCode"] for k in q]
            if len(q) < 100:
                return x["name"], s
            p += 1
    with ThreadPoolExecutor(4) as ex:
        t = dict(ex.map(one, L))
    if len(t) < 100:
        raise ValueError(f"네이버 테마 {len(t)}개뿐")
    try:                                     # 보조라 실패해도 네이버 것만으로
        r = requests.get(KIS, headers=G.H, timeout=20)
        r.raise_for_status()
        z = zipfile.ZipFile(io.BytesIO(r.content))
        k = parse_kis(z.read(z.namelist()[0]).decode("cp949", "replace").splitlines())
        t |= {n: k[n] for n in KIS_THEMES if n in k and n not in t}
    except Exception as e:  # noqa: BLE001
        print(f"[heat] 한투 테마 건너뜀: {e!r}")
    return t


def load_themes(path: Path, days: float = DAYS) -> dict[str, list[str]]:
    if path.exists() and time.time() - path.stat().st_mtime < days * 86400:
        return json.loads(path.read_text())
    try:
        t = fetch_themes()
        path.write_text(json.dumps(t, ensure_ascii=False))
        return t
    except Exception as e:  # noqa: BLE001
        if path.exists():
            print(f"[heat] 테마 새로 못 받아 예전 것 사용: {e!r}")
            return json.loads(path.read_text())
        raise


def themes(t: dict[str, list[str]], live) -> dict:
    L = [[n, [c for c in dict.fromkeys(v) if c in live]] for n, v in t.items()]
    return {"t": [x for x in L if len(x[1]) >= MIN_N]}


def pick_etf(items: list[dict]) -> list[dict]:
    return [x for x in items if ETF_KIND.get(x.get("etfTabCode")) and not ETF_BAD.search(x["itemname"])
            and (x.get("amonut") or 0) >= ETF_MIN and x.get("changeRate") is not None]


def won(s) -> float | None:
    """'-4,020억', '2조 9,410억' → 억."""
    m = re.fullmatch(r"\s*([+-]?)(?:([\d,.]+)조)?\s*(?:([\d,.]+)억)?\s*", s or "")
    if not m or not (m[2] or m[3]):
        return None
    n = [float(x.replace(",", "")) if x else 0. for x in m.groups()[1:]]
    return round((n[0] * 1e4 + n[1]) * (-1 if m[1] == "-" else 1), 1)


def num(s) -> float | None:
    try:
        return float(str(s).replace(",", "").rstrip("%"))
    except ValueError:
        return None


def holdings(a: dict) -> list:
    """[[코드, 이름, 비중 %, 주식 수]] 네이버가 주는 10개. 해외 종목은 비중이 없어 None (순서도 비중순이 아님)."""
    return [[x.get("itemCode") or "", x["itemName"], num(x.get("etfWeight")) or None, num(x.get("stockCount"))]
            for x in a.get("etfTop10MajorConstituentAssets") or [] if x.get("itemName")]


def trend(d, date: str) -> dict:
    """일봉 → 수익률 %, 추세, 작은 차트(60일을 30점으로). 그날 봉이 없으면 빈 값."""
    if d is None or not len(d) or str(d.index[-1])[:10] != date:
        return {}
    c = d["close"].astype(float)
    ret = lambda n: round((c.iloc[-1] / c.iloc[-n - 1] - 1) * 100, 1) if len(c) > n else None  # noqa: E731
    ok = None
    if len(c) >= 60:
        a, b = c.iloc[-20:].mean(), c.iloc[-50:].mean()
        ok = int(c.iloc[-1] > b and a > b)
    return {"r1w": ret(5), "r1m": ret(21), "r3m": ret(63), "ok": ok, "line": [round(x) for x in c.iloc[-60:].iloc[::-2].iloc[::-1]]}


def overlap(a: list, b: list) -> float:
    """담긴 종목이 겹치는 비중 (둘 중 상위 비중 합이 작은 쪽 기준)."""
    x, y = ({h[0] or h[1]: h[2] for h in q if h[2]} for q in (a, b))
    s = min(sum(x.values()), sum(y.values()))
    return sum(min(v, y[k]) for k, v in x.items() if k in y) / s if s else 0.


def base(a: dict, name: str) -> str:
    """따라가는 지수 이름을 맞춰 적기 (S&P 500 = S&P 500 Total Return Index). 액티브는 지수와 다르게 담으므로 빈 값."""
    if "액티브" in name:
        return ""
    return re.sub(r"TOTALRETURN|PRICERETURN|INDEX|시장가격|지수|\(\w*\)|[\s\-]", "", (a.get("etfBaseIndex") or "").upper().replace(" ", ""))


def group(rows: list[dict], key: str) -> None:
    """같은 갈래에서 지수가 같거나 담긴 종목이 많이 겹치는 ETF 를 묶어 key 칸에 대표(거래대금 큰 것) 코드를 채움."""
    reps: list[dict] = []
    for x in sorted(rows, key=lambda x: -x["value"]):
        g = next((g for g in reps if g["kind"] == x["kind"] and (x["base"] and x["base"] == g["base"] or overlap(g["hold"], x["hold"]) >= SAME)), None)
        x[key] = (g or x)["code"]
        if g is None:
            reps.append(x)


def etf(items: list[dict], date: str, info: dict, bars: dict) -> dict:
    rows, days = [], []
    for x in pick_etf(items):
        c, a = x["itemcode"], info.get(x["itemcode"]) or {}
        n = a.get("cumulativeNetInflowList") or {}
        days += [n["referenceDate"]] if n.get("referenceDate") else []
        rows.append(dict.fromkeys(ETF_K) | {"code": c, "name": x["itemname"], "kind": ETF_KIND[x["etfTabCode"]], "close": x["nowVal"], "chg": x["changeRate"],
                    "value": round(x["amonut"] / 100, 1), "mcap": x.get("marketSum"), "hold": holdings(a), "base": base(a, x["itemname"]), "line": []}
                    | {f"in{k}": won(n.get(f"cumulativeNetInflow{k}")) for k in ("1d", "1w", "1m")} | trend(bars.get(c), date))
    group([x for x in rows if x["ok"]], "rep")
    group(rows, "all")
    return {"date": date, "flow": max(days).replace(".", "-") if days else None, "k": list(ETF_K), "e": [[r[k] for k in ETF_K] for r in rows]}


def pick_time(items: list[dict]) -> list[dict]:
    """타임폴리오 ETF. 거래대금 기준 없이 전부 (채권혼합만 뺌)."""
    return [x for x in items if x["itemname"].startswith("TIME ") and not ETF_BAD.search(x["itemname"])]


def bench(x: dict) -> str:
    return TIME_BM.get(x["itemcode"]) or ("360750" if x["etfTabCode"] == 4 else "069500")


def changes(prev: list, now: list) -> list:
    """담긴 10개의 변화 [[종목, 들어옴|빠짐|늘림|줄임, 주식 수 %]]. 비중은 주가만 움직여도 바뀌므로 주식 수로 본다."""
    a, b = ({h[0] or h[1]: h for h in q} for q in (prev, now))
    if not a or not b:
        return []
    r = {k: b[k][3] / a[k][3] for k in a if k in b and a[k][3] and b[k][3]}
    m = sorted(r.values())[len(r) // 2] if len(r) >= 3 else 1.      # 모두 같은 비율로 바뀐 것은 단위가 바뀐 것
    out = [[h[1], "들어옴", None] for k, h in b.items() if k not in a] + [[h[1], "빠짐", None] for k, h in a.items() if k not in b]
    return out + [[b[k][1], "늘림" if v > m else "줄임", round((v / m - 1) * 100)] for k, v in r.items() if abs(v / m - 1) >= MOVE]


def timefolio(items: list[dict], date: str, info: dict, bars: dict, prev: dict | None) -> dict:
    """{day(수익률 기준일), e: [{…}], log: [[날짜, 코드, 종목, 변화, %]]} log 는 최근 한 달. prev = 바로 앞 저장분."""
    ret = lambda c: {x["periodTypeCode"]: x["value"] for x in (info.get(c) or {}).get("returnPerformanceList") or [] if x["periodTypeCode"] in TIME_P}  # noqa: E731
    rows, log, old = [], [], {x["code"]: x["hold"] for x in (prev or {}).get("e", [])}
    for x in pick_time(items):
        c, a, b = x["itemcode"], info.get(x["itemcode"]) or {}, bench(x)
        n, h = a.get("cumulativeNetInflowList") or {}, holdings(a) or old.get(x["itemcode"], [])   # 못 받은 날은 앞의 것을 이어 둠
        rows.append({"code": c, "name": x["itemname"], "close": x["nowVal"], "chg": x["changeRate"], "value": round(x["amonut"] / 100, 1), "mcap": x.get("marketSum"),
                     "hold": h, "line": [], "ret": ret(c), "bm": BM_NAME[b], "bret": ret(b)}
                    | {f"in{k}": won(n.get(f"cumulativeNetInflow{k}")) for k in ("1d", "1w", "1m")} | trend(bars.get(c), date))
        log += [[date, c, *v] for v in changes(old.get(c, []), h)]
    lo = str(pd.Timestamp(date) - pd.Timedelta(days=31))[:10]
    day = max(((info.get(x["code"]) or {}).get("returnPerformanceReferenceDate") or "" for x in rows), default="").replace(".", "-")
    return {"day": day or None, "e": rows, "log": log + [x for x in (prev or {}).get("log", []) if x[0] >= lo]}


def prev_time(d: Path, date: str) -> dict | None:
    for p in sorted(d.glob("20*.json"), reverse=True):
        if p.stem < date and (t := json.loads(p.read_text()).get("t")):
            return t
    return None


def etf_detail(codes: list[str]) -> tuple[dict, dict]:
    """담긴 종목·순유입과 일봉 (네이버). 한 종목이 실패하면 그 칸만 비움."""
    def one(c):
        a = d = None
        try:
            a = G._get(f"https://m.stock.naver.com/api/stock/{c}/etfAnalysis", {})
        except Exception:  # noqa: BLE001
            pass
        try:
            d = data._ohlcv_naver(c, 80)
        except Exception:  # noqa: BLE001
            pass
        return c, a, d
    with ThreadPoolExecutor(4) as ex:
        L = list(ex.map(one, codes))
    bad = sum(a is None or d is None for _, a, d in L)
    if bad > len(L) * .3:
        raise ValueError(f"ETF 자료 {len(L)}개 중 {bad}개 실패")
    return {c: a for c, a, _ in L if a}, {c: d for c, _, d in L if d is not None}


def fetch_etf() -> list[dict]:
    r = requests.get(ETF, headers=G.H, timeout=20)
    r.raise_for_status()
    r.encoding = "euc-kr"
    return r.json()["result"]["etfItemList"]


def etf_raw() -> tuple[list, list, dict, dict]:
    """ETF 에 필요한 네이버 자료를 한 번에: (전체 목록, 타임폴리오, 담긴 종목, 일봉). 스캔이 먼저 시작해 두고 나중에 쓴다."""
    items = fetch_etf()
    codes = [x["itemcode"] for x in pick_etf(items)]
    if not codes:
        raise ValueError("빈 목록")
    tm = pick_time(items)
    return items, tm, *etf_detail(list(dict.fromkeys(codes + [x["itemcode"] for x in tm] + [bench(x) for x in tm])))


def _save(p: Path, x: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, ensure_ascii=False, separators=(",", ":")))


def run(out: Path, cache: Path, date: str, live, meta: dict, groups: dict, today: str, raw=None) -> None:
    """셋 중 하나가 실패해도 나머지는 저장."""
    def step(name, fn):
        try:
            print(f"[heat] {name} {fn()}")
        except Exception as e:  # noqa: BLE001
            print(f"[heat] {name} 건너뜀: {e!r}")

    def a():
        m = sector_map(live, meta, groups)
        if not m["g"]:
            raise ValueError("업종 분류 없음")
        _save(out / "snap" / "map.json", m)
        return len(m["c"])

    def b():
        t = themes(load_themes(cache / "theme_map.json"), live)
        _save(out / "snap" / "themes.json", t)
        return len(t["t"])

    def c():
        if today != date:
            return "건너뜀 (지난 날짜)"
        items, _, info, bars = (raw or etf_raw)()
        e = etf(items, date, info, bars)
        try:
            e["t"] = timefolio(items, date, info, bars, prev_time(out / "etf", date))
        except Exception as x:  # noqa: BLE001
            print(f"[heat] 타임폴리오 건너뜀: {x!r}")
        _save(out / "etf" / f"{date}.json", e)
        return f"{len(e['e'])}개 · 추세 {sum(bool(x[ETF_K.index('ok')]) for x in e['e'])} · 타임폴리오 {len(e.get('t', {}).get('e', []))}"
    step("업종", a); step("테마", b); step("ETF", c)
