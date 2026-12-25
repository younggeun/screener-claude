import gzip

from screener import costfix as F
from screener.breakouts import read


def put(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(p, "wt", encoding="utf-8") as f:
        f.write(text)


def test_rewrites_once(tmp_path):
    bo, bx = tmp_path / "ledger/bo/2026-01-02.csv.gz", tmp_path / "ledger/bx/2026-01-02.csv.gz"
    put(bo, "date,code,entry,ret1,ret5,mfe20\n2026-01-02,005930,100,-1.0,,3.0\n")
    put(bx, "date,code,entry,risk_pct,card_pnl,card_R,card_hold\n2026-01-02,005930,100,5.0,-1.0,-0.2,3\n2026-01-02,000660,100,,,,\n")
    assert F.cost_of(tmp_path) == .25 and F.run(tmp_path) == 2
    a, (b, c) = read(bo)[0], read(bx)
    assert (a["code"], a["ret1"], a["ret5"], a["mfe20"]) == ("005930", "-0.95", "", "3.0")
    assert (b["card_pnl"], b["card_R"], b["card_hold"]) == ("-0.95", "-0.19", "3") and c["card_R"] == ""
    assert F.cost_of(tmp_path) == F.COST and F.run(tmp_path) == 0        # 두 번 더하지 않음
    assert read(bo)[0]["ret1"] == "-0.95"


def test_all_code_uses_one_cost():
    from kis_mcp import screener as M
    from screener import backtest, breakouts, exits
    assert {backtest.COST, breakouts.COST, exits.COST, M.COST_PCT} == {F.COST}
