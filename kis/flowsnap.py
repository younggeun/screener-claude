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

from concurrent.futures import ThreadPoolExecutor

from .client import KST, KisClient, KisError

WHO = {"foreign": "1", "inst": "2"}
SIDE = {"buy": "0", "sell": "1"}
MARKET = {"KOSPI": "0001", "KOSDAQ": "1001"}


def key(who: str, side: str, market: str) -> str:
    return f"{who}_{side}_{market}"


CUM_DAYS = 5
CUM_TOP = 20


def candidates(out: Path, today: str, lists: dict) -> dict:
    """시장별 후보 종목: 오늘과 최근 저장분(최대 4일)의 외국인·기관 순매수 상위에 한 번이라도 든 종목.
    {시장: {코드: (이름, 상위에 든 날 수)}}"""
    snaps = [lists]
    try:
        ds = [d for d in json.loads((out / "flows" / "dates.json").read_text()) if d < today][:CUM_DAYS - 1]
    except (OSError, ValueError):
        ds = []
    for d in ds:
        try:
            snaps.append(json.loads((out / "flows" / f"{d}.json").read_text()).get("lists") or {})
        except (OSError, ValueError):
            pass
    cand: dict = {m: {} for m in MARKET}
    for L in snaps:
        for m in MARKET:
            seen = set()
            for w in WHO:
                for r in L.get(key(w, "buy", m)) or []:
                    if r.get("code") and r["code"] not in seen:
                        seen.add(r["code"])
                        name, n = cand[m].get(r["code"], (r.get("name"), 0))
                        cand[m][r["code"]] = (name, n + 1)
    return cand


def cumulative(c: KisClient, cand: dict) -> dict:
    """후보 종목마다 투자자별 매매(일별 확정치)로 최근 5거래일 외국인·기관 순매수 금액 합 (백만원)."""
    def one(code):
        try:
            df = c.investor(code)
        except KisError:
            return code, None
        d = df[(df["foreign_amt"].fillna(0) != 0) | (df["inst_amt"].fillna(0) != 0)].tail(CUM_DAYS)
        if len(d) < CUM_DAYS:
            return code, None
        return code, {"foreign_amt": float(d["foreign_amt"].sum()), "inst_amt": float(d["inst_amt"].sum()),
                      "from": d.index[0].strftime("%Y-%m-%d"), "to": d.index[-1].strftime("%Y-%m-%d"),
                      "close": float(d["close"].iloc[-1]) if "close" in d else None}
    out, span = {}, set()
    for m, cs in cand.items():
        with ThreadPoolExecutor(4) as ex:
            got = dict(ex.map(one, list(cs)))
        rows = [{"code": k, "name": cs[k][0], "days_in_top": cs[k][1], **v} for k, v in got.items() if v]
        span |= {(r["from"], r["to"]) for r in rows}
        for w in WHO:
            col = f"{w}_amt"
            top = sorted((r for r in rows if r[col] > 0), key=lambda r: -r[col])[:CUM_TOP]
            out[f"{w}_{m}"] = [{k: r[k] for k in ("code", "name", "foreign_amt", "inst_amt", "close", "days_in_top")}
                               for r in top]
    frm, to = (max(span, key=lambda x: x[1]) if span else (None, None))
    return {"days": CUM_DAYS, "from": frm, "to": to, "lists": out,
            "basis": f"최근 {CUM_DAYS}거래일 순매수 금액 합 (백만원, 투자자별 매매 확정치). 후보는 그 기간 일별 순매수 상위에 든 종목"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site")
    ap.add_argument("--force", action="store_true", help="오늘 스캔이 없어도 저장")
    a = ap.parse_args(argv)
    out = Path(a.out)
    from screener.day import label
    today = label()  # 자정 넘어 늦게 돈 예약이면 전날 장 날짜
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
    try:
        cum = cumulative(c, candidates(out, today, lists))
    except Exception as e:  # noqa: BLE001  누적은 보조라 실패해도 오늘 순위는 저장
        print(f"[flowsnap] 5일 누적 실패: {type(e).__name__}: {e}")
        cum = None
    snap = {"date": today, "captured_at": dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
            "basis": "장 마감 후 가집계 (금액 백만원, 순매수 금액 기준 상위 30)", "lists": lists, "errors": errors,
            "cum5": cum}
    (d / f"{today}.json").write_text(json.dumps(snap, ensure_ascii=False))
    try:
        ds = json.loads((d / "dates.json").read_text())
    except (OSError, ValueError):
        ds = []
    ds = sorted(set(ds) | {today}, reverse=True)
    (d / "dates.json").write_text(json.dumps(ds))
    print(f"[flowsnap] {today} 저장: {sum(len(v) for v in lists.values())}행, 오류 {len(errors)}"
          + (f", 5일 누적 {cum['from']}~{cum['to']} " + ", ".join(f"{k} {len(v)}" for k, v in cum["lists"].items()) if cum else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
