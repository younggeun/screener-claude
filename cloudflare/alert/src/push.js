// 폰 알림: 기기마다 폰 주소를 맡아 두고 보낸다. 무엇을 알릴지는 모른다.
import { Refuse } from "./refuse.js";
import { publicKey, send, unb64 } from "./senders/webpush.js";

// 아무 주소로나 요청을 보내게 하지 않는다: 브라우저 회사들의 알림 서버만
const HOSTS = [/(^|\.)push\.apple\.com$/, /^fcm\.googleapis\.com$/, /(^|\.)push\.services\.mozilla\.com$/, /\.notify\.windows\.com$/];
const CHART = "https://younggeun.github.io/Chart/stock/#";

function clean(body) {
  const { endpoint, keys } = body;
  let u;
  try { u = new URL(endpoint); } catch { throw new Refuse(400, "폰 주소가 이상함"); }
  if (u.protocol !== "https:" || u.port || u.username || u.password || endpoint.length > 1000 || !HOSTS.some((h) => h.test(u.hostname))) throw new Refuse(400, "폰 주소가 이상함");
  try { if (unb64(keys.p256dh).length !== 65 || unb64(keys.auth).length !== 16) throw 0; } catch { throw new Refuse(400, "폰 열쇠가 이상함"); }
  return { endpoint, p256dh: keys.p256dh, auth: keys.auth };
}

export function pushKey(env) {
  if (!env.VAPID_JWK) throw new Refuse(503, "알림 준비가 안 됨");
  return { key: publicKey(env) };
}

export async function putPush(env, me, body) {
  const sub = clean(body), json = JSON.stringify(sub);
  const old = await env.DB.prepare("SELECT push, dead FROM devices WHERE id = ?1").bind(me).first();
  if (old.dead === sub.endpoint) throw new Refuse(409, "만료된 주소");
  if (old.push === json) return;
  await env.DB.batch([   // 같은 폰을 다시 연동했으면 옛 줄에서는 지운다 (두 번 울리지 않게)
    env.DB.prepare("UPDATE devices SET push = NULL WHERE id <> ?1 AND push ->> 'endpoint' = ?2").bind(me, sub.endpoint),
    env.DB.prepare("UPDATE devices SET push = ?2, last = NULL WHERE id = ?1").bind(me, json),
  ]);
}

export const dropPush = (env, me) => env.DB.prepare("UPDATE devices SET push = NULL, last = NULL WHERE id = ?1").bind(me).run();

// 기기 하나에 보내고 결과를 남긴다. 만료됐으면 주소를 지우되, 그사이 새로 등록한 주소는 건드리지 않는다.
export async function deliver(env, id, push, note) {
  const last = await send(env, JSON.parse(push), note);
  await mark(env, id, push, last);
  return last;
}

async function mark(env, id, push, last) {
  if (last === "gone") await env.DB.prepare("UPDATE devices SET push = NULL, dead = ?3, last = ?4 WHERE id = ?1 AND push = ?2").bind(id, push, JSON.parse(push).endpoint, last).run();
  else await env.DB.prepare("UPDATE devices SET last = ?2 WHERE id = ?1").bind(id, last).run();
}

// 알림을 켠 기기 모두에. 한 번 돌 때 바깥 요청이 50번까지라 최근에 쓴 8대까지만 보낸다.
const MAX_PUSH = 8;
export const listening = async (env) => !!(await env.DB.prepare("SELECT 1 AS n FROM devices WHERE push IS NOT NULL LIMIT 1").first());
export async function sendAll(env, notes) {
  if (!env.VAPID_JWK) return;
  const { results } = await env.DB.prepare("SELECT id, push FROM devices WHERE push IS NOT NULL ORDER BY seen DESC LIMIT ?1").bind(MAX_PUSH).all();
  await Promise.all(results.map(async (d) => {
    const got = await Promise.all(notes.map((n) => send(env, JSON.parse(d.push), n)));
    await mark(env, d.id, d.push, got.includes("gone") ? "gone" : got.find((r) => r !== "ok") || "ok");
  }));
}

// 앱을 닫고 화면을 잠글 틈을 주려고 조금 뒤에 보낸다
export async function testPush(env, me, body, ctx) {
  pushKey(env);
  const { push } = await env.DB.prepare("SELECT push FROM devices WHERE id = ?1").bind(me).first();
  if (!push) throw new Refuse(409, "알림을 안 켠 기기");
  const wait = Math.min(Math.max(Number(body.wait) || 0, 0), 15) * 1000;
  ctx.waitUntil((async () => {
    if (wait) await new Promise((done) => setTimeout(done, wait));
    await deliver(env, me, push, { title: "시험 알림", body: "누르면 삼성전자 차트가 열려요", url: CHART + "005930", tag: "test", ttl: 60 });
  })());
}
