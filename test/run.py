"""확정 공모가를 [발행조건확정] 신고서 원문에서 맞게 읽나. 한투 확정가와 대조. 조회만."""
import json, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from kis import calsnap as S
D = S.Dart(os.environ["DART_API_KEY"].strip()); O = json.loads(Path("test/out/ipo-dart.json").read_text())
K = {S.ipo_name(x["isin_name"]).replace(" ", ""): int(S.num(x["fix_subscr_pri"])) for x in json.loads(Path("test/out/ipo-offer.json").read_text())}
L = [(S.ipo_name(o["name"]), f[-1][2], K[S.ipo_name(o["name"]).replace(" ", "")]) for o in O if S.ipo_name(o["name"]).replace(" ", "") in K and (f := [f for f in o["files"] if "발행조건확정" in f[1]]) and "스팩" not in S.ipo_name(o["name"])][:16]
def one(x):
    try: t = D.text(x[1])
    except Exception as e: return x, type(e).__name__, ""
    p = S.fixed_price(t); return x, p, "" if p == x[2] else [t[max(0, m.start() - 20):m.end() + 60] for m in re.finditer("확정", t)][:6]
with ThreadPoolExecutor(3) as ex:
    for x, p, w in ex.map(one, L): print("##", "맞음" if p == x[2] else "틀림", x, p, w)
