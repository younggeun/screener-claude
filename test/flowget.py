"""종목별 하루 수급(한투 확정치, 백만원)을 2016년부터 한 번 받아 릴리스에 둔다. 끊겨도 받은 묶음(part)부터 이어 받는다.

  python -u test/flowget.py 320     # 분. 다 받으면 flow11y.npz 로 합친다
받는 것: 20일 평균 거래대금이 코스피 100억·코스닥 30억(시장 모르면 30억) 이상인 날과 그 앞 20거래일이 든 30거래일 묶음.
flow11y.npz: codes(종목코드), code(번호), date(20260630), close foreign inst pension invtrust securities pe. 외국인·기관이 모두 0인 날도 있음.
"""
import gzip
import hashlib
import json
import os
import pickle
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

TAG, REPO = "data-flow-2026-12-28", os.environ.get("GITHUB_REPOSITORY", "")
COLS = {"close": "close", "foreign": "foreign_amt", "inst": "inst_amt", "pension": "pension_fund_amt", "invtrust": "invtrust_amt",
        "securities": "securities_amt", "pe": "pe_fund_amt"}
W = Path("fl")
STEP = 4000


def gh(*a, check=True):
    for i in range(4):
        r = subprocess.run(["gh", *a, "--repo", REPO], capture_output=True, text=True)
        if r.returncode == 0 or not check:
            return r
        time.sleep(10 * (i + 1))
    raise RuntimeError(r.stderr[:300])


def todo(bars, mp):
    cal = bars["005930"].index
    tv = pd.DataFrame({k: (v.close * v.volume).rolling(20).mean() for k, v in bars.items()}).reindex(cal) / 1e8
    liq = tv.ge(pd.Series({k: 100 if k in mp and mp[k][2] == 0 else 30 for k in tv}), axis=1)[cal >= "2016-01-01"]
    near = liq.iloc[::-1].rolling(20, min_periods=1).max().iloc[::-1].astype(bool)
    b = np.arange(len(liq))[::-1] // 30
    end = {i: liq.index[b == i][-1] for i in set(b)}
    hit = near.groupby(b).any().stack()
    return sorted(((k, int(end[i].strftime("%Y%m%d"))) for i, k in hit[hit].index), key=lambda x: (-x[1], x[0]))


def pack(f, got):
    """got: {(코드, 묶음 끝날): 표}. 빈 표도 '받음'으로 남긴다."""
    rows = [(k, d) for (k, _), v in got.items() for d in [v] if len(v)]
    a = {"done": np.array([f"{k}:{e}" for k, e in got])}
    a["code"] = np.concatenate([np.full(len(v), k) for k, v in rows]) if rows else np.array([], "U6")
    a["date"] = np.concatenate([v.index.strftime("%Y%m%d").astype(int) for _, v in rows]).astype("int32") if rows else np.array([], "int32")
    for n, c in COLS.items():
        a[n] = np.concatenate([(v[c] if c in v else pd.Series(0, v.index)).fillna(0).to_numpy() for _, v in rows]).round().astype("int32") if rows else np.array([], "int32")
    np.savez_compressed(f, **a)


def merge(parts, f):
    P = [np.load(p) for p in parts]
    df = pd.DataFrame({k: np.concatenate([p[k] for p in P]) for k in ("code", "date", *COLS)}).drop_duplicates(["code", "date"]).sort_values(["code", "date"])
    codes, idx = np.unique(df["code"].to_numpy().astype("U6"), return_inverse=True)
    np.savez_compressed(f, codes=codes, code=idx.astype("int16"), date=df["date"].to_numpy(), **{c: df[c].to_numpy() for c in COLS})
    return df


def main(minutes):
    from kis.client import KST, KisClient
    t0 = time.time()
    now = datetime.now(KST)
    stop = min(now + timedelta(minutes=minutes), now.replace(hour=17, minute=30) if now.hour < 20 else now + timedelta(days=9))   # 저녁 스캔 전에 비켜 줌
    W.mkdir(exist_ok=True)
    if gh("release", "view", TAG, check=False).returncode:
        gh("release", "create", TAG, "--title", f"시험용 종목별 수급 {TAG}", "--latest=false", "--target", "main", "--notes",
           "종목별 하루 투자자 순매수 (한투 확정치, 백만원), 2016년부터, 거래가 활발한 때만. 시험용이며 투자 권유 아님. 지우지 않는다.")
    names = [a["name"] for a in json.loads(gh("release", "view", TAG, "--json", "assets").stdout)["assets"]]
    if "flow11y.npz" in names:
        print("이미 다 받음"); return
    if any(n.startswith("part-") for n in names):
        gh("release", "download", TAG, "-p", "part-*.npz", "-D", str(W), "--clobber")
    done = {x for p in W.glob("part-*.npz") for x in np.load(p)["done"].tolist()}
    bars = pickle.load(gzip.open("bars11y.pkl.gz", "rb"))
    jobs = [j for j in todo(bars, json.load(open("map.json"))["c"]) if f"{j[0]}:{j[1]}" not in done]
    del bars
    print(f"받아 둔 묶음 {len(done)}, 남은 묶음 {len(jobs)}, 멈출 시각 {stop:%m-%d %H:%M}", flush=True)
    c, fail, row = KisClient(), 0, 0

    def one(j):
        if datetime.now(KST) >= stop:
            return j, None
        try:
            return j, c.investor_detail(j[0], datetime.strptime(str(j[1]), "%Y%m%d").date())
        except Exception as e:  # noqa: BLE001  못 받은 것은 다음 실행에서 다시
            return j, type(e).__name__
    for i in range(0, len(jobs), STEP):
        got = {}
        for s in range(i, min(i + STEP, len(jobs)), 200):
            with ThreadPoolExecutor(4) as ex:
                r = list(ex.map(one, jobs[s:s + 200]))
            bad = [v for _, v in r if isinstance(v, str)]
            fail += len(bad)
            row = row + 1 if len(bad) > 150 else 0
            got.update({j: v for j, v in r if v is not None and not isinstance(v, str)})
            if row >= 3 or datetime.now(KST) >= stop:
                break
        if got:
            f = W / f"part-{time.time():.0f}.npz"
            pack(f, got)
            gh("release", "upload", TAG, str(f))
        print(f"{datetime.now(KST):%H:%M} {min(i + STEP, len(jobs))}/{len(jobs)} 이번 {len(got)} 못 받음 누적 {fail} 한도 거절 {c.rate_hits}", flush=True)
        if row >= 3:
            print("계속 실패해서 멈춤", bad[:3]); sys.exit(1)
        if datetime.now(KST) >= stop:
            break
    parts = sorted(W.glob("part-*.npz"))
    left = {f"{k}:{e}" for k, e in jobs} - {x for p in parts for x in np.load(p)["done"].tolist()}
    if left:
        print(f"## 아직 {len(left)}묶음 남음, {(time.time() - t0) / 60:.0f}분"); return
    f = W / "flow11y.npz"
    d = merge(parts, f)
    (W / "SHA256SUMS").write_text(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}\n")
    gh("release", "upload", TAG, str(f), str(W / "SHA256SUMS"), "--clobber")
    print(f"## 다 받음: {d['code'].nunique()}종목 {len(d)}줄 {d['date'].min()}~{d['date'].max()}, {f.stat().st_size / 1e6:.1f}MB")


if __name__ == "__main__":
    main(int(sys.argv[1]))
