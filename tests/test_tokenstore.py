"""조회 서버의 토큰 보관: 꺼졌다 켜져도 이어 쓰고, 암호문에 토큰이 안 보이고, 보관소가 고장 나도 평소처럼 발급한다."""
import json
import time

import pytest

from kis import tokenstore as ts
from kis.client import KisClient

pytest.importorskip("cryptography")


class DB:
    def __init__(self):
        self.d, self.ex = {}, None

    def get(self, k):
        return self.d.get(k)

    def set(self, k, v, ex):
        self.d[k], self.ex = v, ex


class R:
    status_code = 200

    def __init__(self, t):
        self.t = t

    def json(self):
        return {"access_token": self.t, "expires_in": 86400}


@pytest.fixture
def world(monkeypatch):
    db, issued = DB(), []
    monkeypatch.setenv("KIS_TOKEN_STORE", "redis://x")
    monkeypatch.setattr(ts, "_db", lambda: db)
    monkeypatch.setattr(KisClient, "_issue", lambda self: issued.append(1) or R(f"TOKENVALUE{len(issued)}"))
    return db, issued


def test_survives_restart(world, tmp_path, capsys):
    db, issued = world
    assert KisClient("k", "s", cache_dir=tmp_path / "a").token() == "TOKENVALUE1"
    assert KisClient("k", "s", cache_dir=tmp_path / "b").token() == "TOKENVALUE1" and len(issued) == 1     # 빈 폴더로 다시 켜짐
    blob = b"".join(db.d.values())
    assert b"TOKEN" not in blob and 86000 < db.ex <= 86400
    c = KisClient("k", "s", cache_dir=tmp_path / "c")
    c.token()
    c._last_issue = -1e9
    assert c.token(force=True) == "TOKENVALUE2"                                                             # 한투가 거절한 토큰은 새로 받아 덮어씀
    assert KisClient("k", "s", cache_dir=tmp_path / "d").token() == "TOKENVALUE2" and len(issued) == 2
    assert "TOKENVALUE" not in capsys.readouterr().out


def test_not_reused(world, tmp_path, monkeypatch):
    db, issued = world
    n = KisClient("k", "s", cache_dir=tmp_path)._token_file().stem
    db.d[n] = ts._box("s").encrypt(json.dumps({"access_token": "OLD", "expires_at": time.time() + 60}).encode())
    assert KisClient("k", "s", cache_dir=tmp_path / "a").token() == "TOKENVALUE1"                           # 곧 끝남
    assert KisClient("k", "other", cache_dir=tmp_path / "b").token() == "TOKENVALUE2"                       # 시크릿이 다르면 못 풂

    def boom():
        raise OSError("redis://secret-host")
    monkeypatch.setattr(ts, "_db", boom)
    assert KisClient("k", "s", cache_dir=tmp_path / "c").token() == "TOKENVALUE3"                           # 보관소 고장


def test_off_without_setting(monkeypatch):
    monkeypatch.delenv("KIS_TOKEN_STORE", raising=False)
    monkeypatch.setattr(ts, "_db", lambda: 1 / 0)
    assert ts.load("n", "s") is None and ts.save("n", "s", {}) is None
