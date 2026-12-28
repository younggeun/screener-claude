"""코드에 영문이 든 상장 종목 (0126Z0 등): 네이버 목록·일봉이 되는지."""
import re

from screener import data as D

old = D._is_common_stock
seen = []
D._is_common_stock = lambda c, n: seen.append((c, n)) or old(c, n)
u = D.universe()
print("## 지금 거르기 뒤", len(u), "본 것", len(seen))
x = [(c, n) for c, n in seen if not c.isdigit()]
bad = ("스팩", "SPAC", "리츠", "ETN", "인프라")
print("## 영문 코드", len(x))
ok = [(c, n) for c, n in x if re.fullmatch(r"[0-9A-Z]{5}0", c) and not any(b in n for b in bad)]
print("## 들어올 것", len(ok), ok)
print("## 빠질 것", [y for y in x if y not in ok][:60])
fn = next(getattr(D, n) for n in ("daily", "ohlcv", "history", "bars") if hasattr(D, n)) if any(hasattr(D, n) for n in ("daily", "ohlcv", "history", "bars")) else None
print("## 함수", [n for n in dir(D) if not n.startswith("__")])
if fn:
    for c in ("0126Z0", "0009K0"):
        try:
            d = fn(c); print("##", c, len(d), d.tail(1).to_dict("records"))
        except Exception as e:
            print("##", c, repr(e)[:200])
