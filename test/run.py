"""시총이 왜 비었나: 네이버 목록 응답의 모양 확인. 한투 조회 없음."""
import json, sys
from screener import data
import datetime
for m in ("KOSPI", "KOSDAQ"):
    j = data._get(data.NAVER_LIST.format(market=m), {"page": 1, "pageSize": 100}).json()
    s = j["stocks"]; print("##", m, datetime.datetime.now(datetime.timezone.utc).time(), len(s), list(s[0]))
    print("##", json.dumps({k: v for k, v in s[0].items() if "alue" in k or "arket" in k or k in ("itemCode", "stockName", "stockEndType")}, ensure_ascii=False)[:600])
u = data.universe(); print("## 목록", len(u), "시총 있는 것", int(u.mcap_eok.notna().sum()), u.head(3).values.tolist())
