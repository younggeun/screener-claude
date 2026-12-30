"""현재가가 안 붙은 종목이 왜 빠졌나. 한투 4번쯤."""
import subprocess, sys, json
from collections import Counter
from pathlib import Path
subprocess.run("git fetch -q origin claude/v2 && git worktree add -q --detach /tmp/m FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/m")
import kis, pandas as pd
from screener import data
P = data.load_cache(Path("cache/ohlcv-krx.pkl.gz")); have = set(json.load(open("test/out/intraday/flow.json"))["px"])
U = data.universe(); nm = dict(zip(U.code, U.name)); miss = [c for c in nm if c in P and c not in have]
Q = kis.get_client().multi_price(miss); L = pd.Timestamp("2026-12-29"); why = Counter(); ex = {}
for c in miss:
    q, d = Q.get(c), P[c]; b = d[d.index <= L]
    w = "시세 없음" if q is None else "거래 없음" if not q.get("volume") else "값 0" if any(not q.get(k) for k in ("open", "high", "low", "close", "prev_close")) else "어제 봉 없음" if not len(b) or b.index[-1] != L else "종가 다름" if abs(b.close.iloc[-1] / q["prev_close"] - 1) >= .001 else "이제 됨"
    why[w] += 1; ex.setdefault(w, []).append((nm[c], str(b.index[-1])[:10] if len(b) else None, float(b.close.iloc[-1]) if len(b) else None, q and q.get("prev_close"), q and q.get("volume")))
print("##", len(miss), dict(why))
for w, x in ex.items(): print("##", w, x[:14])
