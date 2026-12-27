// screener-alert Worker: 기기 연동과 MY 보관. 지시서 7-1, 7-2
import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { d1 } from "./d1.js";

const SITE = "https://screener-claude.pages.dev", KEY = "test-only-alert-key-0123456789";
const setup = (more = {}) => ({ DB: d1(), ALERT_KEY: KEY, SITES: SITE, ...more });
async function call(env, method, path, { body, auth, origin = SITE, ip = "203.0.113.7" } = {}) {
  const headers = { "cf-connecting-ip": ip };
  if (origin) headers.origin = origin;
  if (auth) headers.authorization = "Bearer " + auth;
  const r = await worker.fetch(new Request("https://alert.test" + path, { method, headers, body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body) }), env, {});
  const text = await r.text();
  return { status: r.status, headers: r.headers, body: text ? JSON.parse(text) : null };
}
async function link(env, name = "아이폰", opt = {}) {
  const r = await call(env, "POST", "/v1/devices", { body: { key: KEY, name }, ...opt });
  assert.equal(r.status, 201);
  return { id: r.body.id, auth: r.body.id + "." + r.body.key };
}
const star = (code, added, t, more = {}) => ({ code, name: "종목", added, px: 1000, st: "P", t, ...more });

test("열쇠가 맞으면 연동되고, 서버에는 열쇠 대신 해시만 남는다", async () => {
  const env = setup(), a = await link(env);
  const row = env.DB.raw.prepare("SELECT * FROM devices").get();
  assert.equal(row.id, a.id);
  assert.ok(!JSON.stringify(row).includes(a.auth.split(".")[1]));
  assert.ok(!JSON.stringify(row).includes(KEY));
});

test("열쇠가 틀리면 거절, 다섯 번 이어지면 맞는 열쇠도 잠시 막고, 시간이 지나면 풀린다", async () => {
  const env = setup(), bad = () => call(env, "POST", "/v1/devices", { body: { key: "wrong", name: "x" } });
  for (let i = 0; i < 5; i++) assert.equal((await bad()).status, 401);
  assert.equal((await bad()).status, 429);
  assert.equal((await call(env, "POST", "/v1/devices", { body: { key: KEY, name: "x" } })).status, 429);
  assert.equal((await call(env, "POST", "/v1/devices", { body: { key: KEY, name: "다른 곳" }, ip: "198.51.100.9" })).status, 201);
  env.DB.raw.exec("UPDATE tries SET since = since - 700000");
  await link(env);
});

test("ALERT_KEY 가 없거나 짧으면 연동을 받지 않는다", async () => {
  for (const k of [undefined, "", "short"]) {
    const r = await call(setup({ ALERT_KEY: k }), "POST", "/v1/devices", { body: { key: k ?? "", name: "x" } });
    assert.equal(r.status, 503);
  }
});

test("기기 열쇠가 없거나 틀리거나 끊긴 기기면 거절", async () => {
  const env = setup(), a = await link(env, "폰"), b = await link(env, "PC");
  const post = (auth) => call(env, "POST", "/v1/stars", { auth, body: { rows: [] } });
  assert.equal((await post()).status, 401);
  assert.equal((await post(a.id + ".nope")).status, 401);
  assert.equal((await post(a.id + "." + b.auth.split(".")[1])).status, 401);
  assert.equal((await post(KEY)).status, 401);
  assert.equal((await post(a.auth)).status, 200);
  assert.equal((await call(env, "DELETE", "/v1/devices/" + a.id, { auth: b.auth })).status, 200);
  assert.equal((await post(a.auth)).status, 401);
  assert.equal((await post(b.auth)).status, 200);
});

test("다른 사이트나 출처 없는 요청은 거절하고, 허용한 사이트에만 CORS 를 준다", async () => {
  const env = setup(), a = await link(env);
  for (const origin of ["https://evil.example", "https://claude-x.screener-claude.pages.dev", null]) {
    const r = await call(env, "POST", "/v1/stars", { auth: a.auth, body: { rows: [] }, origin });
    assert.equal(r.status, 403);
    assert.equal(r.headers.get("access-control-allow-origin"), null);
  }
  const p = await call(env, "OPTIONS", "/v1/stars");
  assert.equal(p.status, 204);
  assert.equal(p.headers.get("access-control-allow-origin"), SITE);
  assert.match(p.headers.get("access-control-allow-headers"), /authorization/);
  assert.match(p.headers.get("access-control-allow-methods"), /DELETE/);
});

test("사이트 목록에 주소를 더하면 그 사이트도 된다", async () => {
  const env = setup({ SITES: SITE + ", https://younggeun.github.io" });
  await link(env, "차트", { origin: "https://younggeun.github.io" });
});

test("두 기기가 같은 MY 를 본다: 담기, 빼기, 다시 담기", async () => {
  const env = setup(), a = await link(env, "사파리"), b = await link(env, "홈 화면");
  const post = async (d, rows) => (await call(env, "POST", "/v1/stars", { auth: d.auth, body: { rows } })).body.rows;
  await post(a, [star("005930", "2026-12-24", 10)]);
  assert.deepEqual(await post(b, []), [star("005930", "2026-12-24", 10)]);
  await post(b, [star("005930", "2026-12-24", 20, { rm: "2026-12-28" })]);
  const back = await post(a, [star("005930", "2026-12-24", 10)]);      // a 는 아직 옛 줄
  assert.equal(back.length, 1);
  assert.equal(back[0].rm, "2026-12-28");
  assert.equal((await post(a, [star("005930", "2026-12-29", 30)])).length, 2);
});

test("빈 기기를 연동해도 서버 목록은 그대로", async () => {
  const env = setup(), a = await link(env), rows = [star("005930", "2026-12-24", 10), star("0015G0", "2026-12-24", 11)];
  await call(env, "POST", "/v1/stars", { auth: a.auth, body: { rows } });
  const b = await link(env, "새 폰");
  const r = await call(env, "POST", "/v1/stars", { auth: b.auth, body: { rows: [] } });
  assert.equal(r.body.rows.length, 2);
  assert.equal(env.DB.raw.prepare("SELECT count(*) n FROM stars").get().n, 2);
});

test("때가 같으면 뺀 쪽이 이긴다 (화면의 규칙과 같게)", async () => {
  const env = setup(), a = await link(env), post = async (rows) => (await call(env, "POST", "/v1/stars", { auth: a.auth, body: { rows } })).body.rows;
  await post([star("005930", "2026-12-24", 10)]);
  assert.ok((await post([star("005930", "2026-12-24", 10, { rm: "2026-12-28" })]))[0].rm);
  assert.ok((await post([star("005930", "2026-12-24", 10)]))[0].rm);
});

test("이상한 줄은 건너뛰고 나머지는 저장, 모르는 칸은 버린다", async () => {
  const env = setup(), a = await link(env), good = star("005930", "2026-12-24", 10);
  const rows = [good, star("bad", "2026-12-24", 1), star("000660", "어제", 1), star("000660", "2026-02-31", 1), star("000660", "2026-12-24", 1, { px: 0 }),
    star("000660", "2026-12-24", "x"), star("000660", "2026-12-24", 1, { rm: "x" }), null, { ...star("035720", "2026-12-24", 15), buy: 99, qty: 3 }];
  const r = await call(env, "POST", "/v1/stars", { auth: a.auth, body: { rows } });
  assert.equal(r.status, 200);
  assert.equal(r.body.skipped, 7);
  assert.deepEqual(r.body.rows, [good, star("035720", "2026-12-24", 15)]);
});

test("미래로 틀어진 기기 시계는 지금으로 당겨 저장한다", async () => {
  const env = setup(), a = await link(env);
  const r = await call(env, "POST", "/v1/stars", { auth: a.auth, body: { rows: [star("005930", "2026-12-24", Date.now() + 9e9)] } });
  assert.ok(r.body.rows[0].t <= Date.now() + 60000);
});

test("너무 크거나 깨진 요청, 없는 주소", async () => {
  const env = setup(), a = await link(env), post = (body) => call(env, "POST", "/v1/stars", { auth: a.auth, body });
  assert.equal((await post("{깨짐")).status, 400);
  assert.equal((await post({ rows: "x" })).status, 400);
  assert.equal((await post("x".repeat(600001))).status, 413);
  assert.equal((await call(env, "GET", "/v1/none", { auth: a.auth })).status, 404);
  assert.equal((await call(env, "GET", "/", {})).status, 404);
});

test("기기 목록: 이름과 지금 기기 표시만, 해시는 안 준다. 없는 기기 끊기는 404", async () => {
  const env = setup(), a = await link(env, "  아이폰 홈 화면\u0007  "), b = await link(env, "PC");
  env.DB.raw.prepare("UPDATE devices SET made = made + 1 WHERE id = ?").run(b.id);   // 같은 1/1000초에 연동되면 순서가 id 로 갈려서
  const r = await call(env, "GET", "/v1/devices", { auth: a.auth });
  assert.deepEqual(r.body.devices.map((d) => [d.name, d.me]), [["아이폰 홈 화면", true], ["PC", false]]);
  assert.deepEqual(Object.keys(r.body.devices[0]).sort(), ["id", "last", "made", "me", "name", "push", "seen"]);
  assert.equal((await call(env, "DELETE", "/v1/devices/zzz", { auth: a.auth })).status, 404);
  assert.equal((await call(env, "DELETE", "/v1/devices/" + a.id, { auth: a.auth })).status, 200);
  assert.equal((await call(env, "GET", "/v1/devices", { auth: a.auth })).status, 401);
  assert.equal((await call(env, "GET", "/v1/devices", { auth: b.auth })).body.devices.length, 1);
});

test("기기는 20대까지", async () => {
  const env = setup();
  for (let i = 0; i < 20; i++) await link(env, "기기" + i);
  assert.equal((await call(env, "POST", "/v1/devices", { body: { key: KEY, name: "하나 더" } })).status, 409);
});

test("DB 가 고장 나면 500 이고 속 내용은 안 보여 준다", async () => {
  const env = setup(), a = await link(env), err = console.error; console.error = () => {};
  try {
    env.DB = { prepare() { throw new Error("secret detail"); } };
    const r = await call(env, "POST", "/v1/stars", { auth: a.auth, body: { rows: [] } });
    assert.equal(r.status, 500);
    assert.ok(!JSON.stringify(r.body).includes("secret detail"));
    assert.equal(r.headers.get("access-control-allow-origin"), SITE);
  } finally { console.error = err; }
});
