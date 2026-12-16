"""한투(KIS) Open API 조회 전용 클라이언트.

- 앱키·시크릿만 쓴다. 계좌번호를 받지 않고, 시세 조회 경로(ALLOWED_GET)와 토큰 발급 말고는 호출을 거부한다.
- 환경변수: KIS_APP_KEY, KIS_APP_SECRET, KIS_ENV(prod|paper, 기본 prod), KIS_CACHE_DIR(토큰 캐시, 기본 ~/.cache/kis)
"""
from .client import ALLOWED_GET, KisClient, KisError, available, get_client

__all__ = ["ALLOWED_GET", "KisClient", "KisError", "available", "get_client"]
