"""종목별 하루 수급을 날마다 한 파일씩 쌓는다. 나중에 "누가 산 종목이 나았나"를 따져 보려는 기록이고, 화면과 고르는 데는 쓰지 않는다.

  investor/YYYY-MM-DD.json  {date, made, k:[칸 이름], c:{코드:[종가, 외국인, 기관, 연기금, 투신, 금융투자, 사모]}}  순매수 금액, 백만원

flowsnap 이 이미 받은 종목별 확정치(약 30거래일치)를 그대로 쓰므로 한투를 더 부르지 않는다.
- 파일이 없는 지난 날은 채운다 (첫날, 스캔이 빠진 날). 그런 파일은 made(만든 날)가 date 와 다르다.
  종목이 만든 날의 목록 기준이라, 그날 고른 종목만의 성적을 따질 때는 made == date 인 것만 쓴다.
- 이미 있는 파일은 세부 주체가 비어 있던 줄만 고치고 종목을 더하지 않는다.
- 빠진 종목은 0 이 아니라 "받지 않았거나 외국인·기관이 모두 0"이다.
"""
from __future__ import annotations

import json
from pathlib import Path

COLS = {"close": "close", "foreign": "foreign_amt", "inst": "inst_amt", "pension": "pension_fund_amt", "invtrust": "invtrust_amt",
        "securities": "securities_amt", "pe": "pe_fund_amt"}


def rows(frames: dict, day: str) -> dict[str, dict[str, list]]:
    """{코드: 일별 표} → {날짜: {코드: [값…]}}. day 뒤는 버린다."""
    out: dict[str, dict[str, list]] = {}
    for code, df in frames.items():
        cs = [c if c in df else None for c in COLS.values()]
        for i, r in zip(df.index, df.to_dict("records")):
            d = str(i)[:10]
            v = [None if c is None or r[c] != r[c] or r[c] is None else int(r[c]) for c in cs]
            if d <= day and (v[1] or v[2]):
                out.setdefault(d, {})[code] = v
    return out


def save(out: Path, frames: dict, day: str) -> str:
    d = out / "investor"
    d.mkdir(parents=True, exist_ok=True)
    new = fixed = 0
    got = rows(frames, day)
    for x, c in got.items():
        f, made = d / f"{x}.json", day
        try:
            old = json.loads(f.read_text()) if x != day else None     # 오늘 것은 다시 돌리면 새로 씀
        except (OSError, ValueError):
            old = None
        if old:
            up = {k: c[k] for k, v in old["c"].items() if None in v and k in c and None not in c[k]}
            if not up:
                continue
            c, made = {**old["c"], **up}, old["made"]
            fixed += len(up)
        else:
            new += 1
        f.write_text(json.dumps({"date": x, "made": made, "k": list(COLS), "c": dict(sorted(c.items()))}, separators=(",", ":")))
    t = got.get(day, {})
    return f"[invsnap] {day} {len(t)}종목 (세부까지 {sum(None not in v for v in t.values())}) · 새 파일 {new} · 고친 줄 {fixed}"
