import glob, io, json, os, re, zipfile, requests
from concurrent.futures import ThreadPoolExecutor
from kis import client
os.makedirs("out", exist_ok=True)
Q = "/uapi/domestic-stock/v1/quotations/"
A = {Q+"inquire-investor-daily-by-market": "FHPTJ04040000", Q+"comp-program-trade-daily": "FHPPG04600001", Q+"mktfunds": "FHKST649100C0",
     Q+"inquire-index-price": "FHPUP02100000", Q+"comp-interest": "FHPST07020000", Q+"investor-trade-by-stock-daily": "FHPTJ04160001"}
client.ALLOWED_GET.update(A)
idx = []
try:
    z = zipfile.ZipFile(io.BytesIO(requests.get("https://new.real.download.dws.co.kr/common/master/idxcode.mst.zip", timeout=20).content))
    idx = [l.strip() for l in z.read(z.namelist()[0]).decode("cp949", "replace").splitlines()]
    print("지수 코드", len(idx), [l for l in idx if re.search("변동성|VKOSPI|V-KOSPI|VIX", l, re.I)])
except Exception as e: print("지수 코드 실패", type(e).__name__)
json.dump(idx, open("out/idx.json", "w"), ensure_ascii=False)
c = client.KisClient(); o = c._issue; c._issue = lambda: print('## 토큰 새 발급') or o(); c.token(); res = {}
def t(name, path, p):
    try:
        j, _ = c.get(path, p); res[name] = j
        def h(v): return (len(v), v[0], v[-1].get("stck_bsop_date") or v[-1].get("bsop_date")) if isinstance(v, list) and v else v
        print("##", name, {k: h(v) for k, v in j.items() if k.startswith("output")})
    except client.KisError as e: print("##", name, "오류", e.http, e.msg_cd, e.msg1)
    except Exception as e: print("##", name, type(e).__name__)
D = "20261224"
for m, s in (("0001", "KSP"), ("1001", "KSQ")):
    t("시장투자자 "+s, Q+"inquire-investor-daily-by-market", {"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": m, "FID_INPUT_DATE_1": D, "FID_INPUT_ISCD_1": s, "FID_INPUT_DATE_2": D, "FID_INPUT_ISCD_2": m})
for m in "KQ":
    t("프로그램 "+m, Q+"comp-program-trade-daily", {"FID_COND_MRKT_DIV_CODE": "J", "FID_MRKT_CLS_CODE": m, "FID_INPUT_DATE_1": "20260901", "FID_INPUT_DATE_2": D})
t("증시자금", Q+"mktfunds", {"FID_INPUT_DATE_1": D})
t("금리", Q+"comp-interest", {"FID_COND_MRKT_DIV_CODE": "I", "FID_COND_SCR_DIV_CODE": "20702", "FID_DIV_CLS_CODE": "1", "FID_DIV_CLS_CODE1": ""})
for l in [l for l in idx if re.search("변동성|VKOSPI|V-KOSPI", l, re.I)][:5]:
    k = re.match(r"\d+", l).group()[-4:]
    t("지수 "+l[:30], Q+"inquire-index-price", {"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": k})
    try: print(k, c.index_daily(k, 5).to_csv())
    except Exception as e: print(k, type(e).__name__)
for mk in ("U", "J", "V"):
    t("VKOSPI "+mk, Q+"inquire-index-price", {"FID_COND_MRKT_DIV_CODE": mk, "FID_INPUT_ISCD": "0503"})
t("VKOSPI 일봉", Q+"inquire-daily-indexchartprice", {"FID_COND_MRKT_DIV_CODE": "U", "FID_INPUT_ISCD": "0503", "FID_INPUT_DATE_1": "20261201", "FID_INPUT_DATE_2": D, "FID_PERIOD_DIV_CODE": "D"})
for k in ("VIX", ".VIX"):
    try: d = c.global_daily(k, 5); print("해외", k, len(d), d.tail(2).to_csv())
    except Exception as e: print("해외", k, type(e).__name__)
json.dump(res, open("out/market.json", "w"), ensure_ascii=False)
codes = {r["code"] for f in glob.glob("site/flows/2026-*.json") for v in json.load(open(f))["lists"].values() for r in v}
M = json.load(open("site/snap/map.json"))["c"]
codes |= {k for m in (0, 1) for k in sorted((k for k, v in M.items() if v[2] == m), key=lambda k: -(M[k][1] or 0))[:200]}
def one(k):
    try:
        j, _ = c.get(Q+"investor-trade-by-stock-daily", {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": k, "FID_INPUT_DATE_1": D, "FID_ORG_ADJ_PRC": "", "FID_ETC_CLS_CODE": ""})
        return k, [{f: v for f, v in r.items() if f.endswith("ntby_tr_pbmn") or f in ("stck_bsop_date", "stck_clpr", "prdy_ctrt")} for r in j.get("output2") or []]
    except Exception as e: return k, type(e).__name__
with ThreadPoolExecutor(4) as ex: st = dict(ex.map(one, sorted(codes)))
json.dump(st, open("out/stocks.json", "w"))
print("## 종목", len(st), "실패", sum(isinstance(v, str) for v in st.values()))
