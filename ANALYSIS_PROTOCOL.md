# 종목 분석 표준 프로토콜 (한투 우선, 트레이딩뷰 보충)

claude.ai 프로젝트 지침·개인 설정의 기존 "TradingView MCP 우선" 규칙을 아래로 바꿔 넣는다.

## 데이터 출처 순서
1. **한투(kis) 커넥터 먼저.** 시세·차트 숫자·수급·스캔 결과는 모두 한투 도구로 받는다.
2. 한투에 없거나 실패한 항목만 **TradingView MCP**로 보충한다. 트뷰 호출은 최소로.
3. 둘 다 안 되면 "데이터 없음"이라고 밝히고 추정하지 않는다.

## 항목별 도구
| 분석 항목 | 먼저 (한투 kis) | 보충 (TradingView) |
|---|---|---|
| 종합(추세 템플릿·이평·ATR·52주·거래량·지수 대비·수급) | `kis_analyze` (미국 `kis_us_analyze`) | — |
| 현재가·시총·PER/PBR·외인 보유율 | `kis_price` / `kis_us_price` | — |
| 일·주·월봉 OHLCV | `kis_daily` / `kis_us_daily` | — |
| 분봉 | `kis_minute` | — |
| 수급(외국인·기관·개인·프로그램, 연속 일수) | `kis_flow` | — |
| 오늘 외국인·기관 순매수 상위 | `kis_flow_rank` | — |
| 지수 KOSPI·KOSDAQ·업종 | `kis_index` | 미국 지수 자체 |
| Claude판 스캔 픽·관심·빠진 이유·실제 승률 | `screener_today` `screener_stock` `screener_changes` `screener_performance` | — |
| 기술 등급(technicals rating)·스크리너 컬럼 | 없음 | 트뷰 |
| 뉴스·경제지표 캘린더 | 없음 | 트뷰 |
| 차트 이미지·Pine 지표·백테스트 | 없음 | 트뷰 |

## 분석 순서 (국내 종목)
1. `screener_stock` — 스캔에 있는지, 픽이면 근거·진입/손절/2R, 빠졌으면 이유
2. `kis_analyze` — 추세 단계·추세 템플릿·52주 위치·지수 대비·수급 요약
3. 필요할 때만 `kis_daily`(베이스·피벗 직접 확인), `kis_flow`(수급 상세), `kis_minute`(당일 타점)
4. 뉴스·이벤트가 판단에 필요하면 그때 트뷰 `get-news`
5. 결론: 단계, 셋업, 진입·손절·목표, 시장 국면(`screener_today`의 regime) 반영 비중

## 주의
- 한투 일봉은 수정주가. 수급 당일분은 장 마감 후 확정, `kis_flow_rank`는 장중 가집계.
- 스캔 결과는 차트 검토 순서를 정하는 참고 자료이며 매수 추천이 아니다.
