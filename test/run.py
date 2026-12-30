"""한투 예탁원 공모주청약일정 받아 보기: 며칠 앞까지 나오나, 빈칸이 얼마나 있나. 조회만."""
import datetime as dt, json
from collections import Counter
from pathlib import Path
from kis import client
client.ALLOWED_GET["/uapi/domestic-stock/v1/ksdinfo/pub-offer"] = "HHKDB669108C0"
c = client.KisClient(); T = dt.datetime.now(client.KST).date(); d = lambda n: T + dt.timedelta(days=n)
A = []
for a, b in ((-180, -121), (-120, -61), (-60, -31), (-30, -1), (0, 30), (31, 100), (-180, 100)):
    try:
        j, _ = c.get("/uapi/domestic-stock/v1/ksdinfo/pub-offer", {"CTS": "", "F_DT": f"{d(a):%Y%m%d}", "T_DT": f"{d(b):%Y%m%d}", "SHT_CD": ""})
        r = [x for x in (j.get("output1") or []) if any(str(v).strip() for v in x.values())]
        print("##", a, b, len(j.get("output1") or []), len(r), sorted({(x.get("record_date") or "") for x in r})[:1], sorted({(x.get("record_date") or "") for x in r})[-1:])
        if (a, b) != (-180, 100): A += r
    except Exception as e: print("##", a, b, type(e).__name__, getattr(e, "msg_cd", ""), str(e)[:120])
print("## 칸별 빈칸", {k: sum(not str(x.get(k) or "").strip() for x in A) for k in (A[0] if A else {})}, len(A))
Path("test/out/ipo-offer.json").write_text(json.dumps(A, ensure_ascii=False, indent=0))
