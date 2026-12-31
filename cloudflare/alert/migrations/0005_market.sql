-- 장중 3분마다 받은 '지금까지의 시장 수급' (src/market.js). 하루 130줄쯤, 한 줄 0.3KB
CREATE TABLE market (
  day TEXT NOT NULL,
  t   INTEGER NOT NULL,   -- 그날 0시부터 몇 분 (9:03 = 543). 15:30 뒤에 받은 것은 930 줄을 덮어쓴다
  v   TEXT NOT NULL,      -- {KOSPI: {ix, pre, spot: [외국인, 기관, 개인], fut: [[이름, [..]]]}, KOSDAQ: ..} 억원
  PRIMARY KEY (day, t)
) WITHOUT ROWID;
