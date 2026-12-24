"""이어지는 픽: 앞선 날 픽을 카드 규칙(손절가·종가 10일선)으로 따라간 상태."""
import json

import pandas as pd

from kis import brief
from screener import track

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
    got = {x["code"]: x for x in track.holding(_site(tmp_path, {d: pk}), px, D[-1])}
    assert {k: v["state"] for k, v in got.items()} == {"a": "유지", "b": "2R 도달", "c": "내일 매도", "e": "손절", "g": "진입 대기"}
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


def test_update_writes_into_report_and_telegram(tmp_path):
    s = _site(tmp_path, {D[-4]: [("a", "눌림", 100, 95)]})
    track.update(s, tmp_path / "none", D[-1], {"a": _df(UP)})
    rep = json.loads((s / "reports" / f"{D[-1]}.json").read_text())
    assert rep["holding"][0]["state"] == "유지" and rep["picks"] == []
    assert brief.holding_lines(rep) == ["", "<b>📌 이어지는 픽</b> 유지 1", "• 유지: Na +6.0%"]
    assert "이어지는 픽" in brief.telegram_text(rep, None) and brief.holding_lines({}) == []
