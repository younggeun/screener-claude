"""시험: 코스피·코스닥·선물의 '지금까지 투자자별 순매수'와 지수 분봉을 한투가 주는지. 조회만."""
import datetime as dt, json, pathlib
import socket, sys
from kis import client as k
try: socket.create_connection(("openapi.koreainvestment.com", 9443), 8).close()
except OSError as e: print("## 한투 접속 안 됨", type(e).__name__); sys.exit(1)
print("## 한투 접속 됨", flush=True)
Q = "/uapi/domestic-stock/v1/quotations/"
k.ALLOWED_GET[Q + "inquire-investor-time-by-market"] = "FHPTJ04030000"
k.ALLOWED_GET[Q + "inquire-time-indexchartprice"] = "FHKUP03500200"
c = k.get_client(); out = {}
def ask(name, path, p):
    try:
        j, h = c.get(Q + path, p); out[name] = {x: (v[:3] + v[-1:] if isinstance(v, list) and len(v) > 4 else v) for x, v in j.items()}
        for x, v in j.items():
            if isinstance(v, list): out[name][x + "_n"] = len(v)
        return j
    except Exception as e:
        out[name] = {"error": str(e)}; return {}
def show(name, a, b):
    o = ask(name, "inquire-investor-time-by-market", {"FID_INPUT_ISCD": a, "FID_INPUT_ISCD_2": b}).get("output") or []
    print("##", name, a, b, len(o), {x: o[0].get(f"{x}_ntby_tr_pbmn") for x in ("prsn", "frgn", "orgn")} if o else out[name])
for n, a, b in [("코스피", "KSP", "0001"), ("코스닥", "KSQ", "1001"), ("코스피200선물", "K2I", "F001"), ("주식선물", "999", "S001"),
                ("코스닥150선물", "KQI", "F002"), ("코스닥150선물b", "KQI", "F001"), ("콜", "K2I", "OC01"), ("풋", "K2I", "OP01")]:
    show(n, a, b)
for n, i in (("지수코스피", "0001"), ("지수코스닥", "1001")):
    for s in ("60", "300"):
        o = ask(f"{n}{s}", "inquire-time-indexchartprice", {"FID_COND_MRKT_DIV_CODE": "U", "FID_ETC_CLS_CODE": "0", "FID_INPUT_ISCD": i,
                "FID_INPUT_HOUR_1": s, "FID_PW_DATA_INCU_YN": "Y"}).get("output2") or []
        print("##", n, s, len(o), o[:1], o[-1:])
for m in ("KOSPI", "KOSDAQ"):
    d = c.market_investor(m, dt.date(2026, 12, 30)).tail(1); print("## 확정", m, d.index[0], d.iloc[0][["indiv_amt", "foreign_amt", "inst_amt"]].to_dict())
    out["확정" + m] = {x: float(v) for x, v in d.iloc[0].items()}
out["at"] = dt.datetime.now(k.KST).isoformat()
pathlib.Path("test/out/flow-now.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
