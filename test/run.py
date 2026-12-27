"""DART 공시로 실적 발표일을 알 수 있는지: 예고 공시·잠정실적 공시가 얼마나, 언제 나오나. 키는 어디에도 찍지 않는다."""
import collections
import io
import json
import os
import re
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import requests

KEY = os.environ["DART_API_KEY"].strip()
B = "https://opendart.fss.or.kr/api/"
S = requests.Session()
O = Path("test/out/dart")
O.mkdir(parents=True, exist_ok=True)
T0 = time.time()
CALLS = [0]


def get(path, **p):
    for i in range(4):
        try:
            CALLS[0] += 1
            r = S.get(B + path, params={"crtfc_key": KEY, **p}, timeout=(10, 30))
            if r.status_code == 200:
                return r
        except requests.RequestException as e:
            print("  다시", path, type(e).__name__)       # 주소에 키가 있어 종류만
        time.sleep(1 + i)
    raise SystemExit(f"DART 실패: {path}")


def listing(a, b, cls):
    out, n = [], 1
    while True:
        j = get("list.json", bgn_de=a, end_de=b, corp_cls=cls, pblntf_ty="I", page_no=n, page_count=100).json()
        if j.get("status") != "000":
            if j.get("status") != "013":
                print("  상태", j.get("status"), j.get("message"))
            return out
        out += j["list"]
        if n >= int(j["total_page"]):
            return out
        n += 1


def weeks(a, b):
    while a <= b:
        yield a.strftime("%Y%m%d"), min(b, a + timedelta(days=6)).strftime("%Y%m%d")
        a += timedelta(days=7)


jobs = [(x, y, c) for s, e in ((date(2025, 12, 15), date(2026, 3, 31)), (date(2026, 10, 1), date(2026, 12, 27))) for x, y in weeks(s, e) for c in "YK"]
with ThreadPoolExecutor(4) as ex:
    rows = [r for z in ex.map(lambda q: listing(*q), jobs) for r in z]
print("## 거래소 공시", len(rows), "조회", CALLS[0], "초", round(time.time() - T0))
name = lambda r: re.sub(r"\s+", " ", r["report_nm"]).strip()  # noqa: E731
cnt = collections.Counter(re.sub(r"\[.*?\]", "", name(r)) for r in rows)
print("## 이름에 실적·예고·설명회·손익", [x for x in cnt.most_common() if re.search("실적|예고|설명회|손익|매출액", x[0])][:40])
keep = [{k: r[k] for k in ("stock_code", "corp_name", "rcept_no", "rcept_dt")} | {"nm": name(r)} for r in rows if re.search("실적|예고|설명회|손익구조", r["report_nm"])]
(O / "list.json").write_text(json.dumps(keep, ensure_ascii=False, indent=0))


def doc(r):
    try:
        z = zipfile.ZipFile(io.BytesIO(get("document.xml", rcept_no=r["rcept_no"]).content))
        raw = z.read(z.namelist()[0])
        for enc in ("utf-8", "cp949"):
            try:
                t = raw.decode(enc)
                break
            except UnicodeDecodeError:
                t = raw.decode("utf-8", "replace")
        t = re.sub(r"(?is)<(style|script).*?</\1>", " ", t)
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t).replace("&nbsp;", " ")).strip()[:1500]
    except (zipfile.BadZipFile, IndexError) as e:
        return f"실패 {type(e).__name__}"


pre = [r for r in keep if "예고" in r["nm"] and "실적" in r["nm"]]
ir = [r for r in keep if "설명회" in r["nm"]]
pick = pre[:: max(1, len(pre) // 150)][:150] + ir[:: max(1, len(ir) // 60)][:60]
with ThreadPoolExecutor(4) as ex:
    docs = dict(zip([r["rcept_no"] for r in pick], ex.map(doc, pick)))
(O / "docs.json").write_text(json.dumps(docs, ensure_ascii=False, indent=0))
print("## 예고", len(pre), "설명회", len(ir), "본문", len(docs), "실패", sum(v.startswith("실패") for v in docs.values()))
for r in pick[:3] + pick[-3:]:
    print("  ", r["corp_name"], r["rcept_dt"], r["nm"], "|", docs[r["rcept_no"]][:600])
print("## 조회", CALLS[0], "초", round(time.time() - T0))
