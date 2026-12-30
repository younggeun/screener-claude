"""한투 서버에 접속되는지만 본다 (토큰·시세 호출 없음, 키도 안 쓴다).

GitHub 이 배정한 컴퓨터 한 대가 한투에 전혀 접속하지 못할 때가 있다 (2026-12-30 18:10: 1시간 45분 내내 ConnectTimeout,
그사이 다른 컴퓨터는 바로 됨). 그런 컴퓨터는 기다려도 낫지 않으므로 스캔을 시작하기 전에 알아보고 바꾼다 (scan.yml).
"""
from __future__ import annotations

import argparse
import sys
import time

import requests

from .client import BASE

TRY, REST = 10, 10          # 한 번에 기다리는 초, 다시 해 보기까지 쉬는 초


def reach(url: str, limit: float, get=requests.get, clock=time.monotonic, sleep=time.sleep) -> bool:
    """limit 초 안에 한 번이라도 응답이 오면 True. 어떤 응답이든 (404 도) 접속은 된 것이다."""
    end, n = clock() + limit, 0
    while True:
        n += 1
        try:
            get(url, timeout=(TRY, TRY), allow_redirects=False)
            print(f"[한투 접속] {n}번째에 됨", flush=True)
            return True
        except requests.RequestException as e:
            print(f"[한투 접속] {n}번째 안 됨: {type(e).__name__}", flush=True)
        if clock() + REST >= end:
            return False
        sleep(REST)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=float, default=180)
    ap.add_argument("--url", default=BASE["prod"])
    a = ap.parse_args(argv)
    return 0 if reach(a.url, a.limit) else 1


if __name__ == "__main__":
    sys.exit(main())
