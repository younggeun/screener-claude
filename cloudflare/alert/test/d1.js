// 시험용 D1: node:sqlite 위에 Worker 가 쓰는 만큼만 흉내 낸다. 표는 실제 migrations 파일로 만든다.
import { DatabaseSync } from "node:sqlite";
import { readdirSync, readFileSync } from "node:fs";

export function d1() {
  const db = new DatabaseSync(":memory:");
  const dir = new URL("../migrations/", import.meta.url);
  for (const f of readdirSync(dir).sort()) db.exec(readFileSync(new URL(f, dir), "utf8"));
  let turn = Promise.resolve();
  const stmt = (sql, args = []) => ({
    bind: (...a) => stmt(sql, a),
    all: async () => ({ results: db.prepare(sql).all(...args).map((r) => ({ ...r })) }),
    first: async () => { const r = db.prepare(sql).get(...args); return r ? { ...r } : null; },
    run: async () => { const r = db.prepare(sql).run(...args); return { meta: { changes: Number(r.changes) } }; },
  });
  return {
    raw: db,
    prepare: (sql) => stmt(sql),
    batch: (list) => (turn = turn.catch(() => {}).then(async () => {   // 진짜 D1 처럼 묶음은 하나씩 차례로
      db.exec("BEGIN");
      try { const o = []; for (const s of list) o.push(await s.all()); db.exec("COMMIT"); return o; }
      catch (e) { db.exec("ROLLBACK"); throw e; }
    })),
  };
}
