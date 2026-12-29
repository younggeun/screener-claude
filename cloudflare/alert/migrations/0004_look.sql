-- 장중 화면 '새로 받기' 를 마지막으로 누른 때 (늘 한 줄). src/look.js
CREATE TABLE looks (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  at INTEGER NOT NULL
);
