// 기기 연동과 확인. ALERT_KEY 는 새 기기를 더할 때만 쓰고, 그 뒤로는 기기마다 만든 열쇠를 쓴다.
import { Refuse } from "./refuse.js";

const WAIT = 10 * 60000, PER_IP = 5;   // 같은 곳에서 10분 안에 틀려도 되는 횟수
const MAX_DEVICES = 20, SEEN_EVERY = 10 * 60000;

const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
const hash = async (s) => hex(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)));
const random = (n) => hex(crypto.getRandomValues(new Uint8Array(n)));
const same = async (a, b) => (await hash(a)) === (await hash(b));   // 해시끼리 비교해 걸린 시간으로 값을 못 맞히게
const net = (ip) => (ip.includes(":") ? ip.split(":").slice(0, 4).join(":") : ip);   // IPv6 는 앞 절반만

// 먼저 한 번 세고 비교한다 (동시에 여러 번 찔러도 넘지 못하게). 맞으면 그 주소의 횟수를 지운다.
async function count(db, who, now) {
  const r = await db.prepare(`INSERT INTO tries (who, n, since) VALUES (?1, 1, ?2)
    ON CONFLICT (who) DO UPDATE SET n = CASE WHEN ?2 - since > ?3 THEN 1 ELSE n + 1 END, since = CASE WHEN ?2 - since > ?3 THEN ?2 ELSE since END
    RETURNING n`).bind(who, now, WAIT).first();
  return r.n;
}

export async function linkDevice(env, body, ip, now) {
  if (!env.ALERT_KEY || env.ALERT_KEY.length < 20) throw new Refuse(503, "연동 준비가 안 됨");
  const who = await hash(env.ALERT_KEY + "|" + net(ip));
  if ((await count(env.DB, who, now)) > PER_IP) throw new Refuse(429, "잠시 뒤 다시");
  if (typeof body.key !== "string" || !(await same(body.key.trim(), env.ALERT_KEY.trim()))) throw new Refuse(401, "열쇠가 다름");
  await env.DB.prepare("DELETE FROM tries WHERE who = ?1 OR since < ?2").bind(who, now - WAIT).run();
  const { n } = await env.DB.prepare("SELECT count(*) AS n FROM devices").first();
  if (n >= MAX_DEVICES) throw new Refuse(409, "기기가 너무 많음");
  const id = random(6), key = random(32);
  const name = String(body.name || "").replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, 30) || "이름 없는 기기";
  await env.DB.prepare("INSERT INTO devices (id, name, hash, made, seen) VALUES (?1, ?2, ?3, ?4, ?4)").bind(id, name, await hash(key), now).run();
  return { id, key };
}

export async function whoIs(env, header, now) {
  const m = /^Bearer ([0-9a-f]{12})\.([0-9a-f]{64})$/.exec(header || "");
  const d = m && (await env.DB.prepare("SELECT id, hash, seen FROM devices WHERE id = ?1").bind(m[1]).first());
  if (!d || d.hash !== (await hash(m[2]))) throw new Refuse(401, "연동 안 된 기기");
  if (now - d.seen > SEEN_EVERY) await env.DB.prepare("UPDATE devices SET seen = ?2 WHERE id = ?1").bind(d.id, now).run();
  return d.id;
}

export async function listDevices(env, me) {
  const { results } = await env.DB.prepare("SELECT id, name, made, seen, push IS NOT NULL AS push, last FROM devices ORDER BY made, id").all();
  return results.map((d) => ({ ...d, push: !!d.push, me: d.id === me }));
}

export async function dropDevice(env, id) {
  const r = await env.DB.prepare("DELETE FROM devices WHERE id = ?1").bind(id).run();
  if (!r.meta.changes) throw new Refuse(404, "없는 기기");
}
