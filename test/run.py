"""공모주 자동 받기를 실제로: 12월 30일 기준과 12월 11일 기준(확정가 읽기 확인). 조회만."""
import datetime as dt, json, os, time
from pathlib import Path
from kis import calsnap as S
from kis.client import KisClient
c = KisClient(); D = S.Dart(os.environ["DART_API_KEY"].strip()); o = {}
k = S.ipo_kis(c.ksd, dt.date(2026, 12, 30)); print("## 한투", len(k), "조회", c.calls)
for d in (dt.date(2026, 12, 30), dt.date(2026, 12, 11)):
    st = {}; t = time.time(); S.ipo_dart(D, st, d); print("##", d, len(st["ipo"]), f"{time.time() - t:.0f}초", st.get("ipo_to"))
    for v in st["ipo"].values(): print("##", v["row"])
    t = time.time(); S.ipo_dart(D, st, d); print("## 두 번째", f"{time.time() - t:.0f}초")
    o[str(d)] = S.ipo_all(k if d.day == 30 else [], st, d)
print("## 합침", len(o["2026-12-30"])); Path("test/out/ipo-new.json").write_text(json.dumps(o, ensure_ascii=False))
