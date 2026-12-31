// 폰 알림 등록과 시험 알림 (서버). 지시서 5, 7-2
import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { listening, sendAll } from "../src/push.js";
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

test("감시 알림은 켠 기기 모두에 가고, 만료된 주소만 지운다", async () => {
  const s = setup(), a = await s.link("폰"), b = await s.link("패드"), c = await s.link("PC");
  assert.equal(await listening(s.env), false);
  await s.call("PUT", "/v1/push", sub(1), a.auth); await s.call("PUT", "/v1/push", sub(2), b.auth);
  assert.equal(await listening(s.env), true);
  await withFetch(async (u) => new Response("", { status: u.endsWith("tok2") ? 410 : 201 }), async (sent) => {
    await sendAll(s.env, [{ title: "하나", url: "https://x.test/" }, { title: "둘", url: "https://x.test/" }]);
    assert.deepEqual(sent.map((u) => u.slice(-4)).sort(), ["tok1", "tok1", "tok2", "tok2"]);
  });
  const d = Object.fromEntries((await s.call("GET", "/v1/devices", null, c.auth)).body.devices.map((x) => [x.name, [x.push, x.last]]));
  assert.deepEqual(d, { "폰": [true, "ok"], "패드": [false, "gone"], PC: [false, null] });
});

test("보는 가격은 연동한 기기만 볼 수 있다", async () => {
  const s = setup(), a = await s.link("폰");
  assert.equal((await s.call("GET", "/v1/watch")).status, 401);
  assert.equal((await s.call("GET", "/v1/watch", null, a.auth)).body.day, null);
});

test("1분마다 도는 것은 장중에만, 켠 기기가 있을 때만 바깥에 묻는다", async () => {
  const s = setup({ LEVELS: "https://levels.test/latest.json" }), a = await s.link("폰"), real = Date.now;
  const go = async (hm) => { Date.now = () => Date.parse(`2026-12-28T${hm}:00+09:00`); try { await worker.scheduled({}, s.env, {}); } finally { Date.now = real; } };
  const file = { version: 1, date: "2026-12-24", next_open: "2026-12-28", stocks: { "192820": { name: "코스맥스", tier: "픽", rank: 1, close: 344000, lines: [], alert: { price: 361000, dir: "up", label: "피벗" } } } };
  const naver = { itemCode: "192820", closePrice: "362,000", openPrice: "350,000", highPrice: "362,500", lowPrice: "349,000", compareToPreviousClosePrice: "18,000", fluctuationsRatio: "5.23", localTradedAt: "2026-12-28T09:00:10+09:00", marketStatus: "OPEN" };
  await withFetch(async (u) => (u.startsWith("https://levels.test") ? Response.json(file) : u.includes("naver") ? Response.json({ datas: [naver] }) : new Response("", { status: 201 })), async (sent) => {
    await go("09:00"); assert.equal(sent.length, 0);
    await s.call("PUT", "/v1/push", sub(1), a.auth);
    await go("08:59"); assert.equal(sent.length, 0);
    await go("09:01"); assert.deepEqual(sent.map((u) => new URL(u).hostname), ["levels.test", "polling.finance.naver.com", "web.push.apple.com"]);
    await go("09:02"); assert.equal(sent.length, 4);
  });
  const w = (await s.call("GET", "/v1/watch", null, a.auth)).body;
  assert.deepEqual([w.state, w.sent.map((x) => [x.say, x.px, x.rang])], ["ok", [["피벗 361,000 넘음", 362000, true]]]);
});

test("묶음은 연동한 기기만 바꾸고, 다른 기기에서도 같다", async () => {
  const s = setup(), a = await s.link("폰"), b = await s.link("PC"), off = { pick: true, my: true, break: false, near: false, hold: false, slip: false, strong: false, ipo: false, eve: true };
  assert.equal((await s.call("PUT", "/v1/groups", { hold: true })).status, 401);
  assert.deepEqual((await s.call("GET", "/v1/watch", null, b.auth)).body.groups, off);
  assert.deepEqual((await s.call("PUT", "/v1/groups", { hold: true, pick: false }, a.auth)).body.groups, { ...off, hold: true, pick: false });
  assert.equal((await s.call("GET", "/v1/watch", null, b.auth)).body.groups.hold, true);
  assert.equal((await s.call("PUT", "/v1/groups", { nope: true }, a.auth)).status, 400);
});

test("가장 바쁜 1분에도 바깥 요청은 50번 안쪽이다 (무료 요금제)", async () => {
  const s = setup({ LEVELS: "https://levels.test/latest.json" }), real = Date.now; let auth;
  for (let i = 0; i < 8; i++) { auth = (await s.link("기기" + i)).auth; await s.call("PUT", "/v1/push", sub(i), auth); }
  await s.call("PUT", "/v1/groups", { hold: true }, auth);
  const p = (i) => ({ name: "픽" + i, tier: "픽", rank: i, close: 1000, lines: [], alert: { price: 1100, dir: "up", label: "피벗" } }), w = (i) => ({ name: "흐" + i, tier: "흐름", rank: i, close: 1000, lines: [], flow: { state: "지지 중", top: 1100 } });
  const stocks = Object.fromEntries(Array.from({ length: 200 }, (_, i) => [String(100000 + i), i < 3 ? p(i) : w(i)]));
  const naver = (c) => ({ itemCode: c, closePrice: "1,110", openPrice: "1,000", highPrice: "1,110", lowPrice: "1,000", compareToPreviousClosePrice: "110", fluctuationsRatio: "11.00", localTradedAt: "2026-12-28T09:00:10+09:00", marketStatus: "OPEN" });
  await withFetch(async (u) => { if (u.startsWith("https://levels.test")) return Response.json({ version: 1, date: "2026-12-24", next_open: "2026-12-28", stocks }); if (!u.includes("naver")) return new Response("", { status: 201 }); const c = u.split("/").at(-1).split(","); return c.length > 1 ? new Response("", { status: 400 }) : Response.json({ datas: c.map(naver) }); }, async (sent) => {
    Date.now = () => Date.parse("2026-12-28T09:00:00+09:00"); try { await worker.scheduled({}, s.env, {}); } finally { Date.now = real; }
    assert.ok(sent.length > 30 && sent.length <= 50, String(sent.length));
  });
});
