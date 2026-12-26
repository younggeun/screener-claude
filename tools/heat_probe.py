"""일회용: 히트맵 예시용 업종·시총과, 네이버 테마·ETF 목록을 받을 수 있는지 확인. python -m tools.heat_probe 캐시 나갈폴더"""
import json
import sys
import time
from pathlib import Path

import requests

from screener import data, groups as G

H = {"User-Agent": "Mozilla/5.0"}


def get(u, enc=None):
    try:
        r = requests.get(u, headers=H, timeout=15)
        if enc:
            r.encoding = enc
        j = r.json()
        print("CHK|", r.status_code, u.split("//")[1], json.dumps(j, ensure_ascii=False)[:700])
        return j
    except Exception as e:  # noqa: BLE001
        print("CHK| 실패", u.split("//")[1], type(e).__name__)


def main(cache, out):
    o = Path(out); o.mkdir(exist_ok=True)
    u, gm = data.universe(), G.load_map(Path(cache).parent / "group_map.json")
    num = lambda x: None if x is None or x != x else float(x)  # noqa: E731
    (o / "map.json").write_text(json.dumps({r.code: [r.name, gm["groups"].get(gm["stocks"].get(r.code), ""), num(r.mcap_eok), r.market] for r in u.itertuples()}, ensure_ascii=False))
    b = "https://m.stock.naver.com/api/stocks/"
    t = get(b + "theme?page=1&pageSize=100")
    L = (t or {}).get("groups") or []
    for p in range(2, 6):
        x = (get(b + f"theme?page={p}&pageSize=100") or {}).get("groups") or []
        if not x:
            break
        L += x; time.sleep(.3)
    print("CHK| 테마 수", len(L))
    (o / "themes.json").write_text(json.dumps(L, ensure_ascii=False))
    if L:
        get(b + f"theme/{L[0].get('no')}?page=1&pageSize=60")
    get(b + "etf?page=1&pageSize=20")
    e = get("https://finance.naver.com/api/sise/etfItemList.nhn", "euc-kr")
    if e:
        (o / "etf.json").write_text(json.dumps(e, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
