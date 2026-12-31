// 사이트 문지기: 진짜 열쇠 서버(cloudflare/alert)를 가짜 DB 로 띄워 붙여 본다
import test from "node:test";
import assert from "node:assert/strict";
import gate from "../_worker.js";
import alert from "../../alert/src/index.js";
import { d1 } from "../../alert/test/d1.js";

const HOME = "https://claude-test.screener-claude.pages.dev", KEY = "test-only-alert-key-0123456789", GPT = "test-only-gpt-key-0123456789";
const back = { DB: d1(), ALERT_KEY: KEY, SITES: "https://screener-claude.pages.dev" };
let down = false, asked = 0;
globalThis.fetch = async (u, o) => { asked++; if (down) throw new Error("x"); return alert.fetch(new Request(u, o), back, {}); };
const env = { GPT_KEY: GPT, ASSETS: { fetch: async (r) => new Response("자료", { headers: { "content-type": new URL(r.url).pathname === "/" ? "text/html" : "application/json" } }) } };
const get = (path, headers = {}, e = env, method = "GET") => gate.fetch(new Request(HOME + path, { headers, method }), e);
const enter = (body, origin = HOME) => gate.fetch(new Request(HOME + "/_in", { method: "POST", headers: { origin, "content-type": "application/json" }, body: JSON.stringify(body) }), env);
const jar = (r) => r.headers.get("set-cookie").split(";")[0];

test("열쇠 없이는 화면도 자료도 안 보이고, 정한 곳만 열려 있다", async () => {
  const r = await get("/", { accept: "text/html" }), t = await r.text();
  assert.equal(r.status, 401); assert.match(t, /연동 열쇠/); assert.ok(!t.includes("자료"));
  for (const p of ["/reports/2026-12-30.json", "/dates.json", "/index.html", "/widget.js", "/levels/../dates.json", "/levels/a/b.json", "//dates.json", "/%2e/dates.json"]) assert.equal((await get(p)).status, 401, p);
  for (const p of ["/levels/latest.json", "/icons/icon-180.png", "/manifest.webmanifest"]) assert.equal((await get(p)).status, 200, p);
  for (const c of ["gate=x", "gate=" + "0".repeat(12) + "." + "0".repeat(64)]) assert.equal((await get("/dates.json", { cookie: c })).status, 401);
});

test("연동 열쇠를 넣으면 들어가고, MY 에서 끊으면 막힌다", async () => {
  assert.equal((await enter({ key: "틀린 열쇠", name: "a" })).status, 401);
  assert.equal((await enter({ key: KEY, name: "a" }, "https://evil.example")).status, 403);
  const r = await enter({ key: KEY, name: "시험 · 아이폰" }), d = await r.clone().json(), c = jar(r);
  assert.equal(r.status, 200); assert.match(r.headers.get("set-cookie"), /Secure; HttpOnly; SameSite=Lax/); assert.ok(!c.includes(KEY));
  const g = await get("/", { accept: "text/html", cookie: "a=1; " + c });
  assert.equal(await g.text(), "자료"); assert.equal(jar(g), c); assert.match(g.headers.get("cache-control"), /private/);
  const n = asked; await get("/dates.json", { cookie: c }); assert.equal(asked, n);                     // 10분 동안은 다시 묻지 않음
  assert.equal((await enter({ token: d.id + "." + d.key })).status, 200);                             // 이미 연동한 기기
  back.DB.raw.prepare("DELETE FROM devices").run();
  const now = Date.now; Date.now = () => now() + 11 * 60000;
  try { assert.equal((await get("/dates.json", { cookie: c })).status, 401); } finally { Date.now = now; }
  assert.equal((await enter({ token: d.id + "." + d.key })).status, 401);
});

test("GPT 열쇠는 읽기만 되고, 비밀값이 없거나 짧으면 안 통한다", async () => {
  const h = { authorization: "Bearer " + GPT };
  assert.equal((await get("/reports/2026-12-30.json", h)).status, 200);
  assert.equal((await get("/dates.json", h, env, "POST")).status, 405);
  assert.equal((await get("/dates.json", { authorization: "Bearer " + GPT + "x" })).status, 401);
  assert.equal((await get("/dates.json", h, { ...env, GPT_KEY: undefined })).status, 401);
  assert.equal((await get("/dates.json", { authorization: "Bearer abc" }, { ...env, GPT_KEY: "abc" })).status, 401);
  assert.equal((await alert.fetch(new Request("https://a.test/v1/devices", { headers: { ...h, origin: "https://screener-claude.pages.dev" } }), back, {})).status, 401);
});

test("확인하는 서버가 죽으면 열어 주지 않고 잠시 뒤라고 알린다", async () => {
  const c = jar(await enter({ key: KEY, name: "b" })); down = true;
  try {
    const r = await get("/", { accept: "text/html", cookie: c }); assert.equal(r.status, 503); assert.match(await r.text(), /조금 뒤/);
    assert.equal((await enter({ key: KEY, name: "c" })).status, 502);
  } finally { down = false; }
});
