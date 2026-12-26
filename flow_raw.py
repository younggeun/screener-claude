import glob, json, time
from concurrent.futures import ThreadPoolExecutor
from kis.client import KisClient
codes = {r["code"] for f in glob.glob("site/flows/2026-*.json") for v in json.load(open(f))["lists"].values() for r in v if r.get("code")}
c = KisClient(); c.token(); t = time.time()
def one(k):
    try:
        d = c.investor(k).tail(12)
        return k, {x.strftime("%Y-%m-%d"): r for x, r in zip(d.index, d.astype(float).where(d.notna(), None).to_dict("records"))}
    except Exception as e:
        return k, type(e).__name__
with ThreadPoolExecutor(4) as ex:
    out = dict(ex.map(one, sorted(codes)))
json.dump(out, open("raw.json", "w"))
print(len(out), "종목,", sum(isinstance(v, str) for v in out.values()), "실패,", round(time.time() - t), "초")
