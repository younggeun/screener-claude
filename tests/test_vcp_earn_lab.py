import pandas as pd

from tools import vcp_earn_lab as E


def row(code, year, q, acc, now, cum, old, oldcum, dt, filed, fs="CFS"):
    return {"stock_code": code, "fs_div": fs, "account_nm": acc, "thstrm_dt": dt, "thstrm_amount": now, "thstrm_add_amount": cum, "frmtrm_amount": old, "frmtrm_add_amount": oldcum,
            "rcept_no": filed + "000001", "year": year, "q": q}


def rep(code, year, q, rev, op, dt, filed):
    return [row(code, year, q, "매출액", *rev, dt, filed), row(code, year, q, "영업이익(손실)", *op, dt, filed)]


def test_quarters_and_states():
    Q3, Y = "2020.07.01 ~ 2020.09.30", "2020.01.01 ~ 2020.12.31"
    d = pd.DataFrame(
        rep("A", 2020, "3Q", ("1,300", "3,000", "1,000", "2,900"), ("130", "200", "100", "190"), Q3, "20201113")
        + rep("A", 2020, "4Q", ("4,100", None, "3,900", None), ("300", None, "290", None), Y, "20210601")        # 늦은 접수 = 고친 보고서
        + rep("B", 2020, "3Q", ("1,300", "3,000", "1,000", "2,900"), ("5", "9", "-10", "-20"), Q3, "20201113"))
    w = E.quarters(d)
    a = w[w["stock_code"] == "A"]
    assert a["state"].tolist() == [E.GOOD, E.WEAK] and a["rev"].tolist() == [1300, 1100] and a["prev"].tolist() == [1000, 1000]
    assert a["op"].tolist() == [130, 100] and str(a["known"].iloc[1].date()) == "2021-04-02"
    days = pd.bdate_range("2020-11-02", "2021-12-31")
    s = pd.DataFrame(E.states(w, ["A", "B", "C"], days), index=days, columns=list("ABC"))
    assert s.at[pd.Timestamp("2020-11-13"), "A"] == E.UNK and s.at[pd.Timestamp("2020-11-16"), "A"] == E.GOOD       # 접수 다음 날부터
    assert s.at[pd.Timestamp("2021-04-02"), "A"] == E.GOOD and s.at[pd.Timestamp("2021-04-05"), "A"] == E.WEAK
    assert s.at[pd.Timestamp("2021-07-02"), "A"] == E.WEAK and s.at[pd.Timestamp("2021-07-05"), "A"] == E.UNK       # 185일
    assert s.at[pd.Timestamp("2020-12-01"), "B"] == E.TURN and (s["C"] == E.UNK).all()
