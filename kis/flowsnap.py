"""장 마감 후 외국인·기관 순매수/순매도 상위를 날짜별 JSON으로 저장.

순위 API 는 장중 가집계뿐이라 방향이 반대로 나오기도 한다 (12/24 현대차 외국인 +286억 → 확정 −46억).
그래서 가집계 상위에 든 종목을 종목별 투자자 매매(확정치)로 다시 받아 금액·순위를 새로 매긴다 (finalize).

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
SUB = {"pension": "pension_fund_amt", "invtrust": "invtrust_amt", "securities": "securities_amt"}   # 순위 API 에 없어 확정치로만 만드는 주체
COL = {"foreign": "foreign_amt", "inst": "inst_amt", **SUB}
SIDE = {"buy": "0", "sell": "1"}
MARKET = {"KOSPI": "0001", "KOSDAQ": "1001"}


def key(who: str, side: str, market: str) -> str:
    return f"{who}_{side}_{market}"


CUM_DAYS = 5
CUM_TOP = 20
WIDE = 200    # 12/17~24 확정치로 재 보니 상위 10위 99%, 20위 97%↑ 이 후보 안 (한투 초당 2건이라 +2분쯤)


def wide(out: Path) -> dict:
    """시장별 시총 상위 WIDE 종목 (snap/map.json). 연기금은 사고 금융투자는 팔아 기관 합계 순위에 안 드는 종목을 잡는다."""
    cand: dict = {m: {} for m in MARKET}
    try:
        mp = json.loads((out / "snap" / "map.json").read_text())["c"]
        last = max((out / "snap").glob("2*.json"))
        names = json.loads(last.read_text())["c"]
    except (OSError, ValueError, KeyError):
        return cand
    for i, m in enumerate(MARKET):
        ks = sorted((k for k, v in mp.items() if v[2] == i and k in names), key=lambda k: -(mp[k][1] or 0))[:WIDE]
        cand[m] = {k: (names[k][0], 0) for k in ks}
    return cand


def merged(a: dict, b: dict) -> dict:
    return {m: {**(b.get(m) or {}), **(a.get(m) or {})} for m in MARKET}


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


TOP = 30
PART = ("securities_amt", "invtrust_amt", "pe_fund_amt", "pension_fund_amt", "insurance_amt", "bank_amt", "corp_amt")   # 세부 주체


def finalize(c, lists: dict, day: str, cand: dict | None = None) -> tuple[dict, int, int]:
    """가집계 순위 → 확정치 순위. (새 lists, 확정 종목 수, 확정치를 못 받아 가집계로 남은 종목 수).
    후보 = 그날 네 순위에 든 종목 + cand (최근 며칠 순매수 상위 + 시총 상위)."""
    out, n_ok, n_est = {}, 0, 0
    for m in MARKET:
        pool = {}
        for w in WHO:
            for s in SIDE:
                for r in lists.get(key(w, s, m)) or []:
                    if r.get("code"):
                        pool.setdefault(r["code"], r)
        extra = {k: {"code": k, "name": v[0]} for k, v in ((cand or {}).get(m) or {}).items() if k not in pool}

        def one(r):
            try:
                df = c.investor(r["code"])
            except Exception:  # noqa: BLE001  한 종목이 실패해도 나머지는 확정치로
                return None
            d = df[df.index == day]
            if not len(d) or not (d["foreign_amt"].fillna(0).iloc[0] or d["inst_amt"].fillna(0).iloc[0]):
                return None
            x, prev = d.iloc[0], df[df.index < day]["close"].dropna()
            new = {k: v for k, v in r.items() if k not in PART and k != "est"}
            for k in ("foreign_qty", "inst_qty", "foreign_amt", "inst_amt"):
                new[k] = float(x[k]) if x[k] == x[k] else 0.0
            new.update({k: float(x[k]) for k in PART if k in x and x[k] == x[k]})     # 세부 주체도 확정치만
            new["price"] = float(x["close"])
            if "change_pct" in x and x["change_pct"] == x["change_pct"]:
                new["change_pct"] = float(x["change_pct"])
            elif len(prev) and prev.iloc[-1]:
                new["change_pct"] = round((new["price"] / float(prev.iloc[-1]) - 1) * 100, 2)
            return new
        with ThreadPoolExecutor(4) as ex:
            got = list(ex.map(one, list(pool.values()) + list(extra.values())))
        base = [g or {**r, "est": True} for g, r in zip(got, pool.values())]
        n_est += sum(1 for r in base if r.get("est"))
        rows = base + [g for g in got[len(pool):] if g]
        n_ok += sum(1 for r in rows if not r.get("est"))
        for w, col in COL.items():
            ok = [r for r in rows if not (w in SUB and r.get("est"))]            # 세부 주체는 확정치만
            for s in SIDE:
                sg = 1 if s == "buy" else -1
                L = sorted((r for r in ok if (r.get(col) or 0) * sg > 0), key=lambda r: -r[col] * sg)[:TOP]
                out[key(w, s, m)] = [{**r, "rank": i + 1} for i, r in enumerate(L)]
    return out, n_ok, n_est


def basis(n_ok: int, n_est: int) -> str:
    if not n_ok:
        return "장 마감 후 가집계 (금액 백만원, 순매수 금액 기준 상위 30)"
    return "확정치 (금액 백만원, 가집계 상위와 시총 상위 종목을 종목별 확정치로 다시 매긴 상위 30)" + (
        f". est 표시 {n_est}종목은 가집계" if n_est else "")


class Once:
    """종목별 투자자 매매를 한 번만 받는다 (당일 순위와 5일 누적이 같은 값을 씀).
    투신·연기금까지 나눠 주는 자료를 먼저 쓰고, 거기에 그날 값이 없으면 합계만 있는 자료로."""

    def __init__(self, c, day: str):
        self.c, self.day, self.got = c, dt.date.fromisoformat(day), {}
        self.hit = self.miss = 0

    def investor(self, code):
        if code not in self.got:
            self.got[code] = self._fetch(code)
        return self.got[code]

    def _fetch(self, code):
        if self.hit or self.miss < 8:                # 세부 자료가 아직 안 나온 날이면 몇 번 만에 그만 묻기
            try:
                d = self.c.investor_detail(code, self.day)
                if d[d.index == str(self.day)][["foreign_amt", "inst_amt"]].fillna(0).to_numpy().any():
                    self.hit += 1
                    return d
            except Exception:  # noqa: BLE001  아래 합계 자료로
                pass
            self.miss += 1
        return self.c.investor(code)


def cumulative(c: KisClient, cand: dict, day: str | None = None) -> dict:
    """후보 종목마다 투자자별 매매(일별 확정치)로 최근 5거래일 외국인·기관 순매수 금액 합 (백만원)."""
    def one(code):
        try:
            df = c.investor(code)
        except KisError:
            return code, None
        df = df[df.index <= day] if day else df
        d = df[(df["foreign_amt"].fillna(0) != 0) | (df["inst_amt"].fillna(0) != 0)].tail(CUM_DAYS)
        if len(d) < CUM_DAYS:
            return code, None
        return code, {**{col: float(d[col].sum()) for col in COL.values() if col in d and d[col].notna().all()},
                      "from": d.index[0].strftime("%Y-%m-%d"), "to": d.index[-1].strftime("%Y-%m-%d"),
                      "close": float(d["close"].iloc[-1]) if "close" in d else None}
    out, span = {}, set()
    for m, cs in cand.items():
        with ThreadPoolExecutor(4) as ex:
            got = dict(ex.map(one, list(cs)))
        rows = [{"code": k, "name": cs[k][0], "days_in_top": cs[k][1], **v} for k, v in got.items() if v]
        span |= {(r["from"], r["to"]) for r in rows}
        for w, col in COL.items():
            top = sorted((r for r in rows if r.get(col, 0) > 0), key=lambda r: -r[col])[:CUM_TOP]
            out[f"{w}_{m}"] = [{k: r[k] for k in ("code", "name", *COL.values(), "close", "days_in_top") if k in r}
                               for r in top]
    frm, to = (max(span, key=lambda x: x[1]) if span else (None, None))
    return {"days": CUM_DAYS, "from": frm, "to": to, "lists": out,
            "basis": f"최근 {CUM_DAYS}거래일 순매수 금액 합 (백만원, 투자자별 매매 확정치). 후보는 그 기간 일별 순매수 상위에 든 종목 + 시총 상위"}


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
    c, n_ok, n_est = Once(c, today), 0, 0
    try:
        new, n_ok, n_est = finalize(c, lists, today, merged(candidates(out, today, lists), wide(out)))
        if n_ok:
            lists = new
    except Exception as e:  # noqa: BLE001  실패하면 가집계 그대로
        print(f"[flowsnap] 확정치 실패: {type(e).__name__}")
    try:
        cum = cumulative(c, merged(candidates(out, today, lists), wide(out)), today)
    except Exception as e:  # noqa: BLE001  누적은 보조라 실패해도 오늘 순위는 저장
        print(f"[flowsnap] 5일 누적 실패: {type(e).__name__}: {e}")
        cum = None
    snap = {"date": today, "captured_at": dt.datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
            "basis": basis(n_ok, n_est), "final": bool(n_ok), "lists": lists, "errors": errors,
            "cum5": cum}
    (d / f"{today}.json").write_text(json.dumps(snap, ensure_ascii=False))
    try:
        ds = json.loads((d / "dates.json").read_text())
    except (OSError, ValueError):
        ds = []
    ds = sorted(set(ds) | {today}, reverse=True)
    (d / "dates.json").write_text(json.dumps(ds))
    print(f"[flowsnap] {today} 저장: {sum(len(v) for v in lists.values())}행, 확정 {n_ok}종목·가집계 {n_est}종목, 오류 {len(errors)}"
          + (f", 5일 누적 {cum['from']}~{cum['to']} " + ", ".join(f"{k} {len(v)}" for k, v in cum["lists"].items()) if cum else ""))
    try:                                                    # 분위기·시장 수급·연속 매수. 위에서 받은 종목별 확정치를 그대로 씀
        from . import moodsnap
        names = {k: v[0] for m in merged(candidates(out, today, lists), wide(out)).values() for k, v in m.items()}
        names.update({r["code"]: r.get("name") for L in lists.values() for r in L if r.get("code")})
        print(moodsnap.daily(out, c, names, today))
    except Exception as e:  # noqa: BLE001  실패해도 수급 순위는 이미 저장됨
        print(f"[moodsnap] 실패: {type(e).__name__}: {e}")
    try:                                                    # 종목별 하루 수급 쌓기 (받아 둔 것만)
        from . import invsnap
        print(invsnap.save(out, c.got, today))
    except Exception as e:  # noqa: BLE001
        print(f"[invsnap] 실패: {type(e).__name__}: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
