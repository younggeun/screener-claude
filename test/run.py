"""한투 일정(예탁원 정보 12종 + 휴장일) 전부 받아 보기. 달력을 만들 수 있는지."""
import calendar
import json
import time
from datetime import date
from pathlib import Path

from kis import client
from kis.client import KisClient, KisError

P = "/uapi/domestic-stock/v1/ksdinfo/"
K = {"paidin-capin": "HHKDB669100C0", "bonus-issue": "HHKDB669101C0", "dividend": "HHKDB669102C0", "purreq": "HHKDB669103C0",
     "merger-split": "HHKDB669104C0", "rev-split": "HHKDB669105C0", "cap-dcrs": "HHKDB669106C0", "list-info": "HHKDB669107C0",
     "pub-offer": "HHKDB669108C0", "forfeit": "HHKDB669109C0", "mand-deposit": "HHKDB669110C0", "sharehld-meet": "HHKDB669111C0"}
client.ALLOWED_GET.update({P + k: v for k, v in K.items()})
US = "/uapi/overseas-stock/v1/quotations/countries-holiday"
client.ALLOWED_GET[US] = "CTOS5011R"
c = KisClient()
O = Path("test/out/cal")
O.mkdir(parents=True, exist_ok=True)
EXTRA = {"dividend": {"GB1": "0", "HIGH_GB": ""}, "paidin-capin": {"GB1": "1"}, "rev-split": {"MARKET_GB": "0"}}
MON = [(2026, 12)] + [(2027, m) for m in range(1, 7)]


def pages(k, a, b, extra):
    out, cont, conts = [], "", []
    for _ in range(12):
        j, h = c.get(P + k, {"CTS": "", "F_DT": a, "T_DT": b, "SHT_CD": "", **extra}, cont)
        x = j.get("output1") or []
        out += x if isinstance(x, list) else [x]
        t = {q.lower(): v for q, v in h.items()}.get("tr_cont", "")
        conts.append((len(x), t))
        if t not in ("M", "F"):
            break
        cont = "N"
    return out, conts


t0 = time.time()
for k in K:
    rows, log = [], []
    for y, m in MON:
        a, b = f"{y}{m:02d}01", f"{y}{m:02d}{calendar.monthrange(y, m)[1]}"
        try:
            r, cs = pages(k, a, b, EXTRA.get(k, {}))
            rows += [{"_m": a[:6], **x} for x in r]
            log.append(f"{a[2:6]}:{len(r)}{cs if len(cs) > 1 or cs[0][1] else ''}")
        except KisError as e:
            log.append(f"{a[2:6]}:실패 {e.msg_cd} {e.msg1}")
    (O / f"{k}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=0))
    print("##", k, len(rows), " ".join(log))
    if rows:
        print("   ", json.dumps(rows[0], ensure_ascii=False))
try:
    r, cs = pages("paidin-capin", "20261201", "20270630", {"GB1": "2"})
    (O / "paidin-capin-2.json").write_text(json.dumps(r, ensure_ascii=False, indent=0))
    print("## 유상 GB1=2", len(r), cs)
except KisError as e:
    print("## 유상 GB1=2 실패", e.msg_cd)
for n, f in (("holiday", lambda: c.holidays(date.today())), ("us-holiday", lambda: c.get(US, {"TRAD_DT": "20261228", "CTX_AREA_NK": "", "CTX_AREA_FK": ""})[0].get("output"))):
    try:
        x = f()
        (O / f"{n}.json").write_text(json.dumps(x, ensure_ascii=False, indent=0))
        print("##", n, len(x or []), str(x)[:300])
    except KisError as e:
        print("##", n, "실패", e.msg_cd, e.msg1)
print("## 조회", c.calls, "초", round(time.time() - t0))
