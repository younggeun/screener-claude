// MY 보관. 합치는 규칙은 docs/my-sync.js 의 merge 와 같다: 늦게 바꾼 쪽, 때가 같으면 뺀 쪽.
import { Refuse } from "./refuse.js";

const MAX_ROWS = 4000;
const isDay = (s) => typeof s === "string" && /^20\d\d-\d\d-\d\d$/.test(s) && new Date(s + "T00:00:00Z").toJSON()?.slice(0, 10) === s;

function clean(w, now) {
  if (!w || typeof w !== "object") return null;
  if (!/^[0-9A-Z]{6}$/.test(w.code) || !isDay(w.added) || (w.rm != null && !isDay(w.rm))) return null;
  if (!(Number.isFinite(w.px) && w.px > 0) || !(Number.isSafeInteger(w.t) && w.t > 0)) return null;
  return { code: w.code, added: w.added, name: String(w.name || w.code).slice(0, 60), px: w.px, st: String(w.st || "").slice(0, 4),
    rm: w.rm ?? null, t: Math.min(w.t, now + 60000) };   // 시계가 앞선 기기가 계속 이기지 않게
}

export async function syncStars(env, body, now) {
  if (!Array.isArray(body.rows)) throw new Refuse(400, "rows 가 필요함");
  if (body.rows.length > MAX_ROWS) throw new Refuse(413, "너무 많음");
  const rows = body.rows.map((w) => clean(w, now)).filter(Boolean);
  const all = env.DB.prepare("SELECT code, name, added, px, st, t, rm FROM stars ORDER BY added, t, code");
  // 줄마다 따로 보내지 않고 한 문장으로 넣는다 (무료 요금제의 DB 호출 한도). 안 바뀐 줄은 쓰지 않는다.
  const put = env.DB.prepare(`INSERT INTO stars (code, added, name, px, st, rm, t)
    SELECT value ->> 'code', value ->> 'added', value ->> 'name', value ->> 'px', value ->> 'st', value ->> 'rm', value ->> 't' FROM json_each(?1) WHERE true
    ON CONFLICT (code, added) DO UPDATE SET name = excluded.name, px = excluded.px, st = excluded.st, rm = excluded.rm, t = excluded.t
    WHERE excluded.t > stars.t OR (excluded.t = stars.t AND excluded.rm IS NOT NULL AND stars.rm IS NULL)`).bind(JSON.stringify(rows));
  const out = rows.length ? (await env.DB.batch([put, all]))[1] : await all.all();
  return { rows: out.results.map(({ rm, ...w }) => (rm ? { ...w, rm } : w)), skipped: body.rows.length - rows.length };
}
