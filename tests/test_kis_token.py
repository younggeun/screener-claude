"""한투 토큰 이어 쓰기: 암호문에 토큰이 안 보이고, 같은 시크릿으로만 풀리고, 곧 끝날 토큰은 안 쓴다."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SH = Path(__file__).resolve().parent.parent / ".github/actions/kis-token/token.sh"
NAME = "token-prod-0123456789ab.json"
pytestmark = pytest.mark.skipif(not (shutil.which("openssl") and shutil.which("jq")), reason="openssl·jq 필요")


def run(mode, enc, d, secret="s3cret", out=None):
    env = {**os.environ, "KIS_APP_SECRET": secret, **({"GITHUB_OUTPUT": str(out)} if out else {})}
    r = subprocess.run(["bash", str(SH), mode, str(enc), str(d)], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "TOKENVALUE" not in r.stdout + r.stderr
    return r.stdout


def seal(tmp, hours):
    d = tmp / "a"
    d.mkdir()
    (d / NAME).write_text(json.dumps({"access_token": "TOKENVALUE", "expires_at": time.time() + hours * 3600}))
    run("seal", tmp / "t.enc", d, out=tmp / "o")
    assert "save=true" in (tmp / "o").read_text()
    return tmp / "t.enc"


def test_round_trip(tmp_path):
    enc = seal(tmp_path, 20)
    assert b"TOKENVALUE" not in enc.read_bytes() and b"access_token" not in enc.read_bytes()
    b = tmp_path / "b"
    assert "이어 씀" in run("open", enc, b)
    assert json.loads((b / NAME).read_text())["access_token"] == "TOKENVALUE"
    assert (b / NAME).stat().st_mode & 0o077 == 0
    assert "저장 안 함" in run("seal", tmp_path / "x.enc", b) and not (tmp_path / "x.enc").exists()
    (b / NAME).write_text(json.dumps({"access_token": "N", "expires_at": time.time() + 86400}))      # 중간에 새로 발급되면 다시 저장
    assert "암호화해 저장" in run("seal", tmp_path / "x.enc", b)


def test_not_reused(tmp_path):
    enc = seal(tmp_path, 2)
    b = tmp_path / "b"
    assert "곧 끝나는" in run("open", enc, b) and not (b / NAME).exists()
    assert "풀 수 없음" in run("open", enc, b, secret="other") and not (b / NAME).exists()
    assert "없음" in run("open", tmp_path / "none", b)


def test_client_reads_shared_token(tmp_path, monkeypatch):
    """파일 이름·형식이 KisClient 가 읽는 것과 같다 → 발급을 부르지 않는다."""
    from kis.client import KisClient
    c = KisClient("k", "s", cache_dir=tmp_path / "a")
    (tmp_path / "a").mkdir()
    c._token_file().write_text(json.dumps({"access_token": "TOKENVALUE", "expires_at": time.time() + 80000}))
    run("seal", tmp_path / "t.enc", tmp_path / "a")
    run("open", tmp_path / "t.enc", tmp_path / "b")
    c2 = KisClient("k", "s", cache_dir=tmp_path / "b")
    monkeypatch.setattr(c2.session, "post", lambda *a, **k: pytest.fail("발급을 부름"))
    assert c2.token() == "TOKENVALUE"


def test_issue_retries_only_when_not_connected(tmp_path, monkeypatch):
    import requests
    from kis import client
    c = client.KisClient("k", "s", cache_dir=tmp_path)
    monkeypatch.setattr(client.time, "sleep", lambda s: None)
    n = []

    class R:
        status_code = 200
        headers = {}

        def json(self):
            return {"access_token": "T", "expires_in": 86400}

    def post(*a, **k):
        n.append(1)
        if len(n) < 3:
            raise requests.exceptions.ConnectTimeout("x")
        return R()
    monkeypatch.setattr(c.session, "post", post)
    assert c.token() == "T" and len(n) == 3
    d = client.KisClient("k", "s", cache_dir=tmp_path / "d")
    m = []
    monkeypatch.setattr(d.session, "post", lambda *a, **k: m.append(1) or (_ for _ in ()).throw(requests.exceptions.ReadTimeout("x")))
    with pytest.raises(requests.exceptions.ReadTimeout):       # 응답만 못 받은 때는 발급됐을 수 있어 다시 안 부름
        d.token()
    assert len(m) == 1
