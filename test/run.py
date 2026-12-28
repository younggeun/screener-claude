"""한투 앱키가 지금 초당 몇 번까지 받아 주나 (조회 전용, 시세만). 실패도 세고 응답 시간도 잰다."""
import subprocess, sys, time, statistics as st
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
subprocess.run("git fetch -q --depth 1 origin claude/regular-close && git worktree add -q /tmp/rc FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/rc")
from kis import client as M
from screener import closecheck as K
base = M.KisClient(); tok = base.token()
import requests
P = "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
H = {"authorization": f"Bearer {tok}", "appkey": base._appkey, "appsecret": base._secret, "tr_id": M.ALLOWED_GET[P], "custtype": "P"}
s = requests.Session(); s.mount("https://", requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=8))
def one(i):
    t = time.time()
    try:
        r = s.get(M.BASE["prod"] + P, headers=H, timeout=(5, 10), params={"FID_COND_MRKT_DIV_CODE": "J", "FID_INPUT_ISCD": K.CODES[i % 10],
            "FID_PERIOD_DIV_CODE": "D", "FID_ORG_ADJ_PRC": "0", "FID_INPUT_DATE_1": "20261220", "FID_INPUT_DATE_2": "20261228"})
        j = r.json(); why = "됨" if j.get("rt_cd") == "0" else j.get("msg_cd")
    except Exception as e: why = type(e).__name__
    return why, time.time() - t
for rate, w in ((2, 1), (2, 8), (4, 8), (8, 8), (15, 8)):
    n = min(12 * rate, 80); t = time.time(); f = []
    with ThreadPoolExecutor(w) as ex:
        for i in range(n):
            f.append(ex.submit(one, i)); time.sleep(max(0, t + (i + 1) / rate - time.time()))
        r = [x.result() for x in f]
    e = time.time() - t; lat = [x[1] for x in r]
    print(f"## 초당 {rate} · 동시 {w}: {n}번 {e:.1f}초 → 실제 {n/e:.1f}/초 · {dict(Counter(x[0] for x in r))} · 응답 가운데 {st.median(lat):.2f}s 최대 {max(lat):.2f}s", flush=True)
    time.sleep(2)
