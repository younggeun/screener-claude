"""장 마감 후 외국인·기관 순매수/순매도 상위(가집계)를 날짜별 JSON으로 저장.

  python -m kis.flowsnap --out site      → site/flows/YYYY-MM-DD.json, site/flows/dates.json
스캔 결과(site/dates.json)의 최신 날짜가 오늘(KST)일 때만 저장한다 (휴장일·늦은 실행 방지).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from .client import KST, KisClient, KisError

WHO = {"foreign": "1", "inst": "2"}
SIDE = {"buy": "0", "sell": "1"}
MARKET = {"KOSPI": "0001", "KOSDAQ": "1001"}


def key(who: str, side: str, market: str) -> str:
    return f"{who}_{side}_{market}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--force", action="store_true", help="오늘 스캔이 없어도 저장")
    a = ap.parse_args(argv)
    out = Path(a.out)
    today = dt.datetime.now(KST).date().isoformat()
    try:
        latest = json.loads((out / "dates.json").read_text())[0]
    except (OSError, ValueError, IndexError):
        latest = None
    if latest != today and not a.force:
        print(f"[flowsnap] 오늘({today}) 스캔 없음 (최신 {latest}) → 건너뜀")
        return 0
    try:
        c = KisClient()
    except KisError as e:
        print(f"[flowsnap] 키 없음 → 건너뜀 ({e.msg_cd})")
        return 0
    lists, errors = {}, {}
    for w, wc in WHO.items():
        for s, sc in SIDE.items():
            for m, mc in MARKET.items():
                try:
                    lists[key(w, s, m)] = c.foreign_inst_rank(mc, wc, sc, "1")
                except KisError as e:
                    errors[key(w, s, m)] = f"{e.msg_cd} {e.msg1}"
    if not any(lists.values()):
        print(f"[flowsnap] 받은 순위가 없음 → 저장 안 함 {errors}")
        return 0
    d = out / "flows"
    d.mkdir(parents=True, exist_ok=True)
    snap = {"date": today, "captured_at": dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
            "basis": "장 마감 후 가집계 (금액 백만원, 순매수 금액 기준 상위 30)", "lists": lists, "errors": errors}
    (d / f"{today}.json").write_text(json.dumps(snap, ensure_ascii=False))
    try:
        ds = json.loads((d / "dates.json").read_text())
    except (OSError, ValueError):
        ds = []
    ds = sorted(set(ds) | {today}, reverse=True)
    (d / "dates.json").write_text(json.dumps(ds))
    print(f"[flowsnap] {today} 저장: {sum(len(v) for v in lists.values())}행, 오류 {len(errors)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
