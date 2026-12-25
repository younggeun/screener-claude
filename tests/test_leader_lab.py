import numpy as np
import pandas as pd

from tools import leader_lab as L


def test_outcome_first_touch_and_no_lookahead():
    o = np.array([[100., 100, 100, 100, np.nan]] * 4)
    h = np.array([[200., 105, 105, 105, 105], [105, 111, 105, 105, 105], [111, 105, 112, 105, 105], [105, 105, 105, 105, 105]])
    lo = np.array([[50., 95, 95, 95, 95], [95, 89, 95, 95, 95], [95, 95, 95, 95, 95], [95, 95, 80, 95, 95]])
    y = L.outcome(o, h, lo, fwd=3)
    assert list(y[0][:4]) == [1, 0, 1, .5] and np.isnan(y[0][4]) and np.isnan(y[1]).all()    # 신호일(0일)의 200·50 은 안 봄


def test_signs():
    n = 400
    d = pd.bdate_range("2020-01-01", periods=n)
    r = np.where(np.arange(n) % 2 == 0, .01, -.01)
    ix = pd.Series(100 * np.cumprod(1 + r), d)
    strong, weak = 100 * np.cumprod(1 + np.where(r < 0, 0., .01)), 100 * np.cumprod(1 + np.where(r < 0, -.02, .01))
    c = pd.DataFrame({"s": strong, "w": weak} | {f"m{k}": ix.to_numpy() for k in range(8)}, index=d)
    v = pd.DataFrame(100., index=d, columns=c.columns)
    v.loc[r > 0, "s"] = 130.
    s = L.signs(c, v, pd.DataFrame({k: ix for k in c}), pd.DataFrame(True, index=d, columns=c.columns))
    assert s["버팀"][-1, 0] and not s["버팀"][-1, 1] and not s["버팀"][:59].any()
    assert s["먼저 신고가"][-1, 0] and not s["먼저 신고가"][-1, 1] and not s["먼저 신고가"][:251].any()
    assert s["거래량"][-1, 0] and not s["거래량"][-1, 1] and s["거래량"].dtype == bool
    cut = L.signs(c[:300], v[:300], pd.DataFrame({k: ix for k in c})[:300], pd.DataFrame(True, index=d, columns=c.columns)[:300])
    assert all((cut[k] == s[k][:300]).all() for k in s)                                      # 뒤 값을 안 씀
