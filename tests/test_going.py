"""돌파 후 지속: 돌파선을 종가로 지키고 10일선 위인 종목만, 픽이 아니었던 것도."""
import json

import pandas as pd

from kis import brief
from screener import breakouts as B, going as G

IDX = pd.bdate_range(end="2026-12-23", periods=80)
D = [d.strftime("%Y-%m-%d") for d in IDX]


def _df(tail):
    c = [100.0] * (80 - len(tail)) + [float(x) for x in tail]
    return pd.DataFrame({"open": c, "high": [x * 1.01 for x in c], "low": [x * 0.99 for x in c], "close": c, "volume": 1e5}, index=IDX)


def _bf(tmp, date, rows):
    out = []
    for code, pivot, close, status, why in rows:
        r = dict.fromkeys(B.F_COLS, "") | {"date": date, "code": code, "name": "N" + code, "setup": "플래그 돌파", "pivot": pivot,
                                           "close": close, "stop": 90, "status": status, "why": why}
        out.append([r[c] for c in B.F_COLS])
    B.write(tmp / "ledger" / "bf" / f"{date}.csv.gz", B.F_COLS, out)


def test_keeps_only_held_breakouts(tmp_path):
    px = {"a": _df([105, 107, 109, 111]), "b": _df([105, 101, 109, 111]), "c": _df([115, 113, 111, 104]), "e": _df([105, 107, 109, 111])}
    _bf(tmp_path, D[-4], [("a", 102, 105, "B", "52주 고점 대비 -44%"), ("b", 102, 105, "P", ""), ("c", 102, 115, "P", "")])
    _bf(tmp_path, D[-1], [("e", 102, 111, "P", "")])          # 오늘 돌파는 픽 화면 몫
    x, = G.going(tmp_path, px, D[-1])                          # b: 중간에 돌파선 이탈, c: 10일선 아래
    assert (x["code"], x["days"], x["gain"], x["was"], x["why"]) == ("a", 3, 8.8, "기준 미달", "52주 고점 대비 -44%")


def test_reason_comes_from_that_days_report(tmp_path):
    _bf(tmp_path, D[-4], [("a", 102, 105, "B", "")])
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / f"{D[-4]}.json").write_text(json.dumps({"below": [{"code": "a", "reasons": ["손절폭 초과"]}]}))
    x, = G.going(tmp_path, {"a": _df([105, 107, 109, 111])}, D[-1])
    assert x["why"] == "손절폭 초과"


def test_pullback_flag_and_earliest_breakout(tmp_path):
    px = {"a": _df([105, 108, 112, 115, 114, 112, 111, 110.5])}
    _bf(tmp_path, D[-8], [("a", 102, 105, "", "RS 60")])
    _bf(tmp_path, D[-6], [("a", 109, 112, "", "RS 60")])
    x, = G.going(tmp_path, px, D[-1])
    assert x["date"] == D[-8] and x["times"] == 2 and x["pull"] and x["from_top"] < 0


def test_window_split_and_missing_today(tmp_path):
    _bf(tmp_path, D[-25], [("a", 95, 100, "", "")])            # 20거래일 넘음
    assert G.going(tmp_path, {"a": _df([105, 106])}, D[-1]) == []
    _bf(tmp_path, D[-3], [("s", 510, 525, "", "")])            # 돌파 뒤 1/5 분할
    x, = G.going(tmp_path, {"s": _df([105, 107, 109])}, D[-1])
    assert x["pivot"] == 102
    assert G.going(tmp_path, {"s": _df([105, 107, 109]).iloc[:-1]}, D[-1]) == []   # 오늘 시세 없음


def test_telegram_line():
    g = {"name": "가", "gain": 8.8, "pull": True}
    assert brief.going_lines({"going": [g, g | {"pull": False}]}) == ["", "<b>📈 돌파 후 지속 2</b> (지켜보기 · 픽 아님)", "• 10일선 가까이 눌림 1: 가 +9%"]
    assert brief.going_lines({}) == []
