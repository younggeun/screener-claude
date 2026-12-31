-- MY 저녁 알림 (src/evening.js): 그날 종가로 MY 종목에 생긴 일. 하루 한 줄, 있으면 그날 일은 끝난 것
CREATE TABLE eve (
  day  TEXT PRIMARY KEY,
  at   INTEGER NOT NULL,
  rows TEXT NOT NULL      -- [{code, name, k: 깨짐·밀림·돌파·버팀·일정, ...}] 급한 것부터
) WITHOUT ROWID;
