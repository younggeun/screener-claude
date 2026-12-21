"""신호 기록 읽기: 재료(ledger/f)와 결과(ledger/o)를 한 표로.

  python -m tools.ledger                  # origin/gh-pages 에서 읽어 판정별 결과 비교
  python -m tools.ledger --dir site       # 로컬 폴더에서

다른 분석은 load() 로 받은 DataFrame 으로 바로 (재료 숫자로 새 규칙을 다시 판정해 비교).
"""
from __future__ import annotations

import argparse
import gzip
import io
import subprocess
from pathlib import Path

import pandas as pd

ST = {"P": "픽", "W": "관심", "N": "다음 순위", "B": "기준 미달", "": "목록 밖", "L": "거래대금 부족", "?": "판정 없음"}


def _git_files(ref: str, sub: str) -> dict:
    ls = subprocess.run(["git", "ls-tree", "--name-only", f"{ref}:ledger/{sub}"], capture_output=True, text=True)
    out = {}
    for n in ls.stdout.split():
        b = subprocess.run(["git", "show", f"{ref}:ledger/{sub}/{n}"], capture_output=True).stdout
        out[n[:10]] = b
    return out


def _read(raw: dict) -> pd.DataFrame:
    fr = [pd.read_csv(io.BytesIO(gzip.decompress(b)), dtype={"code": str, "status": str}, keep_default_na=False,
                      na_values=[""]) for b in raw.values()]
    return pd.concat(fr, ignore_index=True) if fr else pd.DataFrame()


def load(src: str = "origin/gh-pages") -> pd.DataFrame:
    if Path(src).is_dir():
        raw = lambda s: {p.name[:10]: p.read_bytes() for p in sorted((Path(src) / "ledger" / s).glob("*.csv.gz"))}  # noqa: E731
        f, o = _read(raw("f")), _read(raw("o"))
    else:
        f, o = _read(_git_files(src, "f")), _read(_git_files(src, "o"))
    if f.empty:
        return f
    f["status"] = f["status"].fillna("")
    return f.merge(o, on=["date", "code"], how="left") if not o.empty else f


def by_status(df: pd.DataFrame, h: str = "r10") -> pd.DataFrame:
    d = df.dropna(subset=[h])
    g = d.groupby("status")[h]
    t = pd.DataFrame({"n": g.size(), "평균": g.mean().round(2), "중앙": g.median().round(2),
                      "오른 비율%": (g.apply(lambda s: (s > 0).mean()) * 100).round(1)})
    t.index = [ST.get(i, i) for i in t.index]
    return t


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="origin/gh-pages")
    ap.add_argument("--h", default="r10")
    a = ap.parse_args()
    df = load(a.dir)
    if df.empty:
        print("기록 없음"); return
    print(f"재료 {df['date'].nunique()}일 · {len(df)}줄 · 결과 있는 날 {df.dropna(subset=['r20'])['date'].nunique() if 'r20' in df else 0}일")
    if a.h in df:
        print(by_status(df, a.h).to_string())


if __name__ == "__main__":
    main()
