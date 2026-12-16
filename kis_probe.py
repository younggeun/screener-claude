"""한투(KIS) Open API 접속 시험 — 조회 전용.

  python kis_probe.py            # 토큰 발급 → 삼성전자(005930) 일봉 1페이지
  python kis_probe.py --reach    # 키 없이 서버까지 닿는지만 (가짜 키로 토큰 요청 → 한투 에러 응답이 오면 '닿음')

환경변수: KIS_APP_KEY, KIS_APP_SECRET, KIS_ENV (prod | paper, 기본 prod)
계좌번호(CANO)는 쓰지 않는다 → 이 스크립트로는 주문이 나갈 수 없다.
키·토큰 값은 절대 출력하지 않는다. 토큰은 ~/.cache/kis/ 에 600 권한으로 캐시 (발급 1분 1회 제한 대비).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import requests

BASE = {
    "prod": "https://openapi.koreainvestment.com:9443",
    "paper": "https://openapivts.koreainvestment.com:29443",
}
TOKEN_PATH = "/oauth2/tokenP"
DAILY_PATH = "/uapi/domestic-stock/v1/quotations/inquire-daily-itemchartprice"
DAILY_TR = "FHKST03010100"
CACHE_DIR = Path(os.environ.get("KIS_CACHE_DIR", Path.home() / ".cache" / "kis"))
KST = dt.timezone(dt.timedelta(hours=9))


def out(**kv) -> None:
    print(" ".join(f"{k}={v}" for k, v in kv.items()), flush=True)


def kis_error(r: requests.Response) -> dict:
    """한투 에러 필드만 뽑는다 (본문 전체는 출력하지 않음)."""
    try:
        j = r.json()
    except ValueError:
        return {"body": "non-json", "len": len(r.content)}
    keys = ("rt_cd", "msg_cd", "msg1", "error_code", "error_description")
    return {k: j[k] for k in keys if k in j}


def net_error(e: Exception) -> str:
    s = str(e)
    if isinstance(e, requests.exceptions.ProxyError) or "Tunnel connection failed" in s:
        return f"PROXY_REFUSED ({type(e).__name__}) — Claude Code 네트워크 허용 목록 문제, 한투 차단 아님"
    if isinstance(e, requests.exceptions.ConnectTimeout):
        return "CONNECT_TIMEOUT — 해외 IP 차단(패킷 드롭) 가능성"
    if isinstance(e, requests.exceptions.SSLError):
        return f"SSL_ERROR ({type(e).__name__})"
    if isinstance(e, requests.exceptions.ConnectionError):
        if os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"):
            # Claude Code 프록시는 허용 안 된 호스트도 '연결 리셋'으로 끊는다 → [agent-proxy] 로그로 구분
            return "CONNECTION_ERROR via proxy — 프록시 거부(허용 목록)인지 한투 차단인지 [agent-proxy] 로그로 확인"
        return f"CONNECTION_ERROR ({type(e).__name__}) — 연결 거부/리셋, 해외 IP 차단 가능성"
    return f"{type(e).__name__}"


# ---------- 토큰 ----------
def _cache_file(env: str, appkey: str) -> Path:
    h = hashlib.sha256(appkey.encode()).hexdigest()[:12]
    return CACHE_DIR / f"token-{env}-{h}.json"


def load_cached(env: str, appkey: str) -> str | None:
    f = _cache_file(env, appkey)
    try:
        j = json.loads(f.read_text())
    except (OSError, ValueError):
        return None
    if j.get("expires_at", 0) - time.time() > 600:  # 10분 이상 남았을 때만 재사용
        return j["access_token"]
    return None


def save_cached(env: str, appkey: str, token: str, expires_in: int) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CACHE_DIR, 0o700)
    f = _cache_file(env, appkey)
    tmp = f.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"access_token": token, "expires_at": time.time() + expires_in}, fh)
    tmp.replace(f)


def issue_token(base: str, appkey: str, secret: str) -> tuple[requests.Response | None, float, str | None]:
    t0 = time.monotonic()
    try:
        r = requests.post(
            base + TOKEN_PATH,
            json={"grant_type": "client_credentials", "appkey": appkey, "appsecret": secret},
            headers={"content-type": "application/json; charset=utf-8"},
            timeout=(10, 20),
        )
        return r, time.monotonic() - t0, None
    except requests.RequestException as e:
        return None, time.monotonic() - t0, net_error(e)


# ---------- 일봉 ----------
def daily(base: str, appkey: str, secret: str, token: str, code: str) -> int:
    today = dt.datetime.now(KST).date()
    params = {
        "FID_COND_MRKT_DIV_CODE": "J",
        "FID_INPUT_ISCD": code,
        "FID_INPUT_DATE_1": (today - dt.timedelta(days=200)).strftime("%Y%m%d"),
        "FID_INPUT_DATE_2": today.strftime("%Y%m%d"),
        "FID_PERIOD_DIV_CODE": "D",
        "FID_ORG_ADJ_PRC": "0",
    }
    headers = {
        "content-type": "application/json; charset=utf-8",
        "authorization": f"Bearer {token}",
        "appkey": appkey,
        "appsecret": secret,
        "tr_id": DAILY_TR,
        "custtype": "P",
    }
    t0 = time.monotonic()
    try:
        r = requests.get(base + DAILY_PATH, params=params, headers=headers, timeout=(10, 20))
    except requests.RequestException as e:
        out(step="daily", ok=False, error=net_error(e), sec=f"{time.monotonic() - t0:.2f}")
        return 1
    sec = f"{time.monotonic() - t0:.2f}"
    err = kis_error(r)
    if r.status_code != 200 or err.get("rt_cd") != "0":
        out(step="daily", ok=False, http=r.status_code, sec=sec, **err)
        return 1
    bars = [b for b in r.json().get("output2", []) if b.get("stck_bsop_date")]
    latest = max(bars, key=lambda b: b["stck_bsop_date"]) if bars else {}
    out(step="daily", ok=True, http=r.status_code, sec=sec, code=code, bars=len(bars),
        latest=latest.get("stck_bsop_date"), close=latest.get("stck_clpr"),
        tr_cont=r.headers.get("tr_cont", ""), msg1=err.get("msg1", ""))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reach", action="store_true", help="키 없이 서버 도달 여부만 시험")
    ap.add_argument("--code", default="005930")
    ap.add_argument("--no-cache", action="store_true", help="캐시 토큰 무시하고 새로 발급")
    a = ap.parse_args()

    env = os.environ.get("KIS_ENV", "prod").strip().lower()
    if env not in BASE:
        out(step="config", ok=False, error=f"KIS_ENV must be prod|paper (got {env!r})")
        return 2
    base = BASE[env]
    out(step="config", env=env, host=base.split("//")[1])

    if a.reach:
        r, sec, neterr = issue_token(base, "reach-test", "reach-test")
        if neterr:
            out(step="reach", ok=False, error=neterr, sec=f"{sec:.2f}")
            return 1
        # 가짜 키라 실패가 정상. 한투 형식의 에러가 오면 서버까지 닿은 것.
        out(step="reach", ok=True, http=r.status_code, sec=f"{sec:.2f}", **kis_error(r))
        return 0

    appkey = os.environ.get("KIS_APP_KEY", "").strip()
    secret = os.environ.get("KIS_APP_SECRET", "").strip()
    if not appkey or not secret:
        out(step="config", ok=False, error="KIS_APP_KEY / KIS_APP_SECRET 환경변수 없음")
        return 2

    token = None if a.no_cache else load_cached(env, appkey)
    if token:
        out(step="token", ok=True, source="cache")
    else:
        r, sec, neterr = issue_token(base, appkey, secret)
        if neterr:
            out(step="token", ok=False, error=neterr, sec=f"{sec:.2f}")
            return 1
        j = {}
        try:
            j = r.json()
        except ValueError:
            pass
        if r.status_code != 200 or "access_token" not in j:
            out(step="token", ok=False, http=r.status_code, sec=f"{sec:.2f}", **kis_error(r))
            return 1
        token = j["access_token"]
        expires_in = int(j.get("expires_in", 86400))
        save_cached(env, appkey, token, expires_in)
        out(step="token", ok=True, source="issued", http=r.status_code, sec=f"{sec:.2f}",
            expires_in=expires_in, expires_at=j.get("access_token_token_expired", ""))

    return daily(base, appkey, secret, token, a.code)


if __name__ == "__main__":
    sys.exit(main())
