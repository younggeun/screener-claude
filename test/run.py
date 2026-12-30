"""앞으로의 공모주: 증권신고서 원문에서 희망 공모가 범위·상장 예정일 찾기. 조회만. 키가 주소에 있어 예외는 종류만."""
import json, os, re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from kis.calsnap import Dart
D = Dart(os.environ["DART_API_KEY"].strip()); O = json.loads(Path("test/out/ipo-dart.json").read_text())
L = [(o["name"], g["rcept_no"], g["sbd"], o["e"]["증권의종류"][0]["slprc"]) for o in O if o["cls"] == "E" and isinstance(o["e"], dict) for g in o["e"]["일반사항"][:1] if "2027" in (g.get("sbd") or "")]
def one(x):
    try: t = D.text(x[1])
    except Exception as e: return [*x, type(e).__name__]
    f = lambda p, a, b: [t[max(0, m.start() - a):m.end() + b] for m in re.finditer(p, t)][:4]
    return [*x, len(t), f(r"[\d,]{4,}\s*원?\s*[~∼～-]\s*[\d,]{4,}\s*원", 40, 15), f(r"상장\s*(?:예정일|\(예정\)|일정)", 30, 60)]
with ThreadPoolExecutor(3) as ex: r = list(ex.map(one, L))
Path("test/out/ipo-doc.json").write_text(json.dumps(r, ensure_ascii=False, indent=0)); print("##", len(r))
