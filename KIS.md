# 한투(KIS) Open API 연결 — 진행 기록

조회 전용. 앱키·시크릿만 쓰고 계좌번호(CANO)는 쓰지 않는다. 주문·잔고 API는 구현하지 않는다.

## 시험 도구
- `kis_probe.py` — `--reach`(키 없이 서버 도달만) / 기본(토큰 → 005930 일봉 1페이지). 요약만 출력, 키·토큰 출력 안 함.
- `.github/workflows/kis-probe.yml` — 수동 실행(실전/모의 선택). Secrets `KIS_APP_KEY`, `KIS_APP_SECRET`.

## 결과 (2026-12-16)
| 위치 | 출발지 | 결과 |
|---|---|---|
| GitHub Actions | US Oregon, AWS | 실전·모의 모두 한투 게이트웨이 응답 `HTTP 403 EGW00103 유효하지 않은 AppKey`(가짜 키라 정상) → **해외 IP 차단 없음** |
| Claude Code 클라우드 | 에이전트 프록시 | 허용 목록에 두 호스트 추가 후에도 CONNECT 200 → TLS 단계에서 연결 리셋(`ws_closed_mid_exchange`). 443도 동일. 프록시 쪽 문제로 추정(비표준 포트 9443/29443) |

## 남은 일
- 실제 키로 Actions `kis-probe` 실행 → 토큰·일봉 성공 확인
- Claude Code에서 직접 호출 경로 결정 (프록시가 계속 막으면 443 중계 필요)
