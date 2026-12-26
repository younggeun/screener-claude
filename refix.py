"""지난 수급 기록(flows/날짜.json)을 받아 둔 확정치로 고침.  python refix.py SITE RAW.json"""
import json, sys
from pathlib import Path
import pandas as pd
from kis import flowsnap as F
site, raw = Path(sys.argv[1]), {k: v for a in sys.argv[2:] for k, v in json.load(open(a)).items()}
from kis.client import INVESTOR_DETAIL, _frame
class C:
    def investor(self, k):
        if not isinstance(raw.get(k), list): raise KeyError(k)
        return _frame(raw[k], "stck_bsop_date", INVESTOR_DETAIL, drop_zero_volume=False).dropna(subset=["close"])
c = C()
for f in sorted((site / "flows").glob("2026-*.json")):
    s = json.loads(f.read_text()); day = s["date"]
    if s.get("final"): print(day, "이미 확정치"); continue
    old = s["lists"]; W = F.wide(site)
    new, ok, est = F.finalize(c, old, day, F.merged(F.candidates(site, day, old), W))
    if not ok: print(day, "확정치 없음"); continue
    cum = F.cumulative(c, F.merged(F.candidates(site, day, new), W), day)
    s.update(lists=new, final=True, basis=F.basis(ok, est), cum5=cum)
    f.write_text(json.dumps(s, ensure_ascii=False, allow_nan=False))
    print(day, "확정", ok, "가집계", est, "줄", [len(v) for v in new.values()], "누적", cum["from"], cum["to"], [len(v) for v in cum["lists"].values()])
