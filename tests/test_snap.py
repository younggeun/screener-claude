import json

import pandas as pd

from screener.scan import snapshot, write_snap


def _df(closes):
    return pd.DataFrame({"close": closes}, index=pd.date_range("2026-12-01", periods=len(closes)))


def test_snapshot_status_priority_and_why(tmp_path):
    live = {"A": _df([100, 110]), "B": _df([50, 50]), "C": _df([10, 9]), "D": _df([5, 5])}
    meta = {k: {"name": k + "사"} for k in live}
    rep = {"date": "2026-12-18", "picks": [{"code": "A"}], "near": [{"code": "B"}], "below": [{"code": "B"}], "watch": []}
    s = snapshot(rep, live, meta, {"A", "B", "C"}, {"C": "오늘 셋업 없음"})
    assert s["c"]["A"][:4] == ["A사", 110.0, 10.0, "P"]
    assert s["c"]["B"][3] == "B"                 # 기준 미달이 다음 순위보다 우선
    assert s["c"]["C"][3:] == ["", "오늘 셋업 없음"]
    assert s["c"]["D"][3] == "L"
    write_snap(tmp_path, s)
    assert json.loads((tmp_path / "snap" / "2026-12-18.json").read_text())["c"]["A"][3] == "P"


def test_write_hist(tmp_path):
    from screener.scan import write_hist
    live = {"A": _df([100, 110, 120]), "B": _df([5.5, 6.0])}
    write_hist(tmp_path, live, "2026-12-03")
    h = json.loads((tmp_path / "snap" / "hist.json").read_text())
    assert h["d"][-1] == "2026-12-03" and h["c"]["A"] == [100, 110, 120] and h["c"]["B"] == [5.5, 6.0, None]
