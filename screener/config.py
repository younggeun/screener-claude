"""모든 규칙 수치는 여기서만 바꾼다. 바뀌면 STRATEGY_VERSION을 올린다."""

STRATEGY_VERSION = "claude-1.3.2"   # 1.2: 업종 강도(L) ±5점 · 1.3: 과거 검증으로 약한 신호 제외 (research.py S6) · 1.3.1: 손절폭만 넘친 종목은 관심 '눌림 대기' · 1.3.2: 주도주 돌파는 1.5 ATR 손절 대체
METHODS = ("미너비니", "오닐", "쿨라메기", "와인스타인", "터틀")

CANDLES = 300                 # 일봉 개수 (200일선 + 52주 계산용)
MIN_CANDLES = 260
WORKERS = 8                   # 동시 요청 수 (네이버 차트 API에 무리 주지 않게)

# 유동성 하한: 20일 평균 거래대금 (원). 뮤즈판·GPT판과 같은 기준
LIQ_KOSPI = 100e8
LIQ_KOSDAQ = 30e8

# 시장 국면
DIST_WINDOW = 25              # 분포일 집계 기간
DIST_DROP_PCT = -0.2          # 분포일: 지수 -0.2% 이하 + 거래량 증가
REGIME_SIZE = {"공격": 1.0, "주의": 0.5, "방어": 0.0}
BEAR_SIZE_MULT = 0.5           # 지수가 200일선 아래면 국면 비중 × 0.5 (현금도 포지션: 하락장 손실 줄이기, 진입은 유지)

# 주도주
RS_MIN = 80                   # RS 백분위 하한 (1~99)
RS_WEIGHTS = ((63, 0.4), (126, 0.2), (189, 0.2), (252, 0.2))

# VCP
ZIGZAG_PCT = 3.0              # 스윙 판정 최소 반전폭 %
BASE_LOOKBACK = 126           # 베이스 탐색 기간
MAX_FIRST_DEPTH = 35.0        # 첫 수축 최대 깊이 %
MAX_LAST_DEPTH = 12.0         # 마지막 수축 최대 깊이 %
CONTRACTION_TOL = 1.1         # 다음 수축 <= 이전 수축 x 1.1
VCP_DRYUP = 1.0               # 돌파 직전 5일 평균 거래량 < 50일 평균 x 1.0 (미너비니: 마지막 수축에서 거래량 감소)

# 신호
BREAKOUT_BUFFER = 0.005       # 피벗 +0.5% 종가 돌파
BREAKOUT_VOL = 1.5            # 돌파 거래량 >= 50일 평균 x 1.5
BREAKOUT_CLV = 0.6            # 종가가 당일 범위 상단 40% 안
PRE_BREAKOUT_MIN = -5.0       # 돌파대기: 피벗 대비 -5% ~ 0%
EP_GAIN = 10.0                # EP: 전일 대비 +10% 이상
EP_VOL = 3.0                  # EP: 거래량 50일 평균 x 3 이상
EP_LOOKBACK = 40
PULLBACK_MAX_ABOVE_MA = 4.0   # 눌림: 10·20일선 위 0~4%
VDU_MAX = 0.7                 # 10일 평균 거래량 / 50일 평균

# 리스크 (프로토콜 13번)
MAX_STOP_PCT = 8.0            # 손절폭이 이보다 크면 제외
# 1.3 신호 거르기 (2023-09~2026-12 연구 백테스트: 기대값 −0.12R → +0.08R(3R 목표) / +0.20R(10일선 추적), 4년 모두 플러스)
MIN_STOP_PCT = 3.0            # 손절폭 3% 미만은 제외 (작은 흔들림에 잘림: 기대값 −0.57R)
# 눌림 대기 (1.3.1): 다른 조건은 다 통과하고 손절폭만 8%를 넘은 돌파·눌림은 픽이 아니라 관심에 올리고,
# 손절폭이 3~8% 안에 드는 눌림 진입 구간을 보여준다. 8% 상한·픽 규칙은 그대로.
PULLBACK_ZONE_MAX = 5.0       # 구간 위쪽 끝이 오늘 종가에서 5% 넘게 아래면 (너무 깊은 눌림) 올리지 않음
PULLBACK_PIVOT_TOL = 2.0      # 돌파 셋업의 구간 아래 끝 = 돌파 기준선 −2% (기준선 되시험 허용). 그보다 아래 종가 = 돌파 실패
PULLBACK_WAIT_DAYS = 10       # 눌림 대기를 이 거래일 동안 이어서 본다. 그 사이 종가가 구간에 들어오면 눌림 진입 셋업으로 픽 후보
# 주도주 ATR 손절 (1.3.2): 주도주 + RS 90 이상 + 트렌드 템플릿 8/8 의 돌파는 구조 손절이 8%를 넘으면 1.5 ATR 손절로 다시 계산.
# 그게 3~8% 안이면 돌파 당일 픽 후보 (실제 승률도 그 손절로 R을 센다). 아니면 눌림 대기.
ATR_STOP_N = 1.5
ATR_STOP_DAYS = 20             # ATR 기간 (터틀 N과 같은 20일)
ATR_STOP_RS = 90
ATR_STOP_TT = 8
NEAR_HIGH_MIN = -15.0         # 52주 고점에서 15% 넘게 떨어진 종목은 제외 (−25% 아래 −0.26R)
CLIMAX_VOL = 5.0              # 신호일 거래량이 50일 평균 5배 넘으면 제외 (과열)
DROP_SETUPS = ("EP 당일", "20일선 눌림")   # 각각 −0.14R, −0.23R
PULLBACK_TT_MIN = 7           # 10일선 눌림은 트렌드 템플릿 7/8 이상에서만
ALLOCATION = 0.10             # 1포지션 = 계좌 10% (국면 비중을 곱함)
TOP_N = 10                    # 페이지에 보여줄 후보 수
WATCH_END = 40                # 관심은 11~40위
SQ_MAX = 3.0                  # 이평 수렴: 5·10·20·50일선 폭(종가 대비 %)이 이 이하면 수렴. 2% 이하는 강한 수렴
BELOW_N = 40                  # 1.3 기준 미달 목록 (매수 대상 아님) 최대 개수, 52주 고점에 가까운 순
NEAR_N = 50                   # 다음 순위 최대 개수
NEAR_TT_MIN = 6               # 다음 순위: 추세 템플릿 6/8 이상 + RS 하한 이상
ARENA_TOP = 5                 # 세 판 비교에 쓰는 하루 상위 개수
HORIZONS = (5, 10, 20)

# 오닐 패턴
CUP_DEPTH = (12.0, 35.0)      # 컵 깊이 %
CUP_MIN_DAYS = 35             # 컵 최소 7주
HANDLE_DAYS = (5, 25)         # 손잡이 기간
HANDLE_MAX_DEPTH = 12.0
FLAT_MIN_DAYS = 25            # 플랫베이스 최소 5주
FLAT_MAX_DEPTH = 15.0
PRIOR_RUN_MIN = 20.0          # 플랫베이스 전 선행 상승 % (오닐: 20% 이상)
CUP_PRIOR_RUN = 30.0          # 컵 전 선행 상승 % (오닐: 30% 이상)
SECTOR_PTS = 5.0              # 업종 강도: 주도 업종 +5, 약세 업종 −5, 중립·미확인 0 (한투 업종 지수)
CANSLIM_EPS_MIN = 25.0        # C·A: EPS 성장률 %
CANSLIM_SALES_MIN = 25.0      # 오닐: 분기 매출 +25% 이상 (또는 3분기 가속)
# 연구용 셋업 (오닐 3주 타이트·쌍바닥): SCREENER_RESEARCH=1 일 때만 판정 (과거 측정용, 기본은 꺼짐)
RESEARCH_SETUPS = __import__("os").environ.get("SCREENER_RESEARCH") == "1"
TWT_WEEKS = 3                 # 3주 타이트: 주봉 종가 3개가
TWT_RANGE = 1.5               #   서로 1.5% 안
TWT_PRIOR_RUN = 20.0          #   그 전 60거래일 저점 대비 +20% 이상 오른 뒤
DB_ZIGZAG = 8.0               # 쌍바닥: 8% 반전 스윙으로 고점A·저점B·고점C·저점D
DB_DEPTH = (15.0, 35.0)       #   A→B 깊이 %
DB_UNDERCUT = 7.0             #   D가 B보다 0~7% 아래 (살짝 깨고 반등, B +1%까지 허용)
DB_MIN_DAYS = 30              #   A→D 최소 6주

# 쿨라메기
LEADER_TOP_PCT = 10           # 1·3·6개월 수익률 상위 10%
LEADER_ADR_MIN = 3.5          # 주도 모멘텀주 최소 ADR20 %
HTF_RUN = (30.0, 40)          # 플래그 전 40봉 안에 저점→고점 +30% 이상
HTF_FLAG_DAYS = (5, 25)
HTF_FLAG_MAX_DEPTH = 20.0

# 와인스타인 (스테이지 분석, 30주선 = 150일선)
WS_BASE_DAYS = 60             # 저항선을 재는 베이스 기간 (약 12주)
WS_BASE_MAX_DEPTH = 30.0      # 베이스 고저폭 %
WS_NEAR_MA = 1.10             # 베이스 저점이 150일선 +10% 안 (1단계 횡보에서 나오는 돌파)
WS_VOL = 2.0                  # 돌파 거래량 >= 직전 20일 평균 x 2 (와인스타인: 직전 한 달 평균의 2배)

# 터틀 (시스템 2: 55일 신고가 돌파, 손절 2N)
TURTLE_DAYS = 55
TURTLE_ATR = 20
TURTLE_STOP_N = 2.0

GRADES = ((90, "S"), (80, "A"), (70, "B"), (60, "C"))
