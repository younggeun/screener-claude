# 한투(KIS) Open API 연결 — 진행 기록

조회 전용. 앱키·시크릿만 쓰고 계좌번호(CANO)는 쓰지 않는다. 주문·잔고 API는 구현하지 않는다.

## 시험 도구
- `kis_probe.py` — `--reach`(키 없이 서버 도달만) / 기본(토큰 → 005930 일봉 1페이지). 요약만 출력, 키·토큰 출력 안 함.
- `.github/workflows/kis-probe.yml` — 수동 실행(실전/모의 선택). Secrets `KIS_APP_KEY`, `KIS_APP_SECRET`.

## 결과 (2026-12-16)
| 위치 | 출발지 | 결과 |
|---|---|---|
| GitHub Actions (실전 키) | US Oregon, AWS | 토큰 발급 0.55초, 삼성전자 일봉 100봉(최신 2026-12-16), `selftest` 11개 항목 모두 성공 |
| GitHub Actions | US Oregon, AWS | 실전·모의 모두 한투 게이트웨이 응답 `HTTP 403 EGW00103 유효하지 않은 AppKey`(가짜 키라 정상) → **해외 IP 차단 없음** |
| Claude Code 클라우드 | 에이전트 프록시 | 허용 목록에 두 호스트 추가 후에도 CONNECT 200 → TLS 단계에서 연결 리셋(`ws_closed_mid_exchange`). 443도 동일. 프록시 쪽 문제로 추정(비표준 포트 9443/29443) |

## 조회 모듈 `kis/` (Step 2 1차)
- `kis/client.py` `KisClient`: 허용된 시세 경로 8개 + 토큰 발급만 호출 (그 밖은 `NOT_ALLOWED`로 거부)
- 토큰은 파일 캐시(600) + 파일 잠금으로 프로세스 사이에서도 한 번만 발급, 만료 10분 전 재발급
- 초당 호출: 실전 8, 모의 2 (공식 한도보다 낮게, 2026-12-28 에 다시 잼). `EGW00201`(초당 초과)·5xx·토큰 만료는 재시도
- CLI: `python -m kis price|daily|index|investor|minute|us-price|us-daily|selftest` (CSV/JSON 출력)
- 스크리너: `screener/data.py` 일봉·지수는 키가 있으면 한투(KRX 종가) 먼저, 실패하면 네이버. `SCREENER_SOURCE=naver`면 네이버 먼저 (네이버 일봉은 넥스트레이드 시간외가 섞여 종가가 KRX와 다름)

## 분석 항목 매핑 (Step 3 — 실전 키 `selftest` 2026-12-16 확인)
| 분석 항목 | 한투 | 대체(트뷰) | 비고 |
|---|---|---|---|
| 국내 현재가·시총·PER/PBR·52주 고저·외인 소진율 | `price` | — | |
| 국내 일·주·월봉 OHLCV(수정주가) | `daily` | — | 100봉씩 이어받기 |
| 국내 분봉 | `minute`(당일·과거일) | — | 과거 분봉은 실전 키·최근 1년 |
| 외인·기관·개인 순매수 | `investor` | — | 최근 약 30거래일, 당일분은 장 마감 후 |
| KOSPI·KOSDAQ·KOSPI200·업종 지수 | `index` | — | 한 번에 50봉 (주식은 100) |
| 이평·RS·ATR·거래량 비율 등 기술지표 | OHLCV로 직접 계산 | — | `screener/indicators.py` 재사용 |
| 미국 현재가·일·주·월봉 | `us-price`, `us-daily` | 실패 시 트뷰 | 동작 확인. 실시간/지연 여부는 미확인 |
| 미국 지수(S&P500·나스닥 지수 자체) | 미구현 | 트뷰 | ETF(SPY·QQQ)로 대체 가능 |
| 기술 등급(technicals rating)·스크리너 컬럼 | 없음 | 트뷰 | |
| 뉴스·경제지표 캘린더 | 없음 | 트뷰 | |
| 차트 이미지·Pine 지표·백테스트 | 없음 | 트뷰 | |

## 원격 MCP 서버 `kis_mcp/` (Render 무료)
- 도구: `kis_report`(종목 분석 한 번에) `kis_price` `kis_daily` `kis_index` `kis_investor` `kis_minute` `kis_analyze` `kis_us_price` `kis_us_daily` `kis_us_analyze`
- `kis_analyze`: 이평 10/20/50/150/200·추세 템플릿 7항목·ATR·ADR·52주 위치·거래량 배수·기간 수익률·소속 지수 대비 초과수익·RS선 신고가·수급 5/20일 합
- 접속: `https://screener-kis-mcp.onrender.com/mcp/<MCP_TOKEN>` (claude.ai 커넥터) 또는 `/mcp` + `Authorization: Bearer <MCP_TOKEN>` (Claude Code는 환경 Network secret으로 프록시가 헤더를 붙임). 비밀값 없으면 404, 접속 로그 끔
- 배포: `render.yaml` Blueprint, `kis/` `kis_mcp/` `Dockerfile` 바뀔 때만 자동 재배포. 깨우기: `kis-mcp-keepalive` 10분마다
- 검증: Actions에서 Render와 같은 Docker 이미지로 실데이터 10개 도구 성공 (2026-12-16)

## 디스코드 포럼 게시 `kis_mcp/discord.py` (2026-12-19)
- 도구: `discord_post(code, name, content, image_id|svg)` — 사용자가 "올려"라고 할 때만. 종목마다 포럼 글 하나: 있으면 새 메시지로 달아 포럼 맨 위로, 없으면 `종목명 (코드)` 글을 새로 세움. 2000자 넘으면 나눠 올림
- 그림: `discord_image_slot` → 셸에서 `curl --data-binary @level_map.png <upload_url>` → `image_id`로 게시 (10분·1회·8MB). 셸에서 서버 주소로 못 나가면 `svg=` 원문을 넘기면 서버가 PNG(2배, Noto CJK 글꼴)로 바꿔 붙임
- 종목→글 목록: 웹훅은 글 목록을 못 읽고 무료 Render는 디스크가 없어서, 포럼 안 `📒 종목 목록 (자동)` 글의 첫 메시지에 붙은 `index.json`을 저장소로 씀 (웹훅은 자기 메시지를 읽고 고칠 수 있음, 고쳐도 순서는 안 바뀜)
- 환경변수: `DISCORD_WEBHOOK_URL`(비밀, 응답·오류 문구에 안 남김), `DISCORD_INDEX_THREAD`(첫 게시 때 응답 notes로 알려 주는 목록 글 id. 안 넣으면 서버가 잠들 때마다 목록을 새로 만듦)
- 예전 글이 지워졌거나 닫혀(잠겨) 있으면 새 글을 세우고 목록을 고침

## Claude 전용 Slack 봇 `kis_mcp/slack.py` (2026-12-20)
- 목적: Claude가 Slack에 쓰는 글을 Young 계정이 아니라 'Claude' 봇 명의로 → 휴대폰 알림이 오고 bot_id로 AI 발신자 구분. 읽기·검색은 기존 Slack 커넥터 그대로
- 도구: `slack_bot_health()` (auth.test: team_id, bot_id, user_id, 허용 채널), `slack_bot_post(channel_id, text, idempotency_key, thread_ts="", reply_broadcast=False)` (chat.postMessage, 성공 시 ts·permalink·bot_id)
- 허용 채널만 게시 (`CLAUDE_SLACK_ALLOWED_CHANNELS`, 비면 전부 거절). 실패는 오류 그대로 돌려줌, 다른 계정으로 대신 보내는 길 없음
- 중복 방지: 같은 idempotency_key는 다시 안 보내고 첫 결과를 `duplicate=true`로 돌려줌. 같은 키에 다른 내용은 거절. 보낸 뒤 응답을 못 받으면 '불확실'로 기억해 같은 키로는 재발송 안 함. 기억은 서버 메모리(24시간)라 무료 서버가 잠들거나 재배포되면 지워짐 → 글마다 metadata(`claude_bot_post`, idempotency_key)를 실어 둠
- 환경변수: `CLAUDE_SLACK_BOT_TOKEN`(xoxb-, 비밀: 응답·오류 문구에 안 남김), `CLAUDE_SLACK_ALLOWED_CHANNELS`(쉼표 구분 채널 id)
- 봇 스코프: `chat:write`만 (auth.test·chat.getPermalink는 스코프 불필요)

## 남은 일
- `kis-probe.yml`의 push 트리거는 작업 브랜치 전용 (main엔 영향 없음)
- Claude Code에서 직접 호출 경로 결정 (프록시가 계속 막으면 443 중계 필요)
