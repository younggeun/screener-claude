import numpy as np
import pandas as pd

from tools.calm_lab import calm


def test_calm_uses_only_past():
    n = 100
    d = pd.DataFrame({"open": 100., "high": 102., "low": 100., "close": 101., "volume": 1.}, index=pd.bdate_range("2024-01-01", periods=n))
    t = d.index[80]
    d.loc[t, ["high", "close"]] = 130, 126                       # 돌파한 날의 폭은 출렁임에 안 들어감
    d.iloc[20, d.columns.get_loc("low")] = 90                    # 61일 창의 첫날
    d.iloc[19, d.columns.get_loc("low")] = 50                    # 창 밖
    d.iloc[81:, :4] = 1000                                       # 미래
    a, b = calm(d, str(t.date()))
    assert abs(a - 2) < 1e-9 and abs(b - 40) < 1e-9
    assert np.isnan(calm(d, str(d.index[30].date()))[0])
