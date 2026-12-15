# Claude판 국장 추세추종 스크리너

미너비니(트렌드 템플릿·VCP) · 오닐(CAN SLIM·컵핸들·플랫베이스) · 쿨라메기(주도 모멘텀주 눌림·하이타이트 플래그·EP)를
한 번에 스캔하고, 시장 국면(오닐의 M)과 손절폭(최대 8%)으로 걸러 하루 10개만 보여준다.

- 매 거래일 16:45 KST GitHub Actions 실행 (`.github/workflows/scan.yml`), 결과는 같은 저장소 gh-pages 브랜치 → GitHub Pages
- 공개 저장소면 Actions 시간 무제한, 토큰·Secret 불필요
- 데이터: 네이버 일봉(수정주가), 종목 목록 FinanceDataReader → 네이버, 실적·수급은 후보 종목만 네이버 금융
- 일봉은 Actions 캐시에 두고 매일 최근 10봉만 받는다. 결과는 하루 수십 KB라 저장소가 커지지 않는다.

## 세 판 비교 (`screener/arena.py`)
뮤즈판·GPT판·Claude판 각각 그날 신규 돌파 상위 5개 → 다음 날 시가 진입, 각자 손절(최대 -8%),
5·10·20거래일 종가 청산. 가격은 모두 같은 출처. 결과는 페이지의 '세 판 비교' 탭.

## 로컬 실행
```
pip install -r requirements.txt pytest
python -m pytest -q tests          # 가상 데이터 검증 (네트워크 불필요)
python -m screener.scan --out site --force
```
규칙 수치는 `screener/config.py` 에만 있다. 바꾸면 `STRATEGY_VERSION` 을 올린다.
