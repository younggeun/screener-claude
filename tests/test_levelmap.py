import numpy as np
import pandas as pd

from tools import levelmap as L


def _df():
    # 고점 100 → 70 (−30%) → 85 → 67 (−21%) → 80 → 72 (진행 중)
    path = [60, 80, 100, 90, 70, 78, 85, 75, 67, 72, 80, 76, 72]
    c = np.interp(np.linspace(0, len(path) - 1, 70), range(len(path)), path) * 1000
    idx = pd.bdate_range("2026-09-01", periods=len(c))
    return pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e5}, index=idx)


def test_contractions_shrink_and_last_is_open():
    cs = L.contractions(_df())
    assert len(cs) >= 2 and cs[0]["depth"] > cs[1]["depth"]
    assert cs[-1]["open"]


def test_volume_profile_order():
    vp = L.volume_profile(_df())
    assert vp["val"] <= vp["poc"] <= vp["vah"]


def test_render_static_svg():
    d = _df()
    svg = L.render(d, [(85000, "저항", "res")], "가나", "000001", "2026-12-18", "KIS", index=d[["close"]] * 0 + 5000, bars=70)
    assert svg.startswith("<svg") and "<script" not in svg and "T1" in svg and "RS선" in svg and "POC" in svg
    assert "거래량" in svg and "10일선" in svg
    assert L.nice_step(43000) in (5000, 10000)
