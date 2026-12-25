"""돌파 장부의 비용을 지금 값으로 맞추기 (한 번만 바뀜).  python -m screener.costfix --site site

장부 결과(ledger/bo 의 ret*, ledger/bx 의 *_pnl·*_R)는 비용을 뺀 값으로 저장돼 있다. 비용을 바꾸면 옛 기록과 새 기록이
섞이므로, 차이만큼 되돌려 다시 쓴다. 지금 장부의 비용은 ledger/cost.json 에 적는다 (없으면 처음 값 0.25).
표준 라이브러리만 쓴다 (화면 배포 작업에서도 돈다).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
from pathlib import Path

COST = 0.20          # 왕복 비용 %: 세금만 (2026년 코스피 0.05%+농특세 0.15%, 코스닥 0.20%. 증권사 수수료 없음)
FIRST = 0.25         # cost.json 이 없는 옛 장부


def cost_of(site: Path) -> float:
    f = Path(site) / "ledger" / "cost.json"
    return float(json.loads(f.read_text())["cost"]) if f.exists() else FIRST


def mark(site: Path) -> None:
    f = Path(site) / "ledger" / "cost.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"cost": COST}))


def _edit(path: Path, fix) -> None:
    rows = list(csv.reader(io.StringIO(gzip.open(path, "rt", encoding="utf-8").read())))
    head, body = rows[0], rows[1:]
    for r in body:
        fix(head, r)
    buf = io.StringIO()
    csv.writer(buf).writerows([head] + body)
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8", compresslevel=9) as f:
        f.write(buf.getvalue())
    tmp.replace(path)


def run(site: Path) -> int:
    """바꾼 파일 수. 이미 맞으면 0. 도중에 실패하면 작업이 멈추고 게시되지 않으므로 반쯤 바뀐 장부는 남지 않는다."""
    base, d = Path(site) / "ledger", round(cost_of(site) - COST, 6)
    if not d:
        return 0

    def bo(head: list, r: list) -> None:
        for i, k in enumerate(head):
            if k.startswith("ret") and r[i] != "":
                r[i] = str(round(float(r[i]) + d, 2))

    def bx(head: list, r: list) -> None:
        risk = r[head.index("risk_pct")]
        for i, k in enumerate(head):
            if risk == "" or r[i] == "":
                continue
            if k.endswith("_pnl"):
                r[i] = str(round(float(r[i]) + d, 2))
            elif k.endswith("_R"):
                r[i] = str(round(float(r[i]) + d / float(risk), 3))
    todo = [(p, f) for sub, f in (("bo", bo), ("bx", bx)) for p in sorted((base / sub).glob("*.csv.gz"))]
    for p, f in todo:
        _edit(p, f)
    mark(site)
    return len(todo)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="site")
    print(run(Path(ap.parse_args().site)))
