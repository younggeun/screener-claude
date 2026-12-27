// 화면 쪽 알림 켜기(docs/my-push.js)와 알림을 받는 파일(docs/sw.js). 지시서 5
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";
import MyPush from "../../../docs/my-push.js";

const KEY = "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4";
const bytes = (s) => new Uint8Array(Buffer.from(s, "base64url")).buffer;
function browser({ perm = "default", answer = "granted", ua = "Mozilla/5.0 (iPhone)", home = true, able = true, linked = true, dead = [], flag, have = null } = {}) {
  const m = new Map(flag ? [["mypush", "1"]] : []), log = []; let n = 0, cur = have;
  const make = (k) => ({ endpoint: "https://web.push.apple.com/" + ++n, options: { applicationServerKey: k }, toJSON() { return { endpoint: this.endpoint, keys: { p256dh: "p", auth: "a" } }; }, async unsubscribe() { log.push("unsub"); cur = null; } });
  if (have) cur = Object.assign(make(have.key), { endpoint: have.endpoint });
  const reg = { pushManager: { getSubscription: async () => cur, subscribe: async (o) => { log.push("sub"); assert.equal(o.userVisibleOnly, true); return (cur = make(bytes(KEY))); } } };
  const N = able ? { permission: perm, requestPermission: async () => { log.push("ask"); N.permission = answer; return answer; } } : undefined;
  const c = MyPush.client({
    store: { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => m.set(k, v), removeItem: (k) => m.delete(k) },
    nav: { userAgent: ua, maxTouchPoints: 5, ...(able ? { serviceWorker: { register: async () => reg, ready: Promise.resolve(reg) } } : {}) },
    Notification: N, PushManager: able ? function () {} : undefined, home, linked: () => linked,
    call: async (method, path, body) => {
      log.push(method + " " + path);
      if (path === "/v1/push" && method === "GET") return { key: KEY };
      if (method === "PUT" && dead.includes(body.endpoint)) { const e = new Error(); e.status = 409; throw e; }
      return { ok: true };
    },
  });
  return { c, log, m, N, sub: () => cur };
}

test("알림 켜기: 먼저 허락을 묻고 (누른 순간에), 등록한다", async () => {
  const b = browser(); await b.c.ready();
  assert.equal(b.c.where(), "off");
  b.log.length = 0;
  assert.equal(await b.c.on(), "on");
  assert.deepEqual(b.log, ["ask", "sub", "PUT /v1/push"]);
  assert.equal(b.c.where(), "on");
});

test("허락하지 않으면 등록하지 않는다", async () => {
  const b = browser({ answer: "denied" }); await b.c.ready();
  assert.equal(await b.c.on(), "blocked");
  assert.ok(!b.log.includes("sub"));
  const d = browser({ answer: "default" }); await d.c.ready();
  assert.equal(await d.c.on(), "off");
});

test("아이폰 사파리는 홈 화면에 추가하라고, 옛 iOS 와 다른 브라우저는 안 된다고", () => {
  assert.equal(browser({ able: false, home: false }).c.where(), "home");
  assert.equal(browser({ able: false, home: true }).c.where(), "none");
  assert.equal(browser({ able: false, home: false, ua: "Windows" }).c.where(), "none");
  assert.equal(browser({ perm: "denied" }).c.where(), "blocked");
});

test("앱을 다시 열 때: 켜 둔 기기만 조용히 다시 등록하고 묻지 않는다", async () => {
  const off = browser({ perm: "granted" }); await off.c.keep();
  assert.deepEqual(off.log, []);
  const on = browser({ perm: "granted", flag: true }); await on.c.keep();
  assert.deepEqual(on.log, ["GET /v1/push", "sub", "PUT /v1/push"]);
  const no = browser({ perm: "granted", flag: true, linked: false }); await no.c.keep();
  assert.deepEqual(no.log, []);
  const lost = browser({ perm: "default", flag: true }); await lost.c.keep();
  assert.deepEqual(lost.log, []);
  assert.equal(lost.c.where(), "off");
});

test("서버가 만료된 주소라고 하면 새 주소를 받아 등록한다", async () => {
  const b = browser({ perm: "granted", flag: true, dead: ["old"], have: { key: bytes(KEY), endpoint: "old" } });
  await b.c.keep();
  assert.deepEqual(b.log, ["GET /v1/push", "PUT /v1/push", "unsub", "sub", "PUT /v1/push"]);
  assert.equal(b.c.where(), "on");
});

test("서명 열쇠가 바뀌었으면 새로 등록한다", async () => {
  const b = browser({ perm: "granted", flag: true, have: { key: new Uint8Array(65).buffer, endpoint: "old" } });
  await b.c.keep();
  assert.deepEqual(b.log, ["GET /v1/push", "unsub", "sub", "PUT /v1/push"]);
});

test("끄면 등록을 지우고 다시 열어도 켜지지 않는다", async () => {
  const b = browser(); await b.c.ready(); await b.c.on(); await b.c.off();
  assert.equal(b.c.where(), "off");
  assert.equal(b.sub(), null);
  b.log.length = 0; await b.c.keep();
  assert.deepEqual(b.log, []);
});

test("sw.js: 온 글을 보여 주고, 누르면 그 주소를 연다. 화면·데이터는 저장하지 않는다", async () => {
  const src = readFileSync(new URL("../../../docs/sw.js", import.meta.url), "utf8"), on = {}, shown = [], opened = [];
  const self = { addEventListener: (k, f) => { on[k] = f; }, skipWaiting() {}, registration: { showNotification: async (t, o) => shown.push([t, o]) }, clients: { claim() {}, openWindow: async (u) => opened.push(u) } };
  vm.runInNewContext(src, { self });
  assert.ok(!on.fetch && !/caches/.test(src));
  let p; const wait = { waitUntil: (x) => { p = x; } };
  on.push({ ...wait, data: { json: () => ({ web_push: 8030, notification: { title: "코스맥스", body: "돌파선 넘음", navigate: "https://younggeun.github.io/Chart/stock/#192820", tag: "192820" } }) } }); await p;
  assert.equal(shown[0][0], "코스맥스");
  assert.equal(shown[0][1].body, "돌파선 넘음");
  on.push({ ...wait, data: null }); await p;                       // 비어 와도 꼭 보여 준다 (안 보여 주면 아이폰이 허락을 거둠)
  assert.equal(shown.length, 2);
  let closed = 0;
  on.notificationclick({ ...wait, notification: { data: shown[0][1].data, close: () => closed++ } }); await p;
  assert.deepEqual([closed, opened], [1, ["https://younggeun.github.io/Chart/stock/#192820"]]);
});
