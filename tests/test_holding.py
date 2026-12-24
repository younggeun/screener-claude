"""이어지는 픽: 앞선 날 픽을 카드 규칙(손절가·종가 10일선)으로 따라간 상태."""
import json

import pandas as pd

from kis import brief
from screener import levels, track

IDX = pd.bdate_range(end="2026-12-23", periods=30)
D = [d.strftime("%Y-%m-%d") for d in IDX]


def _df(tail, base=100.0):
    """앞은 100 고정, 마지막 len(tail)개는 (시, 고, 저, 종)."""
    rows = [(base, base + 1, base - 1, base)] * (30 - len(tail)) + tail
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=IDX).assign(volume=1e5)


def _site(tmp_path, picks, dates=None):
    """picks: {날짜: [(code, 종류, 진입가, 손절가)]}"""
    (tmp_path / "reports").mkdir(exist_ok=True)
    (tmp_path / "dates.json").write_text(json.dumps(sorted(set(picks) | {D[-1]}, reverse=True)))
    for d in set(picks) | {D[-1]}:
        ps = [{"code": c, "name": "N" + c, "action": k, "main_setup": "x", "risk": {"entry": e, "stop": s}} for c, k, e, s in picks.get(d, [])]
        (tmp_path / "reports" / f"{d}.json").write_text(json.dumps({"date": d, "picks": ps, "watch": []}))
    return tmp_path


UP = [(100, 103, 100, 102), (102, 105, 102, 104), (104, 107, 104, 106)]


def test_states(tmp_path):
    d = D[-4]                                             # 픽 다음 날부터 3봉
    px = {"a": _df(UP), "b": _df([(100, 112, 100, 108), (108, 109, 107, 108), (108, 109, 107, 108)]),
          "c": _df([(100, 103, 100, 102), (102, 105, 102, 104), (104, 104, 97, 98)]),        # 오늘 10일선 아래
          "e": _df([(100, 101, 99, 100.5), (101, 102, 99, 101.5), (100, 100, 90, 92)]),      # 오늘 손절
          "f": _df([(100, 101, 90, 92), (92, 93, 91, 92), (92, 93, 91, 92)]),                # 이틀 전 손절 → 안 보임
          "g": _df([(100, 101, 99, 100)] * 3)}
    pk = [(c, "눌림", 100, 95) for c in "abcef"] + [("g", "대기", 110, 95)]
    got = {x["code"]: x for x in track.holding(_site(tmp_path, {d: pk, D[-2]: []}), px, D[-1])}
    assert {k: v["state"] for k, v in got.items()} == {"a": "유지", "b": "유지", "c": "내일 매도", "e": "손절", "g": "진입 대기"}
    assert got["b"]["hit2r"] and not got["a"]["hit2r"]     # 2R 을 넘어도 팔지 않고 유지
    assert got["a"]["days"] == 3 and got["a"]["ret"] == 6.0 and got["a"]["ma10"] == 101 and "end" not in got["a"]
    assert got["e"]["ret"] == -5.0 and got["e"]["r"] == -1.0


def test_today_picks_are_not_continuing(tmp_path):
    assert track.holding(_site(tmp_path, {D[-1]: [("a", "눌림", 100, 95)]}), {"a": _df(UP)}, D[-1]) == []


def test_repick_keeps_first_entry_but_restarts_after_exit(tmp_path):
    s = _site(tmp_path, {D[-4]: [("a", "눌림", 100, 95)], D[-3]: [("a", "눌림", 102, 97)]})
    x, = track.holding(s, {"a": _df(UP)}, D[-1])
    assert x["pick_date"] == D[-4]                         # 들고 있는 동안 다시 픽 → 첫 픽 그대로
    tail = [(100, 101, 90, 92), (92, 99, 92, 99), (99, 106, 99, 105), (105, 109, 105, 108)]
    s = _site(tmp_path, {D[-5]: [("a", "눌림", 100, 95)], D[-3]: [("a", "눌림", 99, 94)]})
    x, = track.holding(s, {"a": _df(tail)}, D[-1])
    assert x["pick_date"] == D[-3] and x["entry"] == 99    # 손절로 끝난 뒤 다시 픽 → 새로 이어짐


def test_past_date_ignores_later_bars(tmp_path):
    s = _site(tmp_path, {D[-4]: [("a", "눌림", 100, 95)]})
    x, = track.holding(s, {"a": _df(UP)}, D[-2])
    assert x["close"] == 104 and x["days"] == 2


def test_telegram_lines(tmp_path):
    s = _site(tmp_path, {D[-4]: [("a", "눌림", 100, 95)]})
    rep = {"date": D[-1], "regime": {}, "picks": [], "watch": [], "holding": track.holding(s, {"a": _df(UP)}, D[-1])}
    assert brief.holding_lines(rep) == ["", "<b>📌 이어지는 픽</b> 유지 1", "• 유지 (파는 선): Na +6.0% (101)",
                                       "수익률은 픽대로 샀을 때 기준 · 종가가 파는 선 아래면 다음 거래일 시가 매도"]
    assert brief.sell_line({"stop": 95, "ma10": 90}) == 95 and brief.sell_line({"stop": 95}) == 95   # 높은 쪽
    assert rep["holding"][0].get("ma10_prev") is not None
    assert "이어지는 픽" in brief.telegram_text(rep, None) and brief.holding_lines({}) == []


def test_levels_file_leaves_out_assumed_entry_and_stop():
    h = {"name": "N", "market": "KOSPI", "setup": "10일선 눌림", "pick_date": "2026-12-16", "entry_date": "2026-12-17",
         "days": 5, "entry": 100, "stop": 95, "t2": 110, "ret": 2.0, "r": 0.4, "ma10": 99, "close": 102}
    rep = {"date": D[-1], "near": [{"code": "000001", "name": "N", "market": "KOSPI", "close": 102.0, "why": "오늘 셋업 없음"}],
           "holding": [h | {"code": "000001", "state": "유지"}, h | {"code": "000002", "state": "내일 매도"},
                       h | {"code": "000003", "state": "손절"}]}
    st = levels.build(rep, {c: _df(UP) for c in ("000001", "000002", "000003")}, {}, "g")["stocks"]
    assert set(st) == {"000001", "000002"}                 # 끝난 픽은 안 넘김
    assert st["000001"]["tier"] == "다음 순위" and "hold" not in st["000001"]   # 원래 등급은 그대로
    assert st["000002"]["tier"] == "이어지는 픽" and "hold" not in st["000002"]
    assert {x["kind"] for s in st.values() for x in s["lines"]} <= {"support", "resistance"}  # 선 종류는 안 늘림


def test_trend_keeps_holding_without_time_limit(tmp_path):
    idx = pd.bdate_range(end=D[-1], periods=90)
    c = [100.0] * 20 + [100 + i for i in range(1, 71)]     # 70거래일 내내 10일선 위로 상승
    df = pd.DataFrame({"open": c, "high": [x + 1 for x in c], "low": [x - 1 for x in c], "close": c, "volume": 1e5}, index=idx)
    rep = _site(tmp_path, {D[-1]: []})
    d0 = idx[19].strftime("%Y-%m-%d")
    track_start, track.START = track.START, d0
    try:
        (rep / "dates.json").write_text(json.dumps([D[-1], d0]))
        (rep / "reports" / f"{d0}.json").write_text(json.dumps({"date": d0, "watch": [], "picks": [
            {"code": "a", "name": "Na", "action": "눌림", "main_setup": "x", "risk": {"entry": 100, "stop": 95}}]}))
        x, = track.holding(rep, {"a": df}, D[-1])
    finally:
        track.START = track_start
    assert x["state"] == "유지" and x["days"] == 70 and x["hit2r"]
    assert track.follow(df, d0, "눌림", 100, 95)["exit10_why"] == "40일"   # 승률 채점 쪽 40일 규칙은 그대로


def _one(tmp_path, picks, tail, upd=D[-1]):
    return track.holding(_site(tmp_path, picks), {"a": _df(tail)}, upd)


def test_repick_on_the_day_sell_is_decided_starts_new(tmp_path):
    tail = [(100, 103, 100, 102), (102, 102, 97, 98), (98, 106, 98, 105)]      # 둘째 날 종가 10일선 아래 → 셋째 날 매도
    got = _one(tmp_path, {D[-4]: [("a", "눌림", 100, 95)], D[-2]: [("a", "눌림", 98, 94)]}, tail)
    assert [(x["pick_date"], x["state"]) for x in got] == [(D[-2], "유지"), (D[-4], "매도 완료")]


def test_waiting_pick_is_replaced_by_newer_pick(tmp_path):
    flat = [(100, 101, 99, 100)] * 3
    x, = _one(tmp_path, {D[-4]: [("a", "대기", 110, 95)], D[-2]: [("a", "대기", 105, 96)]}, flat)
    assert (x["pick_date"], x["entry"], x["stop"], x["state"]) == (D[-2], 105, 96, "진입 대기")


def test_exit_on_missed_scan_day_still_shown(tmp_path):
    tail = [(100, 101, 99, 100.5), (100, 100, 90, 92), (92, 93, 91, 92)]       # 어제 손절, 어제 스캔은 없었음
    x, = _one(tmp_path, {D[-4]: [("a", "눌림", 100, 95)]}, tail)
    assert x["state"] == "손절"


def test_split_after_pick_rescales_prices(tmp_path):
    s = _site(tmp_path, {D[-4]: [("a", "눌림", 500, 475)]})                      # 픽 당시 500원 → 1/5 분할로 과거도 100원
    f = s / "reports" / f"{D[-4]}.json"
    r = json.loads(f.read_text())
    r["picks"][0]["close"] = 500
    f.write_text(json.dumps(r))
    x, = track.holding(s, {"a": _df(UP)}, D[-1])
    assert x["state"] == "유지" and x["stop"] == 95 and x["ret"] == 6.0


def test_missing_prices_do_not_silently_disappear(tmp_path):
    s = _site(tmp_path, {D[-4]: [("a", "눌림", 100, 95)], D[-2]: []})
    f = s / "reports" / f"{D[-2]}.json"
    f.write_text(json.dumps({"date": D[-2], "picks": [], "holding": track.holding(s, {"a": _df(UP)}, D[-2])}))
    x, = track.holding(s, {}, D[-1])
    assert x["state"] == "시세 없음" and x["entry"] == 100
    f.write_text(f.read_text().replace(x["close_date"], "2026-11-20"))
    assert track.holding(s, {}, D[-1]) == []               # 2주 넘게 시세가 없으면 뺀다
