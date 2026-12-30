from screener.fundamentals import parse_earnings, parse_trend


def fin(keys, consensus, rows):
    return {"financeInfo": {"trTitleList": [{"key": k, "isConsensus": "Y" if k in consensus else "N"} for k in keys],
                            "rowList": [{"title": t, "columns": {k: {"value": v} for k, v in zip(keys, vals)}}
                                        for t, vals in rows.items()]}}


def test_earnings_yoy_excludes_consensus():
    q = fin(["202509", "202512", "202603", "202606", "202609", "202612"], {"202612"},
            {"매출액": ["100", "110", "120", "130", "150", "999"], "EPS(원)": ["1,000", "1", "1", "1", "1,500", "9"]})
    a = fin(["202312", "202412", "202512", "202612"], {"202612"}, {"EPS(원)": ["1", "200", "300", "999"]})
    out = parse_earnings(q, a)
    assert out == {"eps_q_yoy": 50.0, "sales_q_yoy": 50.0, "eps_a_yoy": 50.0, "quarter": "2026.09"}


def test_trend_sums_twenty_days():
    rows = [{"organPureBuyQuant": "+1,000", "foreignerPureBuyQuant": "-500"}] * 25
    assert parse_trend(rows) == {"inst_20d": 20000.0, "foreign_20d": -10000.0}
    assert parse_trend([]) == {"inst_20d": None, "foreign_20d": None}


def test_institutions_prefers_kis(monkeypatch):
    """네이버 수급은 저녁 스캔 때 하루 늦다 (2026-12-30 확인) → 한투가 되면 한투, 안 되면 네이버."""
    import pandas as pd
    from screener import fundamentals as F

    class K:
        bad = False

        def investor(self, code):
            if self.bad:
                raise RuntimeError
            return pd.DataFrame({"inst_qty": [10] * 21, "foreign_qty": [-5] * 21, "inst_amt": [200] * 21, "foreign_amt": [-100] * 21})
    k = K()
    monkeypatch.setattr(F, "_kis", lambda: k)
    monkeypatch.setattr(F, "_json", lambda code, path: [{"organPureBuyQuant": "1", "foreignerPureBuyQuant": "2"}] * 20)
    assert F.institutions("1") == {"inst_20d": 200.0, "foreign_20d": -100.0, "inst_amt": 40.0, "foreign_amt": -20.0, "source": "한투"}
    k.bad = True
    assert F.institutions("1") == {"inst_20d": 20, "foreign_20d": 40, "source": "네이버"}
