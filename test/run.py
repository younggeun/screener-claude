"""한투 일정(예탁원 정보 12종 + 휴장일) 전부 받아 보기. 달력을 만들 수 있는지."""
import json
import time
from datetime import date, timedelta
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


CAP = {"mand-deposit": 20, "sharehld-meet": 20}
D = lambda d: d.strftime("%Y%m%d")  # noqa: E731


def ask(k, a, b, code="", **x):
    j, _ = c.get(P + k, {"CTS": "", "F_DT": D(a), "T_DT": D(b), "SHT_CD": code, **EXTRA.get(k, {}), **x})
    r = j.get("output1") or []
    return r if isinstance(r, list) else [r]


def split(k, a, b, full):
    """개수 제한에 걸리면 날짜를 반으로 나눠 다시. 하루인데도 걸리면 full 에 적는다."""
    r = ask(k, a, b)
    if len(r) < CAP.get(k, 100):
        return r
    if a == b:
        full.append(D(a))
        return r
    m = a + (b - a) // 2
    return split(k, a, m, full) + split(k, m + timedelta(days=1), b, full)


t0 = time.time()
for k, a, b in (("sharehld-meet", date(2026, 11, 1), date(2027, 3, 31)), ("list-info", date(2026, 12, 14), date(2027, 1, 31)),
                ("dividend", date(2026, 12, 1), date(2027, 6, 30)), ("mand-deposit", date(2024, 1, 1), date(2026, 12, 31))):
    full, n = [], c.calls
    try:
        r = split(k, a, b, full)
    except KisError as e:
        print("##", k, "실패", e.msg_cd, e.msg1)
        continue
    r = list({json.dumps(x, ensure_ascii=False): x for x in r}.values())
    (O / f"{k}.json").write_text(json.dumps(r, ensure_ascii=False, indent=0))
    print("##", k, len(r), "조회", c.calls - n, "하루가 넘친 날", full[:20], len(full), "초", round(time.time() - t0))
mine, n = json.loads(Path("test/mine.json").read_text()), c.calls
for k, a, b in (("mand-deposit", date(2023, 1, 1), date(2026, 12, 31)), ("dividend", date(2026, 1, 1), date(2027, 3, 31))):
    r = {}
    for q in mine:
        try:
            r[q] = ask(k, a, b, q)
        except KisError as e:
            r[q] = e.msg_cd
    (O / f"mine-{k}.json").write_text(json.dumps(r, ensure_ascii=False, indent=0))
    print("## 우리 종목", k, "종목", len(r), "있음", sum(bool(v) and not isinstance(v, str) for v in r.values()), "실패", sum(isinstance(v, str) for v in r.values()),
          "꽉 참", [q for q, v in r.items() if len(v) >= CAP.get(k, 100)])
print("## 조회", c.calls, "초", round(time.time() - t0))
