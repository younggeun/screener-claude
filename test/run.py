"""DART 증권신고서(지분증권)로 앞으로의 공모주 청약일을 알 수 있나. 한투 지난 기록과 맞춰 본다. 조회만. 키가 주소에 있어 예외는 종류만 찍는다."""
import datetime as dt, json, os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from kis.calsnap import Dart
D = Dart(os.environ["DART_API_KEY"].strip()); T = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date(); d = lambda n: f"{T + dt.timedelta(days=n):%Y%m%d}"
rows = []
for a, b in ((-250, -170), (-169, -85), (-84, 0)):
    n = 1
    while True:
        try: j = D.get("list.json", bgn_de=d(a), end_de=d(b), pblntf_ty="C", page_no=n, page_count=100).json()
        except Exception as e: print("## 목록", type(e).__name__); break
        if j.get("status") != "000": print("## 상태", j.get("status")); break
        rows += j["list"]
        if n >= int(j["total_page"]): break
        n += 1
s = [x for x in rows if "증권신고서(지분증권)" in x["report_nm"].replace(" ", "")]
corp = {}
for x in s: corp.setdefault(x["corp_code"], []).append(x)
print("## 발행공시", len(rows), "지분증권 신고서", len(s), "회사", len(corp), {c: sum(x["corp_cls"] == c for x in s) for c in "YKNE"})
def one(c):
    try: j = D.get("estkRs.json", corp_code=c, bgn_de=d(-250), end_de=d(0)).json()
    except Exception as e: return c, type(e).__name__
    return c, {g["title"]: g["list"] for g in j.get("group", [])} if j.get("status") == "000" else j.get("status")
with ThreadPoolExecutor(3) as ex: E = dict(ex.map(one, corp))
O = [{"corp": c, "name": v[0]["corp_name"], "code": v[0]["stock_code"].strip(), "cls": v[0]["corp_cls"], "files": sorted([x["rcept_dt"], x["report_nm"].strip(), x["rcept_no"]] for x in v), "e": E[c]} for c, v in corp.items()]
Path("test/out/ipo-dart.json").write_text(json.dumps(O, ensure_ascii=False, indent=0))
print("## 상세 받음", sum(isinstance(v, dict) for v in E.values()), "실패", [v for v in E.values() if not isinstance(v, dict)][:5])
