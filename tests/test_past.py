"""지난 픽: 앞선 날 픽이 손절 자리(종가 기준)를 지키는 동안 계속 보인다."""
import json

import pandas as pd

from kis import brief
from screener import levels, track

IDX = pd.bdate_range(end="2026-12-23", periods=30)
D = [d.strftime("%Y-%m-%d") for d in IDX]


def _df(tail, idx=IDX):
    """앞은 종가 100 고정, 마지막 len(tail)개만 종가 지정. 저가는 늘 종가보다 10 낮다 (장중에 깨진 것은 안 셈)."""
    c = [100.0] * (len(idx) - len(tail)) + [float(x) for x in tail]
    return pd.DataFrame({"open": c, "high": [x + 1 for x in c], "low": [x - 10 for x in c], "close": c, "volume": 1e5}, index=idx)


def _site(tmp_path, picks, close=100):
    """picks: {날짜: [(code, 종류, 손절)]}"""
    (tmp_path / "reports").mkdir(exist_ok=True)
    (tmp_path / "dates.json").write_text(json.dumps(sorted(set(picks) | {D[-1]}, reverse=True)))
    for d in set(picks) | {D[-1]}:
        ps = [{"code": c, "name": "N" + c, "close": close, "action": k, "main_setup": "x", "risk": {"entry": close, "stop": s}} for c, k, s in picks.get(d, [])]
        (tmp_path / "reports" / f"{d}.json").write_text(json.dumps({"date": d, "picks": ps, "watch": [{"code": "w", "name": "W", "risk": {"entry": 1, "stop": 1}}]}))
    return tmp_path


def test_states(tmp_path):
    px = {"a": _df([102, 104, 106]), "b": _df([98, 97, 96]), "c": _df([102, 104, 94]), "d": _df([94, 104, 106]), "g": _df([100, 100, 95]), "w": _df([1])}
    s = _site(tmp_path, {D[-4]: [(c, "눌림", 95) for c in "abcd"] + [("g", "대기", 95)], D[-2]: []})
    got = track.past(s, px, D[-1])
    assert [(x["code"], x["state"], x["ret"]) for x in got] == \
        [("a", "지킴", 6.0), ("b", "지킴", -4.0), ("g", "지킴", -5.0), ("c", "깨짐", -6.0)]        # d 는 앞 스캔 전에 깨져 빠짐, 장중 이탈은 안 셈
    assert got[0]["days"] == 3 and got[0]["pick_close"] == 100 and "broke" not in got[0] and got[3]["broke"] == D[-1]
    assert not {"entry", "ma10", "t2", "r"} & set(got[0])                                          # 사고파는 가정 없음


def test_today_pick_is_not_past(tmp_path):
    assert track.past(_site(tmp_path, {D[-1]: [("a", "눌림", 95)]}), {"a": _df([101])}, D[-1]) == []


def test_repick(tmp_path):
    s = _site(tmp_path, {D[-4]: [("a", "눌림", 95)], D[-3]: [("a", "눌림", 97)]})
    x, = track.past(s, {"a": _df([102, 104, 106])}, D[-1])
    assert x["pick_date"] == D[-4] and x["stop"] == 95      # 지키는 동안 다시 픽 → 첫 픽
    s = _site(tmp_path, {D[-5]: [("a", "눌림", 95)], D[-3]: [("a", "눌림", 88)]})
    x, = track.past(s, {"a": _df([99, 90, 99, 108])}, D[-1])
    assert x["pick_date"] == D[-3] and x["ret"] == 20.0     # 깨진 날 다시 픽 → 새로 셈


def test_past_date_ignores_later_bars(tmp_path):
    x, = track.past(_site(tmp_path, {D[-4]: [("a", "눌림", 95)]}), {"a": _df([102, 104, 80])}, D[-2])
    assert x["state"] == "지킴" and x["close"] == 104 and x["days"] == 2


def test_no_time_limit_and_ma10_does_not_end_it(tmp_path, monkeypatch):
    idx = pd.bdate_range(end=D[-1], periods=90)
    d0 = idx[19].strftime("%Y-%m-%d")
    monkeypatch.setattr(track, "START", d0)
    s = _site(tmp_path, {d0: [("a", "눌림", 95)]})
    x, = track.past(s, {"a": _df([100 + i for i in range(1, 61)] + [120] * 10, idx)}, D[-1])   # 10일선 아래로 밀려도 남음
    assert x["state"] == "지킴" and x["days"] == 70 and x["ret"] == 20.0


def test_split_and_missing_prices(tmp_path):
    s = _site(tmp_path, {D[-4]: [("a", "눌림", 475)], D[-2]: []}, close=500)                       # 1/5 분할로 과거도 100원
    x, = track.past(s, {"a": _df([102, 104, 106])}, D[-1])
    assert (x["state"], x["stop"], x["ret"]) == ("지킴", 95, 6.0)
    f = s / "reports" / f"{D[-2]}.json"
    f.write_text(json.dumps({"date": D[-2], "picks": [], "past": track.past(s, {"a": _df([102, 104, 106])}, D[-2])}))
    x, = track.past(s, {}, D[-1])
    assert x["state"] == "시세 없음"
    f.write_text(f.read_text().replace(x["close_date"], "2026-11-20"))
    assert track.past(s, {}, D[-1]) == []                   # 2주 넘게 시세가 없으면 뺀다


def test_broken_on_missed_scan_day_still_shown(tmp_path):
    x, = track.past(_site(tmp_path, {D[-4]: [("a", "눌림", 95)]}), {"a": _df([100, 90, 92])}, D[-1])   # 어제 깨졌고 어제 스캔은 없었음
    assert x["state"] == "깨짐" and x["broke"] == D[-2]


def _h(c, st, ret):
    return {"code": c, "name": "N" + c, "market": "KOSPI", "pick_date": "2026-12-16", "state": st, "ret": ret, "stop": 95, "close": 102, "days": 5}


def test_telegram_and_note():
    rep = {"date": D[-1], "regime": {}, "picks": [], "watch": [], "past": [_h("a", "지킴", 6.0), _h("b", "지킴", -1.0), _h("c", "깨짐", -6.0)]}
    assert brief.past_lines(rep) == ["", "<b>📌 지난 픽 2</b>", "Na +6.0%", "Nb −1.0%", "", "<b>✂️ 손절 자리 깨짐 1</b>", "Nc −6.0%"]
    assert "지난 픽" in brief.telegram_text(rep, None) and brief.past_lines({}) == []
    for w in ("이어지는 픽", "파는 선", "매도"):
        assert w not in "\n".join(brief.past_lines(rep))
    rep["picks"] = [{"code": "a"}, {"code": "c"}, {"code": "z"}]
    assert brief.past_note(rep, "a") == "12/16에도 픽 · 그 뒤 +6.0%"
    assert brief.past_note(rep, "c") == "12/16 픽은 손절 자리를 깼고, 오늘 새로 나온 픽" and brief.past_note(rep, "z") == brief.past_note(rep, "b") == ""


def test_levels():
    rep = {"date": D[-1], "near": [{"code": "000001", "name": "N", "market": "KOSPI", "close": 102.0, "why": "오늘 셋업 없음"}],
           "past": [_h("000001", "지킴", 1), _h("000002", "지킴", 1), _h("000003", "깨짐", -6)]}
    st = levels.build(rep, {c: _df([102]) for c in ("000001", "000002", "000003")}, {}, "g")["stocks"]
    assert {c: v["tier"] for c, v in st.items()} == {"000001": "다음 순위", "000002": "지난 픽"}
    assert [v["past"] for v in st.values()] == [{"pick_date": "2026-12-16"}] * 2 and "hold" not in st["000002"]      # 등급과 상관없이 붙음
    assert {x["kind"] for v in st.values() for x in v["lines"]} <= {"support", "resistance"}
