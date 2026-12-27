"""한투 토큰을 서버 밖에 보관 (Render 조회 서버용). 무료 서버는 안 쓰면 꺼지고 임시 폴더가 지워져서, 켜질 때마다 새로 받지 않게 한다.

환경변수 KIS_TOKEN_STORE (redis://…) 가 있을 때만 쓴다. 토큰은 KIS_APP_SECRET 에서 만든 키로 암호화해 넣는다.
저장소가 안 되면 조용히 넘어가고 평소처럼 새로 발급한다. 로그에는 오류 종류만 남긴다.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time

SALT = b"screener-kis-token"


def _box(secret: str):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(hashlib.pbkdf2_hmac("sha256", secret.encode(), SALT, 200_000)))


def _db():
    import redis
    return redis.Redis.from_url(os.environ["KIS_TOKEN_STORE"].strip(), socket_connect_timeout=3, socket_timeout=3)


def on() -> bool:
    return bool(os.environ.get("KIS_TOKEN_STORE", "").strip())


def load(name: str, secret: str) -> dict | None:
    """보관한 {access_token, expires_at}. 없거나 못 풀면 None."""
    if not on():
        return None
    try:
        raw = _db().get(name)
        if not raw:
            print("[토큰] 보관한 토큰 없음", flush=True)
            return None
        j = json.loads(_box(secret).decrypt(raw))
        j = {"access_token": str(j["access_token"]), "expires_at": float(j["expires_at"])}
        print(f"[토큰] 이어 씀 (남은 시간 {max(0, j['expires_at'] - time.time()) / 3600:.0f}시간)", flush=True)
        return j
    except Exception as e:  # noqa: BLE001
        print(f"[토큰] 보관소 읽기 실패: {type(e).__name__}", flush=True)
        return None


def save(name: str, secret: str, tok: dict) -> None:
    if not on():
        return
    try:
        left = int(tok["expires_at"] - time.time())
        if left > 0:
            _db().set(name, _box(secret).encrypt(json.dumps(tok).encode()), ex=left)
            print("[토큰] 새로 받은 토큰을 보관", flush=True)
    except Exception as e:  # noqa: BLE001
        print(f"[토큰] 보관소 쓰기 실패: {type(e).__name__}", flush=True)
