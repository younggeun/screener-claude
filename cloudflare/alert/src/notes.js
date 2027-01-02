// 종목 메모. 차트 사이트와 같이 쓴다. 합치는 규칙은 stars 와 같다: 늦게 바꾼 쪽, 때가 같으면 지운 쪽.
// 지운 줄은 다른 기기에서 되살아나지 않게 표시만 남기고 글·때·가격은 비운다. 메모 글과 종목은 로그와 오류 글에 넣지 않는다.
import { Refuse } from "./refuse.js";

export const NOTES_BODY = 1500000;   // 3000줄이 한글로 꽉 차면 1MB 가 넘는다
const MAX_ROWS = 3000, MAX_TEXT = 80;
const when = (n) => Number.isSafeInteger(n) && n > 0;
const is = (re, s) => typeof s === "string" && re.test(s);
// 줄바꿈·제어 문자는 빈칸으로. 그림 글자가 반으로 잘리지 않게 글자 단위로 자른다
const text = (s) => (typeof s === "string" ? [...s.toWellFormed().replace(/[\p{Cc}\u2028\u2029]/gu, " ").trim()].slice(0, MAX_TEXT).join("").trim() : "");

function clean(w, now) {
  if (!w || typeof w !== "object") return null;
  if (!is(/^[0-9a-z]{8,24}$/, w.id) || !is(/^([0-9A-Z]{6}|fut:[0-9A-Za-z:._-]{1,24})$/, w.code) || !when(w.made) || !when(w.t)) return null;
  const row = { id: w.id, code: w.code, m: "", made: w.made, at: 0, p: null, rm: 1, t: Math.min(w.t, now + 60000) };   // 시계가 앞선 기기가 계속 이기지 않게
  if (w.rm === 1) return row;
  const m = text(w.m);
  return m ? { ...row, m, at: when(w.at) ? w.at : 0, p: Number.isFinite(w.p) && w.p > 0 ? w.p : null, rm: 0 } : null;
}

export async function syncNotes(env, body, now) {
  if (!Array.isArray(body.rows)) throw new Refuse(400, "rows 가 필요함");
  if (body.rows.length > MAX_ROWS) throw new Refuse(413, "너무 많음");
  const rows = body.rows.map((w) => clean(w, now)).filter(Boolean);
  const all = env.DB.prepare("SELECT id, code, m, made, at, p, rm, t FROM notes ORDER BY made, id");
  // 한 문장으로 넣고 안 바뀐 줄은 쓰지 않는다. code 와 made 는 처음 값을 지킨다
  const put = env.DB.prepare(`INSERT INTO notes (id, code, m, made, at, p, rm, t)
    SELECT value ->> 'id', value ->> 'code', value ->> 'm', value ->> 'made', value ->> 'at', value ->> 'p', value ->> 'rm', value ->> 't' FROM json_each(?1) WHERE true
    ON CONFLICT (id) DO UPDATE SET m = excluded.m, at = excluded.at, p = excluded.p, rm = excluded.rm, t = excluded.t
    WHERE excluded.t > notes.t OR (excluded.t = notes.t AND excluded.rm > notes.rm)`).bind(JSON.stringify(rows));
  const out = rows.length ? (await env.DB.batch([put, all]))[1] : await all.all();
  return { rows: out.results, skipped: body.rows.length - rows.length };
}
