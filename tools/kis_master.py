"""일회용: 한투가 공개한 분류 파일(로그인·토큰 없음)에 테마·업종·ETF 가 어떻게 들어 있는지 확인."""
import io
import json
import time
import zipfile
from collections import defaultdict
from pathlib import Path

import requests

B = "https://new.real.download.dws.co.kr/common/master/"
N = "https://m.stock.naver.com/api/stocks/theme/"
o = Path("probe")


def mst(name):
    r = requests.get(B + name + ".mst.zip", timeout=30)
    print("CHK|", name, r.status_code, len(r.content))
    z = zipfile.ZipFile(io.BytesIO(r.content))
    return z.read(z.namelist()[0]).decode("cp949", "replace").splitlines()


t = mst("theme_code")
print("CHK|", repr(t[0]), repr(t[-1]))
th = defaultdict(lambda: ["", []])
for x in t:
    th[x[:3]][0] = x[3:-10].strip(); th[x[:3]][1].append(x[-10:].strip())
print("CHK| 한투 테마", len(th), [(v[0], len(v[1])) for v in th.values()][:200])
(o / "kis_theme.json").write_text(json.dumps(th, ensure_ascii=False))
i = mst("idxcode")
print("CHK| 업종코드", len(i), [x.strip() for x in i[:60]])
for k, tail in (("kospi_code", 228), ("kosdaq_code", 222)):
    L = mst(k)
    g = defaultdict(int)
    for x in L:
        g[x[-tail:][:2]] += 1
    print("CHK|", k, len(L), dict(g), repr(L[0]))
    (o / f"{k}.json").write_text(json.dumps([[x[:9].strip(), x[21:len(x) - tail].strip(), x[-tail:][:15]] for x in L], ensure_ascii=False))
nt, bad = {}, 0
H = {"User-Agent": "Mozilla/5.0"}
for a in json.loads((o / "themes.json").read_text()):
    try:
        s, p = [], 1
        while True:
            j = requests.get(f"{N}{a['no']}?page={p}&pageSize=100", headers=H, timeout=15).json()
            s += [x["itemCode"] for x in j["stocks"]]
            if len(j["stocks"]) < 100:
                break
            p += 1
        nt[a["name"]] = s
    except Exception as e:  # noqa: BLE001
        bad += 1; print("CHK| 테마 실패", type(e).__name__)
    time.sleep(.12)
print("CHK| 네이버 테마 구성", len(nt), "실패", bad)
(o / "naver_theme.json").write_text(json.dumps(nt, ensure_ascii=False))
