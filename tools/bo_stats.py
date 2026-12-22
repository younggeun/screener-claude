"""돌파 장부 분석: 어떤 조건의 돌파가 기준선을 지켰고, 손절보다 2R에 먼저 닿았나.

  python -m tools.bo_stats --src site            # 표로 출력 + site/breakouts.json
  python -m tools.bo_stats --src origin/gh-pages # git에서 바로 읽기

세는 방법
- 같은 날 같은 종목이 셋업 둘로 돌파하면 한 번 (기준선이 가장 높은 셋업). 셋업별 표만 셋업마다 셈.
- 같은 종목이 14일 안에 다시 돌파하면 앞 신호에 묶어 한 번만 (연속 돌파로 부풀지 않게).
- 진입 취소(다음 날 시가가 손절 이하)는 승률 분모에서 뺌.
- 표본 30건 미만은 '적음'. 기간을 반으로 나눠 앞(찾기)·뒤(확인) 승률을 따로 보여 준다.
"""
from __future__ import annotations

import argparse
import gzip
import io
import json
import subprocess
from pathlib import Path

import pandas as pd

MIN_N = 30


def _read_dir(src: str, sub: str) -> pd.DataFrame:
    p = Path(src)
    frames = []
    if p.exists():
        for f in sorted((p / "ledger" / sub).glob("*.csv.gz")):
            frames.append(pd.read_csv(f, dtype={"code": str}))
    else:
        names = subprocess.run(["git", "ls-tree", "--name-only", f"{src}:ledger/{sub}"], capture_output=True,
                               text=True).stdout.split()
        for n in names:
            b = subprocess.run(["git", "show", f"{src}:ledger/{sub}/{n}"], capture_output=True).stdout
            frames.append(pd.read_csv(io.BytesIO(gzip.decompress(b)), dtype={"code": str}))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def load(src: str) -> pd.DataFrame:
    f, o = _read_dir(src, "bf"), _read_dir(src, "bo")
    if f.empty or o.empty:
        return pd.DataFrame()
    return f.merge(o, on=["date", "code", "setup"], how="inner")


def dedupe(t: pd.DataFrame, gap_days: int = 14) -> pd.DataFrame:
    t = t.sort_values(["code", "date", "pivot"], ascending=[True, True, False]).drop_duplicates(["date", "code"])
    keep, last = [], {}
    for i, r in t.iterrows():
        d = pd.Timestamp(r["date"])
        if r["code"] in last and (d - last[r["code"]]).days <= gap_days:
            continue
        last[r["code"]] = d
        keep.append(i)
    return t.loc[keep]


def stat(t: pd.DataFrame) -> dict:
    t = t[t["cancel"] == 0]
    n = len(t)
    if not n:
        return {"n": 0}
    first = t["first"].fillna("")
    return {"n": n, "low": n < MIN_N,
            "hold5": round(float(t["hold5"].mean() * 100), 1), "hold20": round(float(t["hold20"].mean() * 100), 1),
            "fail3": round(float((t["fail_day"].fillna(99) <= 3).mean() * 100), 1),
            "win2r": round(float((first == "2R").mean() * 100), 1), "stop": round(float((first == "손절").mean() * 100), 1),
            "ret20": round(float(t["ret20"].mean()), 2), "plus20": round(float((t["ret20"] > 0).mean() * 100), 1)}


def bins(t: pd.DataFrame) -> dict[str, pd.Series]:
    cut = lambda s, b, l: pd.cut(pd.to_numeric(s, errors="coerce"), b, labels=l, right=False).astype(str)  # noqa: E731
    return {
        "거래량 배수": cut(t["vol_x"], [0, 1.5, 2, 3, 99], ["<1.5배", "1.5~2배", "2~3배", "3배+"]),
        "RS": cut(t["rs"], [0, 70, 80, 90, 101], ["<70", "70~79", "80~89", "90+"]),
        "트렌드 템플릿": cut(t["tt"], [0, 7, 8, 9], ["6 이하", "7", "8"]),
        "기준선 위 거리": cut(t["gap_pct"], [-99, 1, 3, 5, 999], ["<1%", "1~3%", "3~5%", "5%+"]),
        "손절폭": cut(t["stop_pct"], [-99, 3, 5, 8, 999], ["<3%", "3~5%", "5~8%", "8%+"]),
        "52주 고점 대비": cut(t["from_high"], [-999, -25, -10, -3, 999], ["−25% 밑", "−25~−10%", "−10~−3%", "−3% 안"]),
        "주도주": t["leader"].map({1: "주도주", 0: "아님", 1.0: "주도주", 0.0: "아님"}).fillna("?"),
        "시장 국면": t["regime"].astype(object).where(t["regime"].notna(), "?").astype(str),
        "그룹 등급": t["group_tier"].astype(object).where(t["group_tier"].notna(), "?").astype(str),
        "시장": t["market"].astype(str),
        "셋업 거르기": t.apply(lambda r: "제외 셋업" if r["dropped"] == 1 else ("통과" if r["status"] in ("C", "P", "W", "N")
                                                                           else "탈락"), axis=1),
    }


def report(t: pd.DataFrame) -> dict:
    if t.empty:
        return {"n": 0}
    raw = t
    t = dedupe(t)
    mid = sorted(t["date"].unique())[len(t["date"].unique()) // 2]
    early, late = t[t["date"] < mid], t[t["date"] >= mid]

    def table(col_series_fn):
        out = []
        for key, g in col_series_fn:
            e, l = early.loc[early.index.intersection(g.index)], late.loc[late.index.intersection(g.index)]
            out.append({"key": key, **stat(g), "early": stat(e).get("win2r"), "late": stat(l).get("win2r"),
                        "early_n": stat(e)["n"], "late_n": stat(l)["n"]})
        return sorted(out, key=lambda x: -x["n"])

    rep = {"period": [str(t["date"].min()), str(t["date"].max())], "split": str(mid),
           "signals_raw": int(len(raw)), "all": stat(t) | {"early": stat(early), "late": stat(late)}, "by": {}}
    for name, s in bins(t).items():
        rep["by"][name] = table((k, g) for k, g in t.groupby(s))
    st = raw[raw["cancel"] == 0]
    rep["by"]["셋업"] = sorted(({"key": k, **stat(g)} for k, g in st.groupby("setup")), key=lambda x: -x["n"])
    return rep


def show(rep: dict) -> None:
    a = rep["all"]
    print(f"기간 {rep['period'][0]} ~ {rep['period'][1]} · 돌파 신호 {rep['signals_raw']}줄 → 묶은 뒤 {a['n']}건 (앞/뒤 나눔 {rep['split']})")
    print(f"전체: 5일 유지 {a['hold5']}% · 20일 유지 {a['hold20']}% · 3일 안 실패 {a['fail3']}% · 2R 먼저 {a['win2r']}% · "
          f"손절 먼저 {a['stop']}% · 20일 평균 {a['ret20']:+.2f}% (앞 {a['early'].get('win2r')}% / 뒤 {a['late'].get('win2r')}%)")
    for name, rows in rep["by"].items():
        print(f"\n[{name}]  n · 20일 유지 · 2R 먼저 (앞/뒤) · 손절 먼저 · 20일 평균")
        for r in rows:
            if not r["n"]:
                continue
            ab = f" ({r.get('early')}/{r.get('late')})" if "early" in r else ""
            print(f"  {r['key']:<12} {r['n']:>5}{' 적음' if r['low'] else '    '} · {r['hold20']:>5}% · {r['win2r']:>5}%{ab}"
                  f" · {r['stop']:>5}% · {r['ret20']:+.2f}%")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="site")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    r = report(load(a.src))
    if r.get("n") == 0:
        print("돌파 장부 결과 없음")
    else:
        show(r)
        if a.json:
            Path(a.json).write_text(json.dumps(r, ensure_ascii=False, default=str))
