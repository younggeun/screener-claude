import numpy as np
import pandas as pd

from tools import regime_lab as L


def test_recent_success_uses_only_known_outcomes():
    days = [f"d{i:03d}" for i in range(60)]
    t = pd.DataFrame({"date": np.repeat(days, 5), "ret5": 1.0})
    a = L.recent_success(t, days)
    t2 = t.copy()
    t2.loc[t2["date"] > days[40 - L.LAG], "ret5"] = -99.0      # 40일째에 아직 모르는 결과를 바꿔도
    b = L.recent_success(t2, days)
    assert a.loc[days[40], "avg5"] == b.loc[days[40], "avg5"] == 1.0
    assert b.loc[days[41], "avg5"] < 1.0                         # 다음 날에는 들어온다


def test_ratio_is_per_unit_risk():
    assert L.ratio(np.array([1.0, -1.0]), np.array([1.0, 0.5])) == 0.5 / 1.5
