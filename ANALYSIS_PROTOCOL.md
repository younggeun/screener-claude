# 종목 분석 표준 프로토콜 (한투 우선, 트레이딩뷰 보충)

claude.ai 프로젝트 지침·개인 설정의 기존 "TradingView MCP 우선" 규칙을 아래로 바꿔 넣는다.

## 데이터 출처 순서
1. **한투(kis) 커넥터 먼저.** 시세·차트 숫자·수급·스캔 결과는 모두 한투 도구로 받는다.
2. 한투에 없거나 실패한 항목만 **TradingView MCP**로 보충한다. 트뷰 호출은 최소로.
3. 둘 다 안 되면 "데이터 없음"이라고 밝히고 추정하지 않는다.

## 항목별 도구
| 분석 항목 | 먼저 (한투 kis) | 보충 (TradingView) |
|---|---|---|
| **종목 분석 한 번에**(스캔·국면·종합·수급·실적·뉴스·일봉) | `kis_report` | — |
| 종합(추세 템플릿·이평·ATR·52주·거래량·지수 대비·수급) | `kis_analyze` (미국 `kis_us_analyze`) | — |
| 현재가·시총·PER/PBR·외인 보유율 | `kis_price` / `kis_us_price` | — |
| 일·주·월봉 OHLCV | `kis_daily` / `kis_us_daily` | — |
| 분봉 | `kis_minute` | — |
| 수급(외국인·기관·개인·프로그램, 연속 일수) | `kis_flow` | — |
| 외국인·기관 순매수 상위 (`date`로 지난 날짜) | `kis_flow_rank` | — |
| 실적·추정 실적(매출·영업이익·EPS·PER·ROE)·투자의견 | `kis_fundamentals` | — |
| 종목 뉴스 제목 | `kis_news` | 뉴스 본문 |
| 업종 순위(1일·1주·1개월·3개월, 지수 대비) | `kis_sectors` (`live=True`면 실시간) | — |
| 지수 KOSPI·KOSDAQ·업종 일봉 | `kis_index` | — |
| 미국 지수(S&P500·나스닥·다우)·원달러 환율 | `kis_global` | 그 밖의 해외 지수 |
| 개장일·휴장일 | `kis_market_calendar` | — |
| Claude판 스캔 픽·관심·빠진 이유·실제 승률 | `screener_today` `screener_stock` `screener_changes` `screener_performance` | — |
| 기술 등급(technicals rating)·스크리너 컬럼 | 없음 | 트뷰 |
| 경제지표 캘린더 | 없음 | 트뷰 |
| 차트 이미지·Pine 지표·백테스트 | 없음 | 트뷰 |

## 분석 순서 (국내 종목)
1. `kis_report(code, bars=300)` **한 번** — 스캔 위치(픽이면 근거·진입/손절/2R, 빠졌으면 이유)·시장 국면(비중)·
   추세 단계·추세 템플릿·52주 위치·지수 대비·수급 상세·실적·투자의견·뉴스 제목·일봉 300개가 한꺼번에 온다.
   (예전 순서 screener_stock → kis_analyze → kis_daily → kis_flow → kis_fundamentals → kis_news → screener_today 를 대신함.
   도구를 따로 부를 때마다 왕복 시간이 붙고, 한투가 초당 ~2건만 받아 줘서 한 번에 받는 게 빠르다)
2. `kis_sectors` — 종목이 속한 업종이 시장보다 강한지 (주도 업종인지)
3. 필요할 때만 `kis_daily` 500개·주봉(일봉 300개까지는 1번에서 받아 둔 것이라 다시 부를 필요 없음), `kis_minute`(당일 타점)
4. 뉴스 본문·경제 일정이 판단에 필요할 때만 트뷰
5. 결론: 단계, 셋업, 진입·손절·목표, 시장 국면(`regime`) 반영 비중

## 시장 점검 (장 전·장 후)
1. `kis_market_calendar` — 오늘 개장 여부, 다음 개장일
2. `kis_global` — 간밤 미국 지수·환율
3. `screener_today` — 국면(regime)·픽
4. `kis_sectors` — 강한 업종·약한 업종, `kis_flow_rank` — 외국인·기관이 사는 종목

## 주의
- 한투 일봉은 수정주가. 수급 당일분은 장 마감 후 확정, `kis_flow_rank`는 장중 가집계이고 장 시작 전엔 비어 있어 전날 저장분을 보여준다.
- `kis_sectors` 저장 순위는 매일 장 마감 스캔 때 갱신된다. `live=True`는 당일 등락만 있고 장 시작 전엔 0.
- `kis_fundamentals`의 E 연도는 증권사 추정치. 추정치가 없는 종목(중소형주)은 실적만 나온다.
- 스캔 결과는 차트 검토 순서를 정하는 참고 자료이며 매수 추천이 아니다.
