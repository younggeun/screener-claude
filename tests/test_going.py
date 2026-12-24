"""이어지는 추세: 기준 저점이 깨질 때까지 날짜·10일선·거래량으로 자르지 않는다."""
import json

import pandas as pd

from kis import brief
from screener import breakouts as B, going as G, levels as L

N = 160
IDX = pd.bdate_range(end="2026-12-23", periods=N)
D = [d.strftime("%Y-%m-%d") for d in IDX]


def _df(tail, vol=None, base=100.0):
    c = [base] * (N - len(tail)) + [float(x) for x in tail]
    v = [1e5] * N
    for k, x in (vol or {}).items():
        v[k] = x
    return pd.DataFrame({"open": c, "high": [x * 1.01 for x in c], "low": [x * 0.99 for x in c], "close": c, "volume": v}, index=IDX)


def _bf(tmp, date, rows):
    out = []
    for code, pivot, close, status, why, *su in rows:
        r = dict.fromkeys(B.F_COLS, "") | {"date": date, "code": code, "name": "N" + code, "setup": su[0] if su else "플래그 돌파",
                                           "pivot": pivot, "close": close, "stop": 90, "status": status, "why": why}
        out.append([r[c] for c in B.F_COLS])
    B.write(tmp / "ledger" / "bf" / f"{date}.csv.gz", B.F_COLS, out)


def _rep(tmp, date, **k):
    (tmp / "reports").mkdir(exist_ok=True)
    (tmp / "reports" / f"{date}.json").write_text(json.dumps({"date": date} | k))


def test_long_trend_is_never_cut_by_days(tmp_path):
    tail = [105 + k for k in range(100)]
    _bf(tmp_path, D[-100], [("a", 102, 105, "B", "")])
    _rep(tmp_path, D[-100], below=[{"code": "a", "reasons": ["손절폭 초과"]}])
    x, = G.going(tmp_path, {"a": _df(tail)}, D[-1])
    assert (x["state"], x["days"], x["date"], x["why"]) == ("진행", 99, D[-100], "손절폭 초과")


def test_dip_below_ma10_and_pivot_is_resting_not_ended(tmp_path):
    _bf(tmp_path, D[-8], [("a", 104, 105, "", "RS 60")])
    x, = G.going(tmp_path, {"a": _df([105, 108, 112, 115, 112, 108, 105, 103])}, D[-1])
    assert x["state"] == "쉬는 중" and x["gain"] < 0


def test_ends_when_close_below_rising_low_and_can_restart(tmp_path):
    up = [105, 110, 115, 120, 118, 114, 110, 114, 118, 122, 126, 130, 134]       # 110 저점(저가 108.9)이 5봉 뒤 확정
    _bf(tmp_path, D[-len(up) - 1], [("a", 102, 105, "", "")])
    _rep(tmp_path, D[-2])
    x, = G.going(tmp_path, {"a": _df(up + [108])}, D[-1])                          # 돌파선 102 위지만 새 기준 저점 아래
    assert x["state"] == "끝남" and x["base"] == 109
    _rep(tmp_path, D[-1])
    assert G.going(tmp_path, {"a": _df(up + [108])}, "2026-12-24") == []            # 끝난 다음 날은 안 보임
    up2 = up + [108, 118, 121]
    _bf(tmp_path, D[-2], [("a", 116, 118, "", "")])
    (tmp_path / "ledger" / "bf" / f"{D[-14]}.csv.gz").unlink()
    _bf(tmp_path, D[-16], [("a", 102, 105, "", "")])
    x, = G.going(tmp_path, {"a": _df(up2)}, D[-1])
    assert (x["date"], x["times"], x["state"]) == (D[-2], 1, "진행")                # 새 추세로 다시 시작


def test_ep_and_pullback_pick_start_a_trend_and_repeats_are_counted(tmp_path):
    _bf(tmp_path, D[-6], [("e", 105, 105, "", "EP 당일 제외", "EP 당일")])
    _bf(tmp_path, D[-3], [("e", 107, 109, "", "")])
    _rep(tmp_path, D[-5], picks=[{"code": "p", "name": "눌", "action": "눌림", "close": 106, "main_setup": "10일선 눌림", "risk": {"entry": 106}}])
    t = [105, 106, 107, 109, 110, 111]
    got = {x["code"]: x for x in G.going(tmp_path, {"e": _df(t), "p": _df(t)}, D[-1])}
    assert got["e"]["times"] == 2 and got["e"]["date"] == D[-6] and got["p"]["setup"] == "10일선 눌림"


def test_volume_dry_then_back_only_labels(tmp_path):
    t = [105, 106, 107, 108, 108, 108, 108, 108, 108, 108]
    _bf(tmp_path, D[-10], [("a", 102, 105, "", "")])
    dry = {-k: 2e4 for k in range(1, 8)}
    x, = G.going(tmp_path, {"a": _df(t, dry)}, D[-1])
    assert (x["state"], x["vol"]) == ("진행", "마름")
    x, = G.going(tmp_path, {"a": _df(t[:-1] + [112], dry | {-1: 3e5})}, D[-1])
    assert x["vol"] == "다시 붙음"


def test_trend_older_than_bars_continues_from_yesterday(tmp_path):
    old = {"code": "a", "name": "가", "market": "", "state": "진행", "date": "2025-01-02", "days": 400, "setup": "플래그", "pivot": 50, "times": 3,
           "close": 110, "close_date": D[-2], "gain": 120, "top": 130, "base": 95, "was": "", "why": ""}
    _rep(tmp_path, D[-2], going=[old])
    x, = G.going(tmp_path, {"a": _df([110, 111])}, D[-1])
    assert (x["date"], x["days"], x["times"], x["base"], x["from_top"]) == ("2025-01-02", 401, 3, 99, -14.6)      # 기준 저점은 새 저점으로 올라감
    x, = G.going(tmp_path, {"a": _df([110, 90])}, D[-1])
    assert x["state"] == "끝남"
    x, = G.going(tmp_path, {}, D[-1])
    assert x["state"] == "시세 없음"


def test_split_rescales_start(tmp_path):
    _bf(tmp_path, D[-3], [("s", 510, 525, "", "")])
    x, = G.going(tmp_path, {"s": _df([105, 107, 109])}, D[-1])
    assert x["pivot"] == 102


def test_telegram_and_levels(tmp_path):
    _bf(tmp_path, D[-3], [("a", 102, 105, "", "")])
    px = {"a": _df([105, 107, 109])}
    g = G.going(tmp_path, px, D[-1])
    assert brief.going_lines({"going": g}) == ["", "<b>📈 이어지는 추세 1</b> (진행 1 · 쉬는 중 0, 지켜보기)", "• 최근 3일 안 시작 1: Na +7%"]
    assert brief.going_lines({}) == []
    s = L.build({"date": D[-1], "going": g}, px, {}, "t")["stocks"]["a"]
    assert s["tier"] == "이어지는 추세" and s["trend"]["pivot"] == 102 and s["trend"]["days"] == 2
    assert not [x for x in s["lines"] if x["kind"] in ("pivot", "stop")]


def test_started_today_shows_non_picks_with_reason_same_day():
    bo = {c: [{"setup": "55일 신고가 돌파", "pivot": 101.0, "stop": 95, "method": "터틀"}, {"setup": "EP 당일", "pivot": 107.0, "stop": 99, "method": "쿨라메기"}]
          for c in ("a", "b", "old")}
    px = {c: _df([107], {-1: 4e5}) for c in bo}
    meta = {c: {"name": "N" + c, "market": "KOSPI"} for c in bo}
    rep = {"date": D[-1], "picks": [{"code": "b"}], "below": [{"code": "a", "reasons": ["52주 고점 대비 -44%"]}]}
    got = G.today(bo, px, meta, rep, {}, {"old"})
    assert [(x["code"], x["was"], x["why"], x["setup"], x["pivot"], x["chg"], x["vol_x"]) for x in got] == \
        [("b", "픽", "", "55일 신고가", 101, 7.0, 4.0), ("a", "기준 미달", "52주 고점 대비 -44%", "55일 신고가", 101, 7.0, 4.0)]
    assert [x["past"]["kind"] for x in got] == ["통과", "52주 고점"] and G.past_of("", "RS 60", "플래그") is None
    line = brief.going_lines({"started": got})
    assert line[-1] == "• 오늘 시작 2: Nb +7%, Na +7%"


def test_snapshot_and_mcp_know_the_trend():
    from kis_mcp import screener as M
    from screener import scan
    rep = {"date": D[-1], "picks": [], "going": [{"code": "a", "name": "가", "state": "쉬는 중", "days": 9, "gain": 12.5, "base": 90}],
           "started": [{"code": "b", "name": "나", "base": 95}], "holding": [{"code": "a", "state": "내일 매도"}]}
    px = {"a": _df([107]), "b": _df([107]), "c": _df([107])}
    c = scan.snapshot(rep, px, {k: {"name": k} for k in px}, set(px), {})["c"]
    assert c["a"][5] == ["쉬는 중", 9, 12.5] and c["b"][5][0] == "오늘 시작" and len(c["c"]) == 5
    x = M.trend_of(rep, "a")
    assert x["trend"]["days"] == 9 and x["holding"]["state"] == "내일 매도" and "매수 신호 아님" in x["trend_note"]
    assert M.trend_of(rep, "c") == {}
