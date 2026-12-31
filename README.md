# Claude판 국장 추세추종 스크리너

미너비니(트렌드 템플릿·VCP) · 오닐(CAN SLIM·컵핸들·플랫베이스) · 쿨라메기(주도 모멘텀주 눌림·하이타이트 플래그·EP) ·
와인스타인(30주선 위 2단계 돌파) · 터틀(55일 신고가)을 한 번에 스캔하고, 시장 국면(오닐의 M)과 손절폭(최대 8%)으로 걸러 하루 10개까지만 '오늘 픽'으로 보여준다.

지금 버전은 1.2 (`research/VERSIONS.md`). 지금 상태와 할 일은 `research/HANDOFF.md`, 시험 기록은 `research/TESTS.md`, 지킬 약속은 `CLAUDE.md`.

- 매 거래일 18:10 KST 실행: Cloudflare Worker(`cloudflare/worker`, 배포는 `cf-worker.yml`)가 `scan.yml`을 부름 (19:10·19:40·20:30 Worker 예비, GitHub 예약은 비상용, 21:05 누락 감시). Render MCP 10분 깨우기와 차트(Chart 저장소) 시세 갱신 요청도 Worker
- 결과는 같은 저장소 gh-pages 브랜치(데이터 보관) → Cloudflare Pages https://screener-claude.pages.dev 로 배포 (`.github/actions/cf-pages`). GitHub Pages는 2026-12-22에 끔
  - 종목별 캔들 차트 파일은 매일 전부 바뀌어 gh-pages 대신 `cfdata` 브랜치(커밋 하나로 덮어씀)에 두고 Cloudflare 배포 때만 얹음
- 시크릿: KIS_APP_KEY/SECRET, 텔레그램, CLOUDFLARE_API_TOKEN/ACCOUNT_ID, GH_DISPATCH_TOKEN(Worker의 스캔·차트 갱신 요청용, fine-grained·이 저장소와 Chart의 Actions만·만료 없음)
- 데이터: 한투(KIS) 일봉(KRX 종가·수정주가, 키 없거나 실패하면 네이버 일봉), 종목 목록 FinanceDataReader → 네이버(코스피·코스닥, 코스닥 글로벌 포함. 우선주·스팩·리츠·인프라 펀드·코넥스 제외), 실적·수급은 후보 종목만 네이버 금융
  - 네이버 일봉은 넥스트레이드 시간외 거래가 섞여 종가가 KRX 공식 종가와 대부분 날짜에서 다르다 (평균 0.9%, 최대 약 4%). 그래서 2026-12-17부터 한투를 먼저 쓴다. 리포트 `price_source`에 출처별 건수
  - 한투도 KRX 애프터마켓(2026-09-14 시작, 16:00~20:00) 뒤에는 오늘 종가·고가·저가에 애프터마켓 가격이 섞이고, 그날 밤까지 돌아오지 않는다 (2026-12-28 20:04 확인, 다음 날 아침엔 정규장 값). 그래서 15:40~15:59 에 정규장 봉을 저장해 두고(`close-snap.yml`) 스캔이 그 값을 쓴다. 같은 때 지난 날 일봉도 새로 맞춰 두어 저녁 스캔은 오늘 봉만 붙인다. 저장분이 없으면 1분봉으로 되살린다 (`screener/regular.py`, 스캔이 20~75분 더 걸림). 한투에 접속이 안 되면 다른 컴퓨터에서 다시 한다 (`tools/snap_reach.sh`). 마지막에 15:30 분봉과 다시 맞춰 본다 (`screener/closecheck.py`). 거래량은 한투 값 그대로 (지난 날 거래량에도 애프터마켓이 들어 있음)
- 일봉은 Actions 캐시에 두고 매일 최근 10봉만 받는다. 결과는 하루 수십 KB라 저장소가 커지지 않는다.

## 세 판 비교 (`screener/arena.py`)
뮤즈판·GPT판·Claude판 각각 그날 신규 돌파 상위 5개 → 다음 날 시가 진입, 각자 손절(최대 -8%),
5·10·20거래일 종가 청산. 가격은 모두 같은 출처. 결과는 페이지의 '세 판 비교' 탭.
같은 진입·손절로 '손절보다 2R에 먼저 닿은 비율'(실제 승률 규칙)도 `arena.json`의 `win2r`에 쓴다.

## 실제 승률 (`screener/track.py`)
페이지의 첫 지표. 2026-12-15부터 실제로 올라간 픽(상위 10)과 관심(11~40위)을 매일 스캔 뒤 다시 채점한다.
- 진입: 돌파·눌림은 다음 거래일 시가, 대기는 10거래일 안에 카드 진입가를 처음 넘는 날 그 가격(시가가 위면 시가). 그 전에 손절가에 먼저 닿거나 못 넘으면 미진입.
- 손절은 카드 손절가, 1R = 실제 진입가 − 손절가. 손절가보다 +2R에 먼저 닿으면 승. 같은 날 둘 다 닿으면 손절. 20거래일 동안 둘 다 안 닿으면 승 아님.
- 둘째 숫자: 손절을 지키며 20거래일 들고 있었을 때 플러스인 비율.
- 같은 종목·같은 등급이 연달아 오르면 앞 기록이 끝날 때까지 한 번으로 센다. 기준선 30%, 30건 전은 '표본 적음'.

## 과거 검증 (`screener/backtest.py`, `.github/workflows/backtest.yml`) — 쉬는 중
2026-12-16부터 페이지에서 뺐고 예약 실행도 껐다 (실제 승률로 대체). 코드와 수동 실행은 남겨 둠.
매일 스캔과 같은 `scan.analyse`를 과거 날짜마다 그날까지의 봉만 넣어 다시 돌린다 (약 1100봉, 앞 300봉은 준비 구간).
돌파·눌림 신호 → 다음 날 시가 진입, 구조 손절(최대 -8%) · 3R 목표 · 20거래일 중 먼저 닿는 쪽 청산, 왕복 비용 0.20%(세금만).
기법별·전체 승률, 평균 이익·손실(R), 기대값, 해마다 승률을 `backtest.json`에 쓴다. 기준선은 승률 30%.
한계: 현재 상장 종목만(생존 편향), 그 시점 실적·수급 없음(점수 순위는 재현 안 함), 장중 진입 대신 다음 날 시가.
수동 실행만. 매일 스캔과 같은 concurrency 그룹이라 겹치지 않는다.

## 장중에 도는 것과 알림
- 알림 서버 `screener-alert` (`cloudflare/alert`, 배포는 `cf-alert.yml`, 저장은 Cloudflare D1): MY 를 기기끼리 맞추고, 장중 1분마다 가격을 보고, 저녁에 MY 종목이 종가로 어떻게 끝났는지 한 번 알린다. 규격은 `docs/specs/alerts.md`
  - 묶음: 오늘 픽·MY(처음에 켜짐), 흐름 다섯 묶음·신규상장 첫날 고가(처음에 꺼짐, 신규상장은 시험에서 떨어져 참고용), MY 저녁 알림(켜짐)
- 오늘 수급: 조회 서버(Render)의 `GET /market`(`kis/marketnow.py`)을 알림 서버가 장중 3분마다 모아 `GET /v1/market` 으로 준다
- 장중 화면(`screener/intraday.py`, `intraday.yml`): 하루 세 번 + '새로 받기'. 종가 기록과 승률은 안 바꾼다

## 일정 (`kis/calsnap.py` → `cal/latest.json`)
- `ev` 보호예수·증자 등, `earn` 실적 발표일(예상·확정), `ipo` 공모주, `mac` 매크로. 매크로는 `kis/macro.py` 에 손으로 적은 2027년 표라 해가 바뀌기 전에 다음 해 것을 적는다

## 로컬 실행
```
pip install -r requirements.txt pytest
python -m pytest -q tests          # 가상 데이터 검증 (네트워크 불필요)
(cd cloudflare/alert && npm test)   # 알림 서버와 MY 화면 (node 22)
python -m screener.scan --out site --force   # 한투 키(KIS_APP_KEY/SECRET) 없으면 네이버 일봉
```
규칙 수치는 `screener/config.py` 에만 있다. 바꾸면 `STRATEGY_VERSION` 을 올린다.

## 결과 파일 구조 (페이지를 다시 만들 때 참고)

- `reports/DATE.json`
  - `picks[]`: 상위 종목. `evidence.summary`(한 줄 요약), `evidence.sections[]`(제목 + 항목 `{label, value, ok}`; `ok`는 통과 true, 미통과 false, 판정 없음·미확인 null), `risk`(entry, stop, stop_pct, target_2r, target_3r, position_pct, account_risk_pct), `setups[]`, `score.parts`
  - `watch[]`: 관심 종목 요약 (`summary`, `risk`, 점수)
  - `near[]`: 다음 순위 (관심 밖으로 밀린 셋업 종목 → 셋업은 없지만 추세 템플릿 6/8 이상·RS 80 이상인 종목, 최대 50개). `why`에 픽이 아닌 이유
  - `regime`: KOSPI·KOSDAQ 시장 국면
  - `watch[].kinds`, `near[].kinds`: 진입 종류(돌파·눌림·대기). 픽은 `setups[].kind`
  - `picks[].checklist`: 조건 체크표. `counts{pass,fail,unknown}`, `groups[]{title, items[]{label, value, status pass·fail·unknown}}`. 기본 필터 · 셋업별 조건 · 추세 템플릿 · 상대강도 · 거래량·변동성 · 실적·수급·업종. unknown(데이터 없음)은 통과로 세지 않음. `watch[].check_counts`는 개수만
  - `picks[].breakout`, `watch[].breakout`: 돌파 기준선 `{level, setup, method}` = 돌파 셋업 피벗(직전 봉까지 고가) 중 가장 높은 값, EP 제외. 돌파 셋업이 없으면 null
  - `breakout_check`: 직전 스캔의 돌파 픽·관심이 다음 거래일 확정 종가에서 기준선을 지켰는지. `{from_date, rule, n, failed, items[]{code, name, tier, rank, setup, level, signal_close, next_date, next_close, gap_pct, status 실패·유지·확인 전}}`. 실패 종목이 픽에서 빠지면 `diff.dropped[].reason` 앞에 '돌파 실패'가 붙음 (점수·픽 선정은 그대로)
  - `diff`: 직전 스캔 대비. `prev_date`(없으면 첫 스캔), `marks{code: {status 신규·유지·상향·하향, from, rank_change, kinds_from}}`, `dropped[]`(직전 픽에서 빠진 종목과 이유)
- `reports/DATE.charts.json`: 종목코드별 최근 120봉 `d,o,h,l,c,v`, 이평선 `ma10/20/50/200`, 표시선 `lines{entry,stop,target_2r,pivot}`, 표시점 `marks[]` (최근 30일치만 보관)
- `arena.json`, `arena-picks.json`: 세 판 비교
- `track.json`: 실제 승률. `groups.픽|관심.all/by_method/by_kind` = `{n, wins, win_rate, n20, pos20, avg20, open, waiting, skipped, small, pass}`, `records` 최근 150건
- `backtest.json`(쉬는 중): 과거 검증. `regime`(방어 국면엔 진입 안 함)·`all` 각각 `전체`와 기법별 `{n, win_rate, pass, avg_win_r, avg_loss_r, expectancy_r, by_year, ...}`

## MCP (`kis_mcp/`)
- `screener_today(date, tier, limit, loss_budget=0, cost_pct=0.20)`: 픽마다 `checks`(통과·실패·모름 개수와 실패·모름 조건), `breakout`, `breakout_followup`, `sizing`. 날짜를 비우면 `breakout_live`로 오늘 장중 가격의 기준선 위·아래를 미리 보여 줌(확정은 저녁 스캔의 종가)
- `screener_stock(code, date, loss_budget=0, cost_pct=0.20)`: `detail.checklist` 전체와 `breakout_followup`, `sizing`
- 주수 = floor(손실 한도 / (|진입 − 손절| + 진입 × 왕복 비용%)). 손실 한도는 기본값 없음(0이면 계산 안 함), 왕복 비용 기본 0.20%(세금만), 고정 수수료 없음
- 디스코드 포럼 게시 `discord_post`: 자세한 건 `KIS.md`의 '디스코드 포럼 게시'
- Claude 전용 Slack 봇 게시 `slack_bot_post`·`slack_bot_health`: 자세한 건 `KIS.md`의 'Claude 전용 Slack 봇'

## 페이지 (`docs/`)
- 탭: 오늘 픽 · 흐름 · MY · 일정 · 시장 · 업종 · 승률
- 색은 뜻 하나에 하나: 빨강·파랑은 오름·내림에만 (`docs/index.html` 의 '색 규칙')
- 아이폰 위젯: 본체 `docs/widget.js`, 폰에 넣는 짧은 코드와 방법은 `docs/widget.html` (Scriptable). 본체를 고치면 폰은 그대로 둬도 바뀐다
- 바로 여는 주소: `#KOSPI` `#KOSDAQ` `#pick` `#pick-종목코드` `#ipo` `#my`
- `docs/vendor/` 는 브라우저가 1년 보관한다 (`docs/_headers`). 새 판으로 바꿀 때는 파일이나 폴더 이름을 바꾼다
- 오늘 픽 위 '주수 계산'에 손실 한도·왕복 비용을 넣으면 카드마다 주수·투입 금액·손절 시 손실이 나옴 (입력값은 그 기기 localStorage에만)
- `docs/index.html` 한 파일(휴대폰 우선). 차트는 `docs/vendor/lightweight-charts-4.2.3.js`(Apache-2.0, 펼칠 때만 불러옴)
- `docs/`만 바꿔 main에 올리면 `deploy-page` 워크플로가 스캔 없이 gh-pages에 화면만 올린다
