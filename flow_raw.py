import glob, json, time
from concurrent.futures import ThreadPoolExecutor
from kis import client
P = "/uapi/domestic-stock/v1/quotations/investor-trade-by-stock-daily"
client.ALLOWED_GET[P] = "FHPTJ04160001"
codes = {r["code"] for f in glob.glob("site/flows/2026-*.json") for v in json.load(open(f))["lists"].values() for r in v if r.get("code")}
M = json.load(open("site/snap/map.json"))["c"]
codes = sorted({k for m in (0, 1) for k in sorted((k for k, v in M.items() if v[2] == m), key=lambda k: -(M[k][1] or 0))[:300]} - codes)
c = client.KisClient(); c.token(); t = time.time()
def q(k, adj, etc):
    j, _ = c.get(P, {"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": k, "FID_INPUT_DATE_1": "20261224", "FID_ORG_ADJ_PRC": adj, "FID_ETC_CLS_CODE": etc})
    return j
use = None
for a in (("", ""), ("", "1"), ("0", "1")):
    try:
        j = q("005380", *a); rows = j.get("output2") or j.get("output") or []
        print("시도", a, {k: (len(v) if isinstance(v, list) else type(v).__name__) for k, v in j.items()}, "행", len(rows))
        if rows: use = a; print("필드", sorted(rows[0])); print({k: v for k, v in rows[0].items() if "ntby" in k or "date" in k}); break
    except client.KisError as e:
        print("시도", a, e.http, e.msg_cd, e.msg1)
if use is None: raise SystemExit("안 됨")
def one(k):
    try:
        j = q(k, *use)
        return k, [{f: v for f, v in r.items() if "ntby" in f or f in ("stck_bsop_date", "stck_clpr", "prdy_ctrt")} for r in (j.get("output2") or j.get("output"))[:12]]
    except Exception as e:
        return k, type(e).__name__
with ThreadPoolExecutor(4) as ex:
    out = dict(ex.map(one, codes))
json.dump(out, open("raw.json", "w"))
print(len(out), "종목,", sum(isinstance(v, str) for v in out.values()), "실패,", round(time.time() - t), "초")
