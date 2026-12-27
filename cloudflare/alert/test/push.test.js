// 폰 알림 등록과 시험 알림 (서버). 지시서 5, 7-2
import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { d1 } from "./d1.js";

const SITE = "https://screener-claude.pages.dev", KEY = "test-only-alert-key-0123456789";
const gen = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
const VAPID_JWK = JSON.stringify(await crypto.subtle.exportKey("jwk", gen.privateKey));
const sub = (n = 1) => ({ endpoint: "https://web.push.apple.com/tok" + n, keys: { p256dh: "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", auth: "BTBZMqHH6r4Tts7J_aSIgg" } });

function setup(more = {}) {
  const env = { DB: d1(), ALERT_KEY: KEY, SITES: SITE, VAPID_JWK, ...more }, jobs = [];
  const call = async (method, path, body, auth) => {
    const r = await worker.fetch(new Request("https://alert.test" + path, { method, headers: { origin: SITE, ...(auth ? { authorization: "Bearer " + auth } : {}) }, body: body && JSON.stringify(body) }), env, { waitUntil: (p) => jobs.push(p) });
    return { status: r.status, body: await r.json() };
  };
  const link = async (name) => { const r = await call("POST", "/v1/devices", { key: KEY, name }); return { id: r.body.id, auth: r.body.id + "." + r.body.key }; };
  return { env, call, link, done: () => Promise.all(jobs) };
}
async function withFetch(f, run) {
  const old = globalThis.fetch, sent = [];
  globalThis.fetch = async (u, o) => { sent.push(u); return f(u, o); };
  try { await run(sent); } finally { globalThis.fetch = old; }
}

test("알림 열쇠를 받고, 폰 주소를 등록하고, 끈다", async () => {
  const s = setup(), a = await s.link("홈 화면"), me = async () => (await s.call("GET", "/v1/devices", null, a.auth)).body.devices[0];
  assert.match((await s.call("GET", "/v1/push", null, a.auth)).body.key, /^B[\w-]{86}$/);
  assert.equal((await me()).push, false);
  assert.equal((await s.call("PUT", "/v1/push", sub(), a.auth)).status, 200);
  assert.equal((await me()).push, true);
  assert.ok(!JSON.stringify(await me()).includes("tok1"));
  assert.equal((await s.call("DELETE", "/v1/push", null, a.auth)).status, 200);
  assert.equal((await me()).push, false);
});

test("연동 안 된 기기는 알림도 못 쓴다", async () => {
  const s = setup();
  for (const [m, p] of [["GET", "/v1/push"], ["PUT", "/v1/push"], ["DELETE", "/v1/push"], ["POST", "/v1/push/test"]]) assert.equal((await s.call(m, p, m === "GET" || m === "DELETE" ? null : sub())).status, 401);
});

test("알림 회사 주소가 아니면 등록하지 않는다", async () => {
  const s = setup(), a = await s.link("x"), put = (o) => s.call("PUT", "/v1/push", { ...sub(), ...o }, a.auth);
  for (const endpoint of ["http://web.push.apple.com/x", "https://evil.example/x", "https://push.apple.com.evil.example/x", "https://127.0.0.1/x", "https://user@web.push.apple.com/x", "https://web.push.apple.com:8443/x", "x", null]) assert.equal((await put({ endpoint })).status, 400, String(endpoint));
  assert.equal((await put({ keys: { p256dh: "짧음", auth: "x" } })).status, 400);
  assert.equal((await put({ keys: null })).status, 400);
  assert.equal((await put({ endpoint: "https://fcm.googleapis.com/fcm/send/abc" })).status, 200);
});

test("시험 알림은 누른 그 기기에만 간다", async () => {
  const s = setup(), a = await s.link("하나"), b = await s.link("둘");
  await s.call("PUT", "/v1/push", sub(1), a.auth); await s.call("PUT", "/v1/push", sub(2), b.auth);
  await withFetch(async () => new Response(null, { status: 201 }), async (sent) => {
    assert.equal((await s.call("POST", "/v1/push/test", { wait: 0 }, b.auth)).status, 200);
    await s.done();
    assert.deepEqual(sent, ["https://web.push.apple.com/tok2"]);
  });
  const d = (await s.call("GET", "/v1/devices", null, b.auth)).body.devices;
  assert.deepEqual(d.map((x) => x.last), [null, "ok"]);
});

test("등록 안 한 기기의 시험 알림은 409", async () => {
  const s = setup(), a = await s.link("x");
  assert.equal((await s.call("POST", "/v1/push/test", { wait: 0 }, a.auth)).status, 409);
});

test("만료된 폰 주소는 지우고, 같은 주소로 다시 등록하면 새로 받으라고 답한다", async () => {
  const s = setup(), a = await s.link("x");
  await s.call("PUT", "/v1/push", sub(1), a.auth);
  await withFetch(async () => new Response(null, { status: 410 }), async () => { await s.call("POST", "/v1/push/test", { wait: 0 }, a.auth); await s.done(); });
  const d = (await s.call("GET", "/v1/devices", null, a.auth)).body.devices[0];
  assert.deepEqual([d.push, d.last], [false, "gone"]);
  assert.equal((await s.call("PUT", "/v1/push", sub(1), a.auth)).status, 409);
  assert.equal((await s.call("PUT", "/v1/push", sub(2), a.auth)).status, 200);
});

test("보내는 사이에 새로 등록한 주소는 옛 주소의 만료로 지워지지 않는다", async () => {
  const s = setup(), a = await s.link("x");
  await s.call("PUT", "/v1/push", sub(1), a.auth);
  await withFetch(async () => { await s.call("PUT", "/v1/push", sub(2), a.auth); return new Response(null, { status: 410 }); }, async () => { await s.call("POST", "/v1/push/test", { wait: 0 }, a.auth); await s.done(); });
  assert.equal((await s.call("GET", "/v1/devices", null, a.auth)).body.devices[0].push, true);
});

test("알림 서버가 거절하면 주소는 두고 까닭을 남긴다", async () => {
  const s = setup(), a = await s.link("x");
  await s.call("PUT", "/v1/push", sub(1), a.auth);
  await withFetch(async () => new Response("{}", { status: 403 }), async () => { await s.call("POST", "/v1/push/test", { wait: 0 }, a.auth); await s.done(); });
  const d = (await s.call("GET", "/v1/devices", null, a.auth)).body.devices[0];
  assert.deepEqual([d.push, d.last], [true, "fail 403"]);
});

test("서명 열쇠가 아직 없으면 503", async () => {
  const s = setup({ VAPID_JWK: undefined }), a = await s.link("x");
  assert.equal((await s.call("GET", "/v1/push", null, a.auth)).status, 503);
});

test("한 폰 주소는 한 기기에만 (다시 연동해도 두 번 안 울림)", async () => {
  const s = setup(), a = await s.link("옛 연동"), b = await s.link("새 연동");
  await s.call("PUT", "/v1/push", sub(1), a.auth); await s.call("PUT", "/v1/push", sub(1), b.auth);
  assert.deepEqual((await s.call("GET", "/v1/devices", null, b.auth)).body.devices.map((d) => d.push).sort(), [false, true]);
});
