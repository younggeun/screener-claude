"""영문 코드 종목이 있었다면 흐름에 들어오는지 (날마다의 값, 네이버 일봉)."""
from screener import data as D
from screener import wide as W

u = D.universe()
x = u[~u.code.str.isdigit()]
print("## 목록", len(u), "영문", len(x))
for r in x.itertuples():
    try:
        d = D._ohlcv_naver(r.code, 300)
    except TypeError:
        d = D._ohlcv_naver(r.code)
    except Exception as e:
        print("## 실패", r.code, repr(e)[:80]); continue
    tv = (d.close * d.volume).rolling(20).mean() / 1e8
    f = W.flags(*(d[k].to_numpy(float) for k in ("high", "low", "close", "volume")))
    f.index = d.index
    big = tv >= (100 if r.market == "KOSPI" else 30)
    on = f.on & big
    if big.iloc[-1] or on.any() or r.code == "0126Z0":
        print("##", r.code, r.name, r.market, len(d), "거래대금", round(tv.iloc[-1]), "| 흐름", [str(i)[5:10] for i in d.index[on]][-12:])
    if r.code == "0126Z0":
        print("## 최근", [(str(i)[5:10], int(a), int(b), round(t)) for i, a, b, t in zip(d.index[-45::3], d.low[-45::3], d.close[-45::3], tv[-45::3])], "조건", f.tail(3).to_dict("records"), float(d.high.iloc[f.p.iloc[-1]]), float(d.low.iloc[f.a.iloc[-1]]))
