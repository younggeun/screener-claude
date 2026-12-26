"""업종 탭이 쓰는 파일: 히트맵(업종·시총·시장) · 테마 · ETF. 보여 주기만 하고 픽·관심·흐름과 무관하다.

  snap/map.json     {g: [업종], c: {코드: [업종 번호(-1 없음), 시총 억, 0 코스피 | 1 코스닥]}}
  snap/themes.json  {t: [[이름, [코드…]]]}  네이버 테마 + 네이버에 없는 한투 테마(KIS_THEMES). 우리 범위 종목이 10개 이상인 것만, 캐시 7일.
  etf/날짜.json      {date, e: [[코드, 이름, kr|us|idx, 종가, 등락 %, 거래대금 억, 3개월 %]]}  거래대금 10억 이상, 레버리지·인버스·채권·금리형 제외.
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

from . import groups as G

THEMES = "https://m.stock.naver.com/api/stocks/theme"
KIS = "https://new.real.download.dws.co.kr/common/master/theme_code.mst.zip"     # 한투 공개 파일 (로그인·토큰 없음)
KIS_THEMES = ("유리기판", "광통신", "3D낸드", "LNG", "바이오시밀러", "반도체재료", "탈모")   # 나머지는 네이버와 겹치거나 오래된 테마
ETF = "https://finance.naver.com/api/sise/etfItemList.nhn"
ETF_KIND = {1: "idx", 2: "kr", 4: "us"}      # 3 레버리지·인버스, 5 원자재, 6 채권, 7 기타는 뺌
ETF_BAD = re.compile("레버리지|인버스|2X|채권|금리|머니마켓|혼합|국채|회사채|단기채|미국채")
ETF_MIN = 1000                               # 거래대금 백만원 = 10억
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


def load_themes(path: Path) -> dict[str, list[str]]:
    if path.exists() and time.time() - path.stat().st_mtime < DAYS * 86400:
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


def etf(items: list[dict], date: str) -> dict:
    out = []
    for x in items:
        kind, r3 = ETF_KIND.get(x.get("etfTabCode")), x.get("threeMonthEarnRate")
        if not kind or ETF_BAD.search(x["itemname"]) or (x.get("amonut") or 0) < ETF_MIN or x.get("changeRate") is None:
            continue
        out.append([x["itemcode"], x["itemname"], kind, x["nowVal"], x["changeRate"], round(x["amonut"] / 100, 1), None if r3 is None else round(r3, 1)])
    return {"date": date, "e": out}


def fetch_etf() -> list[dict]:
    r = requests.get(ETF, headers=G.H, timeout=20)
    r.raise_for_status()
    r.encoding = "euc-kr"
    return r.json()["result"]["etfItemList"]


def _save(p: Path, x: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, ensure_ascii=False, separators=(",", ":")))


def run(out: Path, cache: Path, date: str, live, meta: dict, groups: dict, today: str) -> None:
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
        e = etf(fetch_etf(), date)
        if not e["e"]:
            raise ValueError("빈 목록")
        _save(out / "etf" / f"{date}.json", e)
        return len(e["e"])
    step("업종", a); step("테마", b); step("ETF", c)
