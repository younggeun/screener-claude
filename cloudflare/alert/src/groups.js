// 어떤 묶음을 울릴지 켜고 끄기. 모든 기기가 같은 값을 본다. 종목이 아니라 묶음을 고르는 것이라 새 스캔이 나오면 저절로 따라간다.
import { Refuse } from "./refuse.js";

// eve 는 묶음이 아니라 MY 저녁 알림 (src/evening.js)
// 처음 상태. flow 의 이름은 가격 파일의 flow.state 와 짝이다 (sources/flow.js)
const FIRST = { pick: true, my: true, break: false, near: false, hold: false, slip: false, strong: false, ipo: false, eve: true };

export async function groups(env) {
  const { results } = await env.DB.prepare("SELECT name, val FROM switches").all();
  const set = Object.fromEntries(results.map((r) => [r.name, !!r.val]));
  return Object.fromEntries(Object.entries(FIRST).map(([k, v]) => [k, set[k] ?? v]));
}

export async function putGroups(env, body) {
  const list = Object.entries(body);
  if (!list.length || !list.every(([k, v]) => Object.hasOwn(FIRST, k) && typeof v === "boolean")) throw new Refuse(400, "없는 묶음");
  await env.DB.prepare("INSERT INTO switches (name, val) SELECT value ->> 0, value ->> 1 FROM json_each(?1) WHERE true ON CONFLICT DO UPDATE SET val = excluded.val")
    .bind(JSON.stringify(list.map(([k, v]) => [k, v ? 1 : 0]))).run();
  return groups(env);
}
