import pandas as pd
import pytest

from screener import breakouts, exit_backfill, exits
from tools import bo_stats


@pytest.mark.parametrize("nightly", [True, False])
@pytest.mark.parametrize("partial_file", [True, False])
def test_missing_exit_retries(tmp_path, monkeypatch, nightly, partial_file):
    base = tmp_path / "ledger"
    date = "2025-01-01"
    name = f"{date}.csv.gz"
    codes = ["000001", "000002"]
    breakouts.write(base / "bf" / name, ["code", "setup", "stop"],
                    [[code, "test", 95] for code in codes])
    dest = base / "bx" / name
    if partial_file:
        # A cancelled entry counts as a completed result even without rule values.
        saved = exits.row(date, codes[0], "test", {"cancel": True, "entry": 90})
        breakouts.write(dest, exits.COLS, [saved])
    bars = pd.DataFrame(100.0, index=pd.bdate_range(date, periods=61),
                        columns=["open", "high", "low", "close"])
    available = {codes[0]: bars}
    monkeypatch.setattr(exit_backfill.data, "bars_bundle", lambda *args: available)

    def run():
        if nightly:
            return len(exits.exits_for(base, available))
        return exit_backfill.run(tmp_path, 61)["dates"]

    assert run() == 0
    assert dest.exists() == partial_file
    available[codes[1]] = bars
    assert run() == 1
    results = breakouts.read(dest)
    assert [r["code"] for r in results] == codes
    if partial_file:
        assert results[0]["risk_pct"] == ""
    assert run() == 0


@pytest.mark.parametrize("risk,ret", [(None, None), (5.0, 1.0), (5.0, -1.0)])
def test_exit_report_with_empty_samples(risk, ret, capsys):
    row = dict(date="2025-01-01", code="000001", pivot=100, risk_pct=risk,
               status="C", dropped=0, regime="test")
    for rule in exits.RULES:
        row.update({f"{rule}_R": ret, f"{rule}_pnl": ret, f"{rule}_hold": 1})
    report = bo_stats.exits_report(pd.DataFrame([row]))
    bo_stats.show_exits(report)
    output = capsys.readouterr().out
    if risk is None:
        assert report == {}
        assert "청산 비교 결과 없음" in output
    else:
        main = report["sets"]["전체 돌파"]["main"]
        assert main["early"] is None
        assert main["late"] == ret
        assert "—" in output
