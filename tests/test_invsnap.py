"""종목별 하루 수급 쌓기."""
import json

import pandas as pd

from kis import invsnap as I

DAYS = pd.to_datetime(["2026-12-23", "2026-12-24", "2026-12-28"])


def df(f, detail=True):
    x = {"close": [100.0] * 3, "foreign_amt": f, "inst_amt": [5.0] * 3}
    return pd.DataFrame(x | ({c: [1.0] * 3 for c in list(I.COLS.values())[3:]} if detail else {}), index=DAYS)


def read(p, d):
    return json.loads((p / "investor" / f"{d}.json").read_text())


def test_fill_then_keep(tmp_path):
    zero = df([0.0] * 3)
    zero["inst_amt"] = [5.0, float("nan"), 0.0]                                       # 24일은 빈 값, 28일은 둘 다 0
    msg = I.save(tmp_path, {"B": df([-7.0, 2, 3], False), "A": df([1.0, 2, 3]), "Z": zero}, "2026-12-24")
    assert "24 2종목 (세부까지 1) · 새 파일 2" in msg and not (tmp_path / "investor/2026-12-28.json").exists()   # 뒷날은 안 씀
    x = read(tmp_path, "2026-12-23")
    assert x["made"] == "2026-12-24" and x["k"][:3] == ["close", "foreign", "inst"]
    assert x["c"] == {"A": [100, 1, 5, 1, 1, 1, 1], "B": [100, -7, 5, None, None, None, None], "Z": [100, 0, 5, 1, 1, 1, 1]}
    # 다음 날: 비어 있던 세부만 고치고, 새로 받은 종목(N)은 지난 파일에 안 더함
    msg = I.save(tmp_path, {"B": df([-7.0, 2, 3]), "A": df([9.0, 9, 3]), "N": df([1.0, 1, 1]), "Z": zero}, "2026-12-28")
    a, b = read(tmp_path, "2026-12-24"), read(tmp_path, "2026-12-28")
    assert a["c"] == {"A": [100, 2, 5, 1, 1, 1, 1], "B": [100, 2, 5, 1, 1, 1, 1]} and a["made"] == "2026-12-24"
    assert set(b["c"]) == {"A", "B", "N"} and b["made"] == "2026-12-28" and "새 파일 1 · 고친 줄 2" in msg
    before = (tmp_path / "investor/2026-12-24.json").read_bytes()
    I.save(tmp_path, {"A": df([8.0, 8, 8])}, "2026-12-28")
    assert before == (tmp_path / "investor/2026-12-24.json").read_bytes() and set(read(tmp_path, "2026-12-28")["c"]) == {"A"}
