import pandas as pd

from kis import sectors
from screener import fundamentals as F
from screener import scan, track


def test_rank_tiers_by_thirds():
    rows = [{"name": f"s{i}", "r1m": i, "r3m": i} for i in range(9)]
    rk = sectors.rank(rows)
    assert rk["s8"]["rank"] == 1 and rk["s8"]["tier"] == "주도"
    assert rk["s0"]["tier"] == "약세" and rk["s4"]["tier"] == "중립"
    assert sum(v["tier"] == "주도" for v in rk.values()) == 3


def test_rank_needs_both_returns():
    assert sectors.rank([{"name": "a", "r1m": 1, "r3m": None}] * 5) == {}


def test_asof_uses_only_past_bars():
    idx = pd.bdate_range("2026-01-01", periods=120)
    up = pd.Series(range(100, 220), index=idx, dtype=float)
    down = pd.Series(range(220, 100, -1), index=idx, dtype=float)
    flat = pd.Series([100.0] * 120, index=idx)
    rk = sectors.asof({"up": up, "down": down, "flat": flat}, idx[80])
    assert rk["up"]["tier"] == "주도" and rk["down"]["tier"] == "약세"


def test_lookup_handles_unknown_sector():
    ctx = {"markets": {"KOSPI": {"금융": {"rank": 2, "of": 20, "tier": "주도", "rel1m": 3.0, "rel3m": 5.0}}},
           "map": {"A": "금융", "B": "없는업종"}}
    assert sectors.lookup(ctx, "A", "KOSPI")["tier"] == "주도"
    assert sectors.lookup(ctx, "B", "KOSPI") == {"name": "없는업종", "tier": None}
    assert sectors.lookup(ctx, "C", "KOSPI") is None
    assert sectors.lookup(None, "A", "KOSPI") is None


def _s(tier):
    return {"tt": [1] * 8, "rs": 90, "rs_line_lead": True, "setups": [{"method": "오닐", "kind": "돌파"}],
            "adr_contracting": True, "vdu": 0.5, "updown_vol": 1.5, "fund": {}, "inst": {},
            "risk": {"stop_pct": 5}, "sector": {"tier": tier} if tier else None}


def test_score_sector_points():
    lead, mid, weak, none = (scan.score(_s(t)) for t in ("주도", "중립", "약세", None))
    assert lead["parts"]["업종(L)"] == 5 and weak["parts"]["업종(L)"] == -5
    assert mid["parts"]["업종(L)"] == 0 and none["parts"]["업종(L)"] == 0
    assert lead["total"] - mid["total"] == 5 and lead["total"] <= 100


def test_kis_annual_eps_skips_estimates():
    est = {"years": ["2023.12", "2024.12", "2025.12", "2026.12E", "2027.12E"],
           "ratios": [[0] * 5, [10000, 20000, 30000, 90000, 99000]]}
    assert F.kis_annual_eps(est) == 50.0          # 2025 대 2024, 추정 연도 무시
    assert F.kis_annual_eps({"years": [], "ratios": []}) is None


def test_kis_trend_drops_intraday_zero_row():
    df = pd.DataFrame({"inst_qty": [1.0] * 20 + [0.0], "foreign_qty": [-2.0] * 20 + [0.0]})
    assert F.kis_trend(df) == {"inst_20d": 20.0, "foreign_20d": -40.0}
    assert F.kis_trend(df.head(5))["inst_20d"] is None


def test_flow_kind():
    assert track.flow_kind({"inst_20d": 1, "foreign_20d": 2}) == "둘 다 순매수"
    assert track.flow_kind({"inst_20d": -1, "foreign_20d": -2}) == "둘 다 순매도"
    assert track.flow_kind({"inst_20d": 1, "foreign_20d": -2}) == "엇갈림"
    assert track.flow_kind(None) == "미확인"
