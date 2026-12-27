"""종목 일정 달력: 날짜 나눠 받기, 보호예수 쌓기, 실적 발표일 (월별로 내는 곳·예고·예상)."""
import datetime as dt
import json

import pytest

from kis import calsnap as S

DAY = dt.date(2026, 12, 28)
D = dt.date.fromisoformat


def r(code, nm, d, no="1"):
    return {"code": code, "nm": nm, "d": d, "no": no}


P, L = "연결재무제표기준영업(잠정)실적(공정공시)", "매출액또는손익구조30%(대규모법인은15%)이상변경"


def test_split_until_under_cap():
    days = [dt.date(2026, 12, 1) + dt.timedelta(i // 3) for i in range(90)]
    ask = lambda a, b: [d for d in days if a <= d <= b][:20]  # noqa: E731
    assert sorted(S.split(ask, dt.date(2026, 12, 1), dt.date(2026, 12, 31), 20)) == days


def test_first_dates():
    F = S.first_dates([r("A", P, "2026-02-03", "2"), r("A", L, "2026-02-01", "1"), r("A", P, "2026-10-30"), r("A", P + "(자회사의주요경영사항)", "2026-01-02"),
                       r("A", "[기재정정]" + P, "2026-01-03")])
    assert F == {"A": {"2026-4Q": ["2026-02-01", "1"], "2026-3Q": ["2026-10-30", "1"]}}
    m = [r("M", P, d, d) for d in ("2026-01-05", "2026-01-29", "2026-02-02", "2026-03-03")]              # 현대차: 달마다 판매 실적
    assert S.first_dates(m)["M"]["2026-4Q"][0] == "2026-01-29"
    m = [r("E", P, d, n) for d, n in (("2026-10-13", "1"), ("2026-11-11", "2"), ("2026-11-11", "3"), ("2026-12-10", "4"))]   # 이마트: 같은 날 둘
    assert S.first_dates(m)["E"] == {"2026-3Q": ["2026-11-11", "2"]}
    assert S.first_dates([r("X", P, d) for d in ("2026-12-01", "2027-01-05", "2027-02-02")]) == {}       # 월별 자료뿐이면 아직 모름


def test_plan_date():
    assert S.plan_date("결산대상기간 종료일 2025-12-31 3. 결산실적 공시예정일 2026-01-22 4. 기타") == "2026-01-22"
    ir = "1. 일시 및 장소 일시 2026-01-29 14:00 장소 - 2. 참가 대상자 기관 3. 개최목적 2025년 경영%s 4. 개최방법"
    assert S.plan_date(ir % "실적 발표") == "2026-01-29" and S.plan_date(ir % "현황 설명") == ""


def test_expect():
    last = {"2026-4Q": ["2026-01-30", "1"], "2026-3Q": ["2026-10-30", "2"]}
    assert S.expect(last, None, DAY, set()) == (["2027-01-29", 0, "2026-01-30"], None)                   # 토요일 → 금요일
    assert S.expect(last, ["2027-01-26", "9"], DAY, set())[0] == ["2027-01-26", 1, ""]
    assert S.expect(last, None, D("2027-02-03"), set())[0] == ["2027-01-29", 2, "2026-01-30"]            # 지났는데 아직
    now = {**last, "2027-4Q": ["2027-01-28", "7"]}
    assert S.expect(now, ["2027-02-10", "9"], D("2027-02-03"), set()) == (None, ["2027-01-28", "7"])     # 나온 뒤의 설명회는 발표일이 아님
    assert S.expect(now, None, D("2027-03-03"), set()) == (None, None)
    assert S.expect({}, None, DAY, set()) == (None, None)
    assert S.expect({"2026-4Q": ["2026-01-01", "1"]}, None, DAY, {"2027-01-01"})[0][0] == "2027-01-04"


class C:
    calls = 1

    def holidays(self, d):
        self.asked = getattr(self, "asked", []) + [d.isoformat()]
        return [{"date": x.isoformat(), "open": x.weekday() < 5 and x.isoformat() not in ("2026-12-31", "2027-02-08")} for x in (d + dt.timedelta(i) for i in range(24))]

    def ksd(self, k, a, b, **x):
        if k == "merger-split":
            raise RuntimeError("x")
        z = {"paidin-capin": [{"sht_cd": "A", "fix_rate": "106.89", "right_dt": "20270128", "sub_term_ft": "20270309"}],
             "bonus-issue": [{"sht_cd": "ZZ", "fix_rate": "10", "right_dt": "20270104"}],
             "rev-split": [{"sht_cd": "B", "inter_bf_face_amt": "000000500", "inter_af_face_amt": "000002500", "td_stop_dt": "2027/01/08 ~", "list_dt": ""}],
             "list-info": [{"sht_cd": k, "list_dt": "20261230", "issue_type": "국내CB행사", "issue_stk_qty": " 5", "tot_issue_stk_qty": " 1000"} for k in "AB"],
             "mand-deposit": [{"sht_cd": "B", "depo_date": "2026/12/28 ~ 2027/01/28", "stk_qty": "10", "tot_issue_qty_per_rate": "1200."}]}
        return z.get(k, [])


class Dart:
    def listing(self, a, b):
        return [r("A", "결산실적공시예고(안내공시)", "2026-12-28", "20261228000001"), r("B", P, "2026-12-28", "x")]

    def text(self, no):
        return "공시예정일 2027-01-20"


def site(tmp):
    for p, x in (("snap/2026-12-28.json", {"c": {"A": ["에이", 1], "B": ["비", 1]}}), ("reports/2026-12-28.json", {"wide": [{"code": "A"}]}),
                 ("cal/state.json", {"dep": {"B": {"2024-01-01|2027-01-28|5": .5, "2024-01-01|2026-12-01|5": 9.0}}, "dep_to": "2026-12-27", "rows": [], "plan": {},
                                     "last": {"B": {"2026-4Q": ["2026-02-02", "1"]}}, "dart_to": "2026-12-27", "seen": "20261227"})):
        f = tmp / p
        f.parent.mkdir(exist_ok=True)
        f.write_text(json.dumps(x))


def test_run_twice(tmp_path, capsys):
    site(tmp_path)
    c = C()
    for n in (5, 6):                                          # 같은 날 다시 돌려도 두 번 더하지 않음, 휴장일은 모자란 뒤쪽만
        msg = S.run(tmp_path, "2026-12-28", c, Dart())
        assert len(c.asked) == n
    x = json.loads((tmp_path / "cal/latest.json").read_text())
    assert x["ev"] == [["2026-12-30", "A", "새 주식 상장", "전체 주식의 0.5%", 0.5],               # 우리 목록(A)만 1% 아래도
                       ["2027-01-08", "B", "주식 병합", "거래정지 시작", 100],
                       ["2027-01-28", "A", "유상증자", "권리락 · 1주당 1.07주", 106.89],
                       ["2027-01-28", "B", "보호예수 끝", "전체 주식의 12%", 12.5],
                       ["2027-03-09", "A", "유상증자", "청약 시작", 106.89]]
    assert x["earn"] == {"A": ["2027-01-20", 1, ""], "B": ["2027-02-02", 0, "2026-02-02"]} and x["hol"] == ["2026-12-31", "2027-02-08"]
    assert x["n"] == {"A": "에이", "B": "비"} and "합병 RuntimeError" in capsys.readouterr().out and "확정 1 예상 1" in msg


def test_past_months(tmp_path):
    site(tmp_path)
    w = lambda n, x: (tmp_path / "cal" / n).write_text(json.dumps(x))  # noqa: E731
    w("latest.json", {"hol": ["2026-12-25"], "n": {"Z": "없어진곳"}, "ev": [["2026-12-24", "Z", "감자", "t", 1], ["2026-12-28", "A", "감자", "t", 1]]})
    w("past.json", {"hol": ["2026-10-09", "2026-05-05"], "n": {"B": "옛이름"}, "ev": [["2026-05-31", "B", "감자", "t", 1], ["2026-09-01", "B", "감자", "t", 1], ["2026-12-24", "Z", "감자", "t", 1]]})
    st = json.loads((tmp_path / "cal/state.json").read_text())
    st["last"]["A"] = {"2026-3Q": ["2026-11-10", "77"], "2026-1Q": ["2026-05-10", "5"]}
    w("state.json", st)
    S.run(tmp_path, "2026-12-28", C(), Dart())
    p = json.loads((tmp_path / "cal/past.json").read_text())
    assert p == {"from": "2026-06-01", "hol": ["2026-10-09", "2026-12-25"], "n": {"A": "에이", "B": "비", "Z": "없어진곳"},
                 "ev": [["2026-09-01", "B", "감자", "t", 1], ["2026-12-24", "Z", "감자", "t", 1]], "rel": [["2026-11-10", "A", "77"]]}
    assert S.past({"last": {}}, D("2027-02-01"), {}, {}, {}, [])["from"] == "2026-08-01"


def test_slow_or_failed_kis_keeps_old(tmp_path, monkeypatch):
    site(tmp_path)
    (tmp_path / "cal/latest.json").write_text(json.dumps({"ev": [["2027-01-08", "A", "감자", "거래정지 시작", 100], ["2026-12-01", "A", "감자", "", 0]]}))
    monkeypatch.setattr(S, "LIMIT", -1)
    msg = S.run(tmp_path, "2026-12-28", C(), Dart())
    x = json.loads((tmp_path / "cal/latest.json").read_text())
    assert x["ev"] == [["2027-01-08", "A", "감자", "거래정지 시작", 100]] and "휴장일 TimeoutError, 보호예수 TimeoutError, DART TimeoutError" in msg


def test_dart_failure_keeps_rest(tmp_path):
    site(tmp_path)

    class Bad:
        def listing(self, a, b):
            raise RuntimeError("status 020")
    assert "DART RuntimeError status 020" in S.run(tmp_path, "2026-12-28", C(), Bad())
    st = json.loads((tmp_path / "cal/state.json").read_text())
    assert st["dart_to"] == "2026-12-27" and st["dep_to"] == "2026-12-28"          # DART 는 다음에 그날부터 다시


def test_dart_never_shows_key(monkeypatch):
    import requests
    d = S.Dart("SECRETKEY")
    monkeypatch.setattr(S.time, "sleep", lambda s: None)
    monkeypatch.setattr(d.s, "get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("https://x?crtfc_key=SECRETKEY")))
    with pytest.raises(RuntimeError) as e:
        d.get("list.json")
    assert str(e.value) == "ConnectionError"


def test_seed_loads():
    s = json.loads(S.SEED.read_text())
    assert {"dep", "dep_to", "last", "rows", "plan", "dart_to", "seen"} == set(s) and len(s["last"]) > 1500 and s["last"]["005930"]["2026-4Q"][0] == "2026-01-08"


def test_telegram_next_trading_day():
    from kis import brief
    w = lambda c: {"code": c, "name": c, "st": "지지 중", "new": False, "change_pct": 1}  # noqa: E731
    rep = {"date": "2026-12-30", "picks": [], "regime": {}, "wide": [w("A"), w("B")]}
    cal = {"date": "2026-12-30", "hol": ["2026-12-31", "2027-01-01"], "n": {"A": "가&나", "B": "비", "C": "씨"},
           "ev": [["2026-12-30", "A", "감자", "", 1], ["2027-01-02", "A", "보호예수 끝", "", 3], ["2027-01-04", "C", "감자", "", 1], ["2027-01-05", "B", "감자", "", 1]],
           "earn": {"B": ["2027-01-04", 1, ""], "A": ["2026-12-31", 2, "x"]}}
    assert brief.cal_lines(rep, cal) == ["", "<b>📅 1/4 일정 2</b>", "가&amp;나 · 보호예수 끝", "비 · 실적 발표"]     # 휴장·주말 지나 다음 거래일까지
    assert brief.cal_lines(rep, None) == [] == brief.cal_lines(rep, {**cal, "date": "2026-12-29"}) and "1/4 일정" in brief.telegram_text(rep, None, cal=cal)
