// 장중 화면 '새로 받기': 연동된 기기만, 평일 9:05~15:30, 5분에 한 번.
// 직접 GitHub 를 부르지 않는다. 열쇠는 예약 Worker(screener-cron)에만 있고, 여기서는 그 Worker 에 "장중 화면 한 번"만 부탁한다 (env.CRON).
import { Refuse } from "./refuse.js";
import { clock } from "./watcher.js";

const OPEN = 9 * 60 + 5, CLOSE = 15 * 60 + 30, GAP = 5 * 60000;   // 15:40 종가 저장과 겹치지 않게 15:30 까지

async function state(env, now, file) {
  const { day, week, min } = clock(now);
  let open = week >= 1 && week <= 5 && min >= OPEN && min <= CLOSE;
  if (open) { try { const doc = await file(); if (doc && doc.next_open > day) open = false; } catch { /* 모르면 연 것으로. 휴장일이면 받는 쪽이 스스로 건너뛴다 */ } }
  const row = await env.DB.prepare("SELECT at FROM looks WHERE id = 1").first();
  return { open, day, at: row ? row.at : null };
}
const say = (s, now) => ({ open: s.open, day: s.day, ago: s.at == null ? null : now - s.at });

export const look = async (env, now, file) => say(await state(env, now, file), now);

export async function pressLook(env, now, file) {
  const s = await state(env, now, file);
  if (!s.open) return say(s, now);
  const { meta } = await env.DB.prepare("INSERT INTO looks (id, at) VALUES (1, ?1) ON CONFLICT (id) DO UPDATE SET at = excluded.at WHERE looks.at <= ?2").bind(now, now - GAP).run();
  if (!meta.changes) return look(env, now, file);                 // 5분 안에 (다른 기기에서라도) 눌렀음: 새로 부르지 않고 그때 상태만
  let ok = false;
  try { ok = (await env.CRON.fetch("https://screener-cron/look", { method: "POST" })).status === 204; } catch { /* 아래에서 */ }
  if (!ok) {                                                       // 못 불렀으면 바로 다시 누를 수 있게 되돌린다
    await env.DB.prepare("UPDATE looks SET at = ?2 WHERE id = 1 AND at = ?1").bind(now, s.at ?? 0).run();
    throw new Refuse(502, "지금은 받을 수 없음");
  }
  return say({ ...s, at: now }, now);
}
