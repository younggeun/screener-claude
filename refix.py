"""지난 수급 기록(flows/날짜.json)을 받아 둔 확정치로 고침.  python refix.py SITE RAW.json"""
import json, sys
from pathlib import Path
import pandas as pd
from kis import flowsnap as F
site, raw = Path(sys.argv[1]), json.load(open(sys.argv[2]))
from kis.client import INVESTOR_DETAIL, _frame
class C:
    def investor(self, k):
        if not isinstance(raw.get(k), list): raise KeyError(k)
        return _frame(raw[k], "stck_bsop_date", INVESTOR_DETAIL, drop_zero_volume=False).dropna(subset=["close"])
for f in sorted((site / "flows").glob("2026-*.json")):
    s = json.loads(f.read_text()); day = s["date"]
    if s.get("final"): print(day, "이미 확정치"); continue
    old = s["lists"]; new, ok, est = F.finalize(C(), old, day, F.candidates(site, day, old))
    if not ok: print(day, "확정치 없음"); continue
    s.update(lists=new, final=True, basis=F.basis(ok, est)); f.write_text(json.dumps(s, ensure_ascii=False, allow_nan=False))
    o = {k: [r["code"] for r in v] for k, v in old.items()}; n = {k: [r["code"] for r in v] for k, v in new.items()}
    flip = sum(1 for k in o for c in o[k] if c in n[k.replace("buy", "SELL").replace("sell", "buy").replace("SELL", "sell")])
    print(day, "확정", ok, "가집계", est, "| 방향 반대", flip, "/", sum(map(len, o.values())), "| 상위10 유지", {k: len(set(o[k][:10]) & set(n[k][:10])) for k in o}, "| 줄", [len(v) for v in n.values()])
