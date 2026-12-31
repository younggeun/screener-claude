"""시험: 네이버 시간대별 투자자 매매(12/30)와 한투 지수 5분봉. 조회만."""
import json, re, pathlib, requests, time
from kis import client as k
H = {"User-Agent": "Mozilla/5.0", "Referer": "https://finance.naver.com/sise/"}
out = {}
def page(so, p):
    r = requests.get("https://finance.naver.com/sise/investorDealTrendTime.naver", params={"bizdate": "20261230", "sosok": so, "page": p}, headers=H, timeout=15)
    t = r.content.decode("euc-kr", "replace")
    rows = [[re.sub(r"<[^>]+>|\s|&nbsp;", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)] for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S)]
    return r.status_code, t, [x for x in rows if x and re.fullmatch(r"\d\d:\d\d", x[0])]
for so in ("01", "02", "03"):
    seen = {}
    for p in range(1, 60):
        st, t, rows = page(so, p)
        if p == 1: print("##", so, st, [re.sub(r"<[^>]+>|\s", "", x) for x in re.findall(r"<th[^>]*>(.*?)</th>", t, re.S)], re.findall(r"단위[^<]{0,20}", t), rows[:2])
        new = [x for x in rows if x[0] not in seen]
        for x in new: seen[x[0]] = x[1:]
        if not new: break
        time.sleep(.1)
    ks = sorted(seen); out[so] = {q: seen[q] for q in ks}
    print("##", so, len(ks), ks[:2], ks[-2:], seen[ks[0]] if ks else "", seen[ks[-1]] if ks else "")
try:
    c = k.get_client(); k.ALLOWED_GET.setdefault("/uapi/domestic-stock/v1/quotations/inquire-time-indexchartprice", "FHKUP03500200")
    for n, i in (("KOSPI", "0001"), ("KOSDAQ", "1001")):
        j, _ = c.get("/uapi/domestic-stock/v1/quotations/inquire-time-indexchartprice", {"FID_COND_MRKT_DIV_CODE": "U", "FID_ETC_CLS_CODE": "0", "FID_INPUT_ISCD": i, "FID_INPUT_HOUR_1": "300", "FID_PW_DATA_INCU_YN": "Y"})
        b = {x["stck_cntg_hour"]: float(x["bstp_nmix_prpr"]) for x in j["output2"] if x["stck_bsop_date"] == "20261230"}
        out[n] = dict(sorted(b.items())); out[n + "_pre"] = float(j["output1"]["prdy_nmix"]); print("##", n, len(b), list(out[n].items())[:2], list(out[n].items())[-3:])
except Exception as e: print("## 한투", type(e).__name__, e)
pathlib.Path("test/out/flow-1230.json").write_text(json.dumps(out, ensure_ascii=False))
