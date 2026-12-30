"""12/29 저장된 종가와 확정 종가(오늘 한투 전일 종가) 비교. 한투 묶음 80번쯤, 조회만."""
import sys, json, requests
import kis
B = "https://screener-claude.pages.dev/"; D = "2026-12-29"
s = requests.get(B + f"snap/{D}.json", timeout=20).json()["c"]; r = requests.get(B + f"reports/{D}.json", timeout=20).json()
q = kis.get_client().multi_price(list(s)); bad = {c: (x[0], x[1], q[c]["prev_close"], round((x[1] / q[c]["prev_close"] - 1) * 100, 2)) for c, x in s.items() if c in q and q[c].get("prev_close") and x[1] and x[1] != q[c]["prev_close"]}
json.dump(bad, open("test/out/close-1229.json", "w"), ensure_ascii=False)
v = sorted(abs(x[3]) for x in bad.values()); print("##", len(s), "다름", len(bad), "가운데값", v[len(v) // 2], "최대", v[-5:])
for k in ("picks", "watch", "near", "wide", "strong", "thin", "past", "going"): print("##", k, len(r.get(k) or []), [bad[x["code"]] for x in r.get(k) or [] if x["code"] in bad][:30])
w = [(x["name"], x["st"], x["close"], x["top"], bad[x["code"]][2]) for x in r["wide"] if x["code"] in bad and (x["close"] > x["top"]) != (bad[x["code"]][2] > x["top"])]; print("## 돌파 여부가 뒤집힘", w)
# 다시
