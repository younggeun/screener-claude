"""저녁 스캔이 어디에 시간을 쓰는지 메인 코드로 재기. 게시·저장 없음."""
import collections, gzip, os, pickle, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
subprocess.run("git fetch -q origin main && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/m")
from screener import config as C, data, heat
import kis
from kis import sectors, sectorsnap
T = time.time()
def lap(n, *a):
    global T
    print(f"## {n} {time.time()-T:.1f}초", *a, f"(한투 {c.calls}번, 거절 {c.rate_hits})", flush=True); T = time.time()
c = kis.get_client(); P = Path("cache/ohlcv-krx.pkl.gz")
old = data.load_cache(P); lap("캐시 읽기", len(old), f"{P.stat().st_size/1e6:.0f}MB")
data.save_cache(old, Path("/tmp/a.gz")); lap("캐시 저장 지금 방식", f"{os.path.getsize('/tmp/a.gz')/1e6:.0f}MB")
with gzip.open("/tmp/b.gz", "wb", compresslevel=1) as f: pickle.dump(old, f, protocol=pickle.HIGHEST_PROTOCOL)
lap("캐시 저장 압축 1단계", f"{os.path.getsize('/tmp/b.gz')/1e6:.0f}MB")
u = data.universe(); nm = dict(zip(u["code"], u["name"])); codes = list(nm); lap("종목 목록", len(codes))
last = max(d.index[-1] for d in old.values())
short = [k for k in codes if k in old and len(old[k]) < C.MIN_CANDLES]; none = [k for k in codes if k not in old]
stale = [k for k in codes if k in old and len(old[k]) >= C.MIN_CANDLES and old[k].index[-1] != last]
print("## 캐시 마지막 날", last.date(), "| 봉 260개 안 됨", len(short), "| 캐시에 없음", len(none), "| 멈춘 종목", len(stale))
q = c.multi_price([k for k in codes if k not in none and k not in short]); lap("묶음 시세", len(q))
def one(k):
    t = time.time(); n = c.calls
    try: d = data.ohlcv(k); return k, len(d), "", time.time()-t
    except Exception as e: return k, 0, str(e)[:110], time.time()-t
with ThreadPoolExecutor(C.WORKERS) as ex: r = list(ex.map(one, none))
lap("캐시에 없는 종목 받기", "빈 것·실패", sum(not x[1] for x in r)); bad = [x for x in r if not x[1]]
print("##  ", [(k, nm[k]) for k, *_ in bad][:45]); print("##   이유", collections.Counter(x[2].replace(x[0], "") for x in bad).most_common(3))
with ThreadPoolExecutor(C.WORKERS) as ex: r = list(ex.map(one, short))
lap("봉이 짧은 종목 받기", len(short))
rows = {m: sectorsnap.sector_rows(c, m) for m in ("KOSPI", "KOSDAQ")}; lap("업종 지수 (저녁에 두 번 받음)", {m: len(x["sectors"]) for m, x in rows.items()})
it = heat.fetch_etf(); E = [x["itemcode"] for x in heat.pick_etf(it)]; heat.etf_detail(E); lap("ETF 자료", len(E))
