// 장중 화면 '새로 받기': 연동된 기기만, 정한 시간에만, 5분에 한 번. 예약 Worker 의 진짜 코드와 붙여 본다.
import test, { mock } from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import cron from "../../worker/src/index.js";
import { d1 } from "./d1.js";

const SITE = "https://screener-claude.pages.dev", KEY = "test-only-alert-key-0123456789";
async function setup(when, { next = "2026-12-30", gh = 204 } = {}) {
  mock.timers.enable({ apis: ["Date"], now: Date.parse(when + "+09:00") });
  const s = { gh, sent: [] };
  mock.method(globalThis, "fetch", async (u, o) => {
    if (String(u).startsWith("https://api.github.com/")) { s.sent.push([o.method, u.split("/workflows/")[1], JSON.parse(o.body).ref]); return new Response(s.gh === 204 ? null : "x", { status: s.gh }); }
    return Response.json({ version: 1, date: "2026-12-29", next_open: next, stocks: {} });
  });
  mock.method(console, "log", () => {}); mock.method(console, "error", () => {});
  const cenv = { GH_DISPATCH_TOKEN: "t", GH_REPO: "a/b", GH_INTRADAY: "intraday.yml" };
  s.env = { DB: d1(), ALERT_KEY: KEY, SITES: SITE, LEVELS: "https://levels.test/", CRON: { fetch: (u, o) => cron.fetch(new Request(u, o), cenv) } };
  s.call = async (method, path, auth, body) => {
    const r = await worker.fetch(new Request("https://alert.test" + path, { method, headers: { origin: SITE, "cf-connecting-ip": "203.0.113.7", ...(auth ? { authorization: "Bearer " + auth } : {}) }, body: body && JSON.stringify(body) }), s.env, {});
    return { status: r.status, body: await r.json() };
  };
  const d = (await s.call("POST", "/v1/devices", null, { key: KEY, name: "폰" })).body;
  s.auth = d.id + "." + d.key;
  s.look = (m) => s.call(m, "/v1/look", s.auth);
  return s;
}
test.afterEach(() => { mock.timers.reset(); mock.restoreAll(); });

test("누르면 한 번 부르고, 5분 안에는 다시 부르지 않는다", async () => {
  const s = await setup("2026-12-30T09:05:00");
  assert.deepEqual((await s.look("GET")).body, { open: true, day: "2026-12-30", ago: null });
  assert.deepEqual((await s.look("POST")).body, { open: true, day: "2026-12-30", ago: 0 });
  assert.deepEqual(s.sent, [["POST", "intraday.yml/dispatches", "main"]]);
  mock.timers.tick(299000);
  assert.equal((await s.look("POST")).body.ago, 299000); assert.equal(s.sent.length, 1);
  mock.timers.tick(1000);
  assert.equal((await s.look("POST")).body.ago, 0); assert.equal(s.sent.length, 2);
});

test("동시에 눌러도 한 번만 부른다", async () => {
  const s = await setup("2026-12-30T11:00:00");
  await Promise.all([s.look("POST"), s.look("POST"), s.look("POST")]);
  assert.equal(s.sent.length, 1);
});

test("연동 안 된 요청은 거절하고 아무것도 부르지 않는다", async () => {
  const s = await setup("2026-12-30T11:00:00");
  for (const m of ["GET", "POST"]) assert.equal((await s.call(m, "/v1/look")).status, 401);
  assert.equal((await s.call("POST", "/v1/look", "x.y")).status, 401);
  assert.equal(s.sent.length, 0);
});

test("장 시간 밖·주말·휴장일에는 부르지 않는다", async () => {
  for (const [when, next] of [["2026-12-30T09:04:00"], ["2026-12-30T15:31:00"], ["2027-01-02T11:00:00", "2027-01-04"], ["2026-12-31T11:00:00", "2027-01-04"]]) {
    const s = await setup(when, { next });
    assert.equal((await s.look("GET")).body.open, false, when);
    assert.equal((await s.look("POST")).body.open, false, when);
    assert.equal(s.sent.length, 0, when);
    mock.timers.reset(); mock.restoreAll();
  }
});

test("GitHub 가 안 받으면 알리고, 바로 다시 누를 수 있다", async () => {
  const s = await setup("2026-12-30T11:00:00", { gh: 500 });
  assert.equal((await s.look("POST")).status, 502);
  s.gh = 204;
  assert.equal((await s.look("POST")).body.ago, 0); assert.equal(s.sent.length, 2);
});

test("예약 Worker 는 정해진 요청 하나만 받는다", async () => {
  const s = await setup("2026-12-30T11:00:00");
  for (const [m, p] of [["GET", "/look"], ["POST", "/"], ["POST", "/scan"]]) assert.equal((await cron.fetch(new Request("https://c" + p, { method: m }), {})).status, 404);
  assert.equal((await cron.fetch(new Request("https://c/look", { method: "POST" }), {})).status, 503);   // 열쇠가 없으면 됐다고 하지 않는다
  assert.equal(s.sent.length, 0);
});
