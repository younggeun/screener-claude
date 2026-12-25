import numpy as np
import pandas as pd

from tools import vcp_find as F


def _path(*pts):
    out = [pts[0][1]]
    for (i, a), (j, b) in zip(pts, pts[1:]):
        out += list(np.linspace(a, b, j - i + 1)[1:])
    return np.array(out)


def _df(second=False, dry=True):
    pts = [(0, 50), (250, 100), (265, 80), (280, 98), (290, 88), (300, 97), (306, 93), (312, 96)]
    c = np.append(_path(*pts), 100.)
    bo = [313]
    if second:
        c = np.concatenate([c, _path((0, 101), (25, 130), (35, 113), (45, 128), (51, 122), (57, 127)), [133.]])
        bo.append(len(c) - 1)
    v = np.full(len(c), 1e6)
    for b in bo:
        if dry:
            v[b - 8:b] = 4e5
        v[b] = 3e6
    d = pd.bdate_range("2020-01-01", periods=len(c))
    return pd.DataFrame({"open": c, "high": c * 1.005, "low": c * .995, "close": c, "volume": v}, index=d), bo


def test_contractions_follow_big_swings():
    p = _path((0, 100), (10, 80), (20, 98), (25, 90), (30, 97), (34, 94), (36, 95))
    assert [round(x[2]) for x in F.contractions(p, p, 2.)] == [20, 8, 3]
    assert [round(x[2]) for x in F.contractions(p, p, 4.)] == [20, 8]


def test_first_and_second_seat():
    df, bo = _df(True)
    x = F.find(df, 0)
    assert [(q["i"], q["seat"]) for q in x] == [(bo[0], 1), (bo[1], 2)]
    assert len(x[0]["cs"]) >= 2 and x[1]["start"] > bo[0] and x[1]["prev"]["i"] == bo[0]


def test_needs_dry_volume_and_no_lookahead():
    assert F.find(_df(dry=False)[0], 0) == []
    df, bo = _df(True)
    assert F.find(df.iloc[:bo[0] + 1], 0) == F.find(df, 0)[:1]
