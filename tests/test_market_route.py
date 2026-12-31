"""조회 서버의 /market: 장중에만, 1분에 한 번만 한투에 묻고, 비밀값이 필요한 곳은 그대로 막혀 있다."""
import datetime as dt

import pytest

server = pytest.importorskip("kis_mcp.server", exc_type=ImportError)
from starlette.testclient import TestClient  # noqa: E402

from kis.client import KST  # noqa: E402


def test_market_route(monkeypatch):
    now, calls = [dt.datetime(2027, 1, 4, 10, 3, tzinfo=KST)], []

    class D(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return now[0]
    monkeypatch.setattr(server, "datetime", D)
    monkeypatch.setattr(server, "_client", lambda: None)
    monkeypatch.setattr(server, "_market", [0.0, None])
    monkeypatch.setattr(server.marketnow, "snap", lambda c: calls.append(1) or {"day": "2027-01-04", "m": {}})
    http = TestClient(server.TokenGate(None, "x" * 32))
    assert http.get("/market").json()["day"] == "2027-01-04"
    http.get("/market")
    assert len(calls) == 1
    assert http.post("/market").status_code == 404 and http.get("/mcp").status_code == 404

    def boom(c):
        calls.append(1)
        raise RuntimeError("secret")
    monkeypatch.setattr(server.marketnow, "snap", boom)
    server._market[0] = 0.0
    r = http.get("/market")
    assert r.status_code == 503 and "secret" not in r.text
    http.get("/market")
    assert len(calls) == 2                                             # 실패해도 1분은 다시 안 물음
    for t in (dt.datetime(2027, 1, 4, 8, 59, tzinfo=KST), dt.datetime(2027, 1, 4, 16, 0, tzinfo=KST), dt.datetime(2027, 1, 2, 11, 0, tzinfo=KST)):
        now[0], server._market[0] = t, 0.0
        assert http.get("/market").status_code == 503
    assert len(calls) == 2
