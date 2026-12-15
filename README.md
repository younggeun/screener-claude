# Claude판 국장 추세추종 스크리너

미너비니(트렌드 템플릿·VCP) · 오닐(CAN SLIM·컵핸들·플랫베이스) · 쿨라메기(주도 모멘텀주 눌림·하이타이트 플래그·EP) ·
와인스타인(30주선 위 2단계 돌파) · 터틀(55일 신고가)을 한 번에 스캔하고, 시장 국면(오닐의 M)과 손절폭(최대 8%)으로 걸러 하루 10개만 보여준다.

- 매 거래일 16:45 KST GitHub Actions 실행 (`.github/workflows/scan.yml`), 결과는 같은 저장소 gh-pages 브랜치 → GitHub Pages
- 공개 저장소면 Actions 시간 무제한, 토큰·Secret 불필요
- 데이터: 네이버 일봉(수정주가), 종목 목록 FinanceDataReader → 네이버, 실적·수급은 후보 종목만 네이버 금융
- 일봉은 Actions 캐시에 두고 매일 최근 10봉만 받는다. 결과는 하루 수십 KB라 저장소가 커지지 않는다.

## 세 판 비교 (`screener/arena.py`)
뮤즈판·GPT판·Claude판 각각 그날 신규 돌파 상위 5개 → 다음 날 시가 진입, 각자 손절(최대 -8%),
5·10·20거래일 종가 청산. 가격은 모두 같은 출처. 결과는 페이지의 '세 판 비교' 탭.

## 과거 검증 (`screener/backtest.py`, `.github/workflows/backtest.yml`)
매일 스캔과 같은 `scan.analyse`를 과거 날짜마다 그날까지의 봉만 넣어 다시 돌린다 (약 1100봉, 앞 300봉은 준비 구간).
돌파·눌림 신호 → 다음 날 시가 진입, 구조 손절(최대 -8%) · 3R 목표 · 20거래일 중 먼저 닿는 쪽 청산, 왕복 비용 0.25%.
기법별·전체 승률, 평균 이익·손실(R), 기대값, 해마다 승률을 `backtest.json`에 쓴다. 기준선은 승률 30%.
한계: 현재 상장 종목만(생존 편향), 그 시점 실적·수급 없음(점수 순위는 재현 안 함), 장중 진입 대신 다음 날 시가.
매달 2일 03:00 KST와 수동 실행. 매일 스캔과 같은 concurrency 그룹이라 겹치지 않는다.

## 로컬 실행
```
pip install -r requirements.txt pytest
python -m pytest -q tests          # 가상 데이터 검증 (네트워크 불필요)
python -m screener.scan --out site --force
```
규칙 수치는 `screener/config.py` 에만 있다. 바꾸면 `STRATEGY_VERSION` 을 올린다.

## 결과 파일 구조 (페이지를 다시 만들 때 참고)

- `reports/DATE.json`
  - `picks[]`: 상위 종목. `evidence.summary`(한 줄 요약), `evidence.sections[]`(제목 + 항목 `{label, value, ok}`; `ok`는 통과 true, 미통과 false, 판정 없음·미확인 null), `risk`(entry, stop, stop_pct, target_2r, target_3r, position_pct, account_risk_pct), `setups[]`, `score.parts`
  - `watch[]`: 관심 종목 요약 (`summary`, `risk`, 점수)
  - `near[]`: 다음 순위 (관심 밖으로 밀린 셋업 종목 → 셋업은 없지만 추세 템플릿 6/8 이상·RS 80 이상인 종목, 최대 50개). `why`에 픽이 아닌 이유
  - `regime`: KOSPI·KOSDAQ 시장 국면
  - `watch[].kinds`, `near[].kinds`: 진입 종류(돌파·눌림·대기). 픽은 `setups[].kind`
  - `diff`: 직전 스캔 대비. `prev_date`(없으면 첫 스캔), `marks{code: {status 신규·유지·상향·하향, from, rank_change, kinds_from}}`, `dropped[]`(직전 픽에서 빠진 종목과 이유)
- `reports/DATE.charts.json`: 종목코드별 최근 120봉 `d,o,h,l,c,v`, 이평선 `ma10/20/50/200`, 표시선 `lines{entry,stop,target_2r,pivot}`, 표시점 `marks[]` (최근 30일치만 보관)
- `arena.json`, `arena-picks.json`: 세 판 비교
- `backtest.json`: 과거 검증. `regime`(방어 국면엔 진입 안 함)·`all` 각각 `전체`와 기법별 `{n, win_rate, pass, avg_win_r, avg_loss_r, expectancy_r, by_year, ...}`

## 페이지 (`docs/`)
- `docs/index.html` 한 파일(휴대폰 우선). 차트는 `docs/vendor/lightweight-charts-4.2.3.js`(Apache-2.0, 펼칠 때만 불러옴)
- `docs/`만 바꿔 main에 올리면 `deploy-page` 워크플로가 스캔 없이 gh-pages에 화면만 올린다
