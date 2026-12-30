"""상장일을 어디서 받을 수 있나: fdr KRX-DESC / KRX 목록의 칸 확인. 한투 조회 없음."""
import time, FinanceDataReader as f
for k in ("KRX", "KRX-DESC"):
    t = time.time()
    try:
        d = f.StockListing(k); print("##", k, len(d), d.columns.tolist(), round(time.time() - t, 1), "초")
        for c in ("0091L0", "476830", "035890", "068790", "004380", "271160", "0220W0", "0126Z0", "0158J0", "298000", "408470"):
            r = d[d["Code"] == c]
            print("##", c, r[[x for x in ("Name", "ListingDate") if x in r]].values.tolist())
        if "ListingDate" in d: print("## 빈 값", int(d["ListingDate"].isna().sum()), "가장 최근", d["ListingDate"].max(), d["ListingDate"].dtype)
    except Exception as e: print("##", k, "실패", repr(e)[:200])
