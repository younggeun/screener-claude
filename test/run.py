"""종목 목록에서 무엇이 왜 빠지나 (읽기만)."""
import subprocess, sys, re, gzip, pickle
subprocess.run("git fetch -q origin claude/regular-close && git worktree add -q /tmp/rc FETCH_HEAD", shell=True, check=True)
sys.path.insert(0, "/tmp/rc")
import pandas as pd, FinanceDataReader as fdr
from screener import data, config as C
df = fdr.StockListing("KRX"); df["조"] = (pd.to_numeric(df["Marcap"], errors="coerce") / 1e12).round(2)
print("## 시장", df["Market"].value_counts(dropna=False).to_dict())
m = df[df["Market"] != "KONEX"]; bad = ("스팩", "SPAC", "리츠", "ETN", "인프라")
code_ok = m["Code"].map(lambda c: bool(re.fullmatch(r"[0-9A-Z]{5}0", c)))
print("## 코드로 빠짐(우선주 등)", int((~code_ok).sum()), m[~code_ok].nlargest(6, "조")[["Code", "Name"]].values.tolist())
for b in bad:
    x = m[code_ok & m["Name"].str.contains(b)]
    print(f"## 이름 '{b}'", len(x), x.sort_values("조", ascending=False)[["Code", "Name", "Market", "조"]].values.tolist()[:40 if b != "스팩" else 6])
x = m[code_ok & m["Name"].str.contains("스팩") & ~m["Name"].str.contains(r"스팩\d*호|\d+호스팩|호스팩|스팩\d+", regex=True)]; print("## 스팩 같지 않은 스팩", x[["Code", "Name"]].values.tolist())
g = m[m["Market"] == "KOSDAQ GLOBAL"]; print("## 글로벌 시총 합", g["조"].sum(), "코스닥 전체", m[m["Market"].str.startswith("KOSDAQ")]["조"].sum())
px = pickle.load(gzip.open("cache/ohlcv-krx.pkl.gz")); uni = data.universe()
miss = uni[~uni["code"].isin(px)]; print("## 일봉이 없는 종목", len(miss), miss.sort_values("mcap_eok", ascending=False)[["code", "name", "market", "mcap_eok"]].values.tolist()[:40])
short = [(r.code, r.name, len(px[r.code])) for r in uni.sort_values("mcap_eok", ascending=False).itertuples() if r.code in px and len(px[r.code]) < C.MIN_CANDLES]
print("## 봉이 모자란 종목", len(short), "기준", C.MIN_CANDLES, short[:15])
old = [(r.code, r.name, str(px[r.code].index[-1].date())) for r in uni.itertuples() if r.code in px and px[r.code].index[-1] < pd.Timestamp("2026-12-24")]
print("## 거래 멈춘 종목", len(old), old[:8])
