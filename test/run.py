"""시험용 수급에 코드에 영문이 든 종목 더하기: 상장한 날부터 전부 (거래대금으로 거르지 않음), 일봉도 같이 둔다."""
import gzip
import hashlib
import pickle
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import numpy as np

sys.path.insert(0, "test")
import flowget as F
from kis.client import KisClient
from screener import data as D

END = "2026-12-24"
t0 = time.time()
u = D.universe()
x = u[~u.code.str.isdigit()]
bars = {}
for c in x.code:
    d = D._ohlcv_naver(c, 700)
    bars[c] = d[d.index <= END]
none = [c for c, d in bars.items() if not len(d)]
bars = {c: d for c, d in bars.items() if len(d)}
print("## 종목", len(x), "12/24 까지 일봉 없음", none, "가장 긴 것", max(map(len, bars.values())), "가장 이른 날", min(d.index[0] for d in bars.values()).date())
cal = D._ohlcv_naver("005930", 700)
cal = cal.index[cal.index <= END]
ends = [cal[-1 - i] for i in range(0, len(cal), 30)]
jobs = [(c, int(e.strftime("%Y%m%d"))) for c, d in bars.items() for e in ends if e >= d.index[0]]
k = KisClient()


def one(j):
    try:
        return j, k.investor_detail(j[0], datetime.strptime(str(j[1]), "%Y%m%d").date())
    except Exception as e:  # noqa: BLE001
        return j, type(e).__name__


got = {}
for turn in range(4):
    with ThreadPoolExecutor(4) as ex:
        r = list(ex.map(one, [j for j in jobs if j not in got]))
    got.update({j: v for j, v in r if not isinstance(v, str)})
    if len(got) == len(jobs):
        break
    print("다시", len(jobs) - len(got), [v for _, v in r if isinstance(v, str)][:2], flush=True)
    time.sleep(20)
if len(got) < len(jobs):
    sys.exit(f"## 못 받은 것 {len(jobs) - len(got)} → 안 올림")
F.W.mkdir(exist_ok=True)
subprocess.run(["gh", "release", "download", F.TAG, "-D", str(F.W), "--repo", F.REPO], check=True)
old = dict(np.load(F.W / "flow11y.npz"))
n0 = len(old["date"])
new = F.W / "part-alpha.npz"
F.pack(new, got)
f = F.W / "flow11y.npz"
d = F.merge(sorted(F.W.glob("part-*.npz")), f)
a = d[~d.code.str.isdigit()]
z = np.load(f)
num = np.char.isdigit(z["codes"])[z["code"]]
same = all(np.array_equal(z[c][num], old[c]) for c in ("date", *F.COLS))
miss = sum((~b.index.strftime("%Y%m%d").astype(int).isin(a.date[a.code == c])).sum() for c, b in bars.items())
print("## 조회", len(jobs), "더한 줄", len(a), "종목", a.code.nunique(), a.date.min(), a.date.max(), "| 전체", n0, "→", len(d), "| 원래 줄 그대로", same, "| 일봉은 있는데 수급 없는 날", miss, "/", sum(map(len, bars.values())))
print("## 0126Z0", a[a.code == "0126Z0"].tail(2).to_dict("records"))
if not same or a.date.max() > 20261224 or len(d) != n0 + len(a):
    sys.exit("## 이상해서 안 올림")
b = F.W / "bars-alpha.pkl.gz"
b.write_bytes(gzip.compress(pickle.dumps(bars)))
(F.W / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(q.read_bytes()).hexdigest()}  {q.name}\n" for q in (f, b)))
F.gh("release", "upload", F.TAG, str(new), str(f), str(b), str(F.W / "SHA256SUMS"), "--clobber")
print(f"## 올림 {time.time() - t0:.0f}초, 한도 거절 {k.rate_hits}")
