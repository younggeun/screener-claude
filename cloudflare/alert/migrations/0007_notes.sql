-- 종목 메모 (src/notes.js). 차트 사이트와 같이 쓴다. 한 줄 = 메모 하나
CREATE TABLE notes (
  id   TEXT PRIMARY KEY,           -- 만든 쪽이 정하고 바뀌지 않는다
  code TEXT NOT NULL,              -- 005930. 선물은 fut:BTC, fut:xyz:SMSN
  m    TEXT NOT NULL DEFAULT '',   -- 글. 지운 줄은 빈 글
  made INTEGER NOT NULL,           -- 처음 쓴 때 (밀리초). 쌓인 순서
  at   INTEGER NOT NULL DEFAULT 0, -- 차트에 붙일 때 (밀리초). 0 = 시간 없음
  p    REAL,                       -- 그때 가격. 모르면 NULL
  rm   INTEGER NOT NULL DEFAULT 0, -- 1 = 지움
  t    INTEGER NOT NULL            -- 마지막으로 바꾼 때 (밀리초)
) WITHOUT ROWID;
