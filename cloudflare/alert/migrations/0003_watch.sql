-- 가격 감시 (docs/specs/alerts.md 3단계)

-- 그날 볼 가격. 같은 날 같은 종목의 같은 가격·방향은 한 줄 (픽이면서 MY 여도 한 번만 울리게)
CREATE TABLE watch (
  day   TEXT NOT NULL,
  code  TEXT NOT NULL,
  price INTEGER NOT NULL,
  dir   TEXT NOT NULL,              -- up 위로 넘을 때 / down 내려올 때
  name  TEXT NOT NULL,
  say   TEXT NOT NULL,              -- 알림에 쓸 말. 예: 돌파선 361,000 넘음
  src   TEXT NOT NULL,              -- 오늘 픽 / MY
  close INTEGER NOT NULL,           -- 가격 파일의 종가 (분할·권리락을 알아보는 데)
  fresh INTEGER NOT NULL DEFAULT 0, -- 1 = 장중에 더해져서, 이미 지나간 자리인지 아직 안 봄
  PRIMARY KEY (day, code, price, dir)
) WITHOUT ROWID;

-- 닿은 기록. 먼저 여기 적힌 것만 보낸다. code '-' 는 안내 (dir 이 안내 종류)
CREATE TABLE sent (
  day   TEXT NOT NULL,
  code  TEXT NOT NULL,
  price INTEGER NOT NULL,
  dir   TEXT NOT NULL,
  at    INTEGER NOT NULL,           -- 닿은 것을 안 때 (밀리초)
  px    INTEGER,                    -- 그때 현재가
  name  TEXT NOT NULL,
  say   TEXT NOT NULL,
  buzz  TEXT,                       -- 같은 알림으로 묶인 것끼리 같은 값. 비면 안 울리고 적기만 함
  PRIMARY KEY (day, code, price, dir)
) WITHOUT ROWID;

-- 하루에 한 줄: 감시가 어떤 상태인지
CREATE TABLE days (
  day   TEXT PRIMARY KEY,
  state TEXT NOT NULL,              -- ok / old 어제 스캔이 아님 / none 알림 칸이 없는 옛 파일 / fail 파일을 못 받음
  file  TEXT,                       -- 가격 파일의 날짜
  sig   TEXT NOT NULL,              -- MY 가 바뀌었는지 보는 값
  made  INTEGER NOT NULL,           -- 그날 처음 돈 때
  tried INTEGER NOT NULL,           -- 가격 파일을 마지막으로 받아 본 때
  quote INTEGER,                    -- 현재가를 마지막으로 받은 때
  more  TEXT NOT NULL DEFAULT '{}'  -- {none: [가격 없는 MY], over: [40개를 넘어 못 보는 종목]}
) WITHOUT ROWID;
