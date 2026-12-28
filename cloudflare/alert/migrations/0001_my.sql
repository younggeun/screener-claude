-- MY 연동 (docs/specs/alerts.md 1단계). 표 모양을 바꿀 때는 이 파일을 고치지 말고 새 번호 파일을 더한다.

-- MY 에 담은 기록. 종목마다 한 줄이 아니라 담을 때마다 한 줄. 산 가격·수량·계좌는 넣지 않는다.
CREATE TABLE stars (
  code  TEXT NOT NULL,
  added TEXT NOT NULL,             -- 담은 날 (스캔 날짜)
  name  TEXT NOT NULL,
  px    REAL NOT NULL,             -- 담은 날 종가
  st    TEXT NOT NULL DEFAULT '',  -- 담은 날 스캔 등급
  rm    TEXT,                      -- 뺀 날. added 와 같으면 잘못 누른 것
  t     INTEGER NOT NULL,          -- 마지막으로 바꾼 때 (밀리초)
  PRIMARY KEY (code, added)
) WITHOUT ROWID;

-- 연동한 기기. 열쇠는 해시만 둔다.
CREATE TABLE devices (
  id   TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  hash TEXT NOT NULL,
  made INTEGER NOT NULL,
  seen INTEGER NOT NULL
) WITHOUT ROWID;

-- 틀린 ALERT_KEY 를 센다. who 는 접속 주소를 해시한 값
CREATE TABLE tries (
  who   TEXT PRIMARY KEY,
  n     INTEGER NOT NULL,
  since INTEGER NOT NULL
) WITHOUT ROWID;
