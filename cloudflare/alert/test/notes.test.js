// 종목 메모 (src/notes.js). 차트와 스크리너가 같은 표를 쓴다. 글은 모두 지어낸 예시
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import worker from "../src/index.js";
import { syncNotes } from "../src/notes.js";
import { d1 } from "./d1.js";

const KEY = "test-only-alert-key-0123456789", SITES = /^SITES = "(.*)"$/m.exec(readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8"))[1];
const [HOME, CHART, TRIAL] = SITES.split(",").map((s) => s.trim());
const setup = () => ({ DB: d1(), ALERT_KEY: KEY, SITES });
async function call(env, method, path, { body, auth, origin = HOME } = {}) {
  const headers = { "cf-connecting-ip": "203.0.113.7", origin, ...(auth ? { authorization: "Bearer " + auth } : {}) };
  const r = await worker.fetch(new Request("https://alert.test" + path, { method, headers, body: body === undefined ? undefined : typeof body === "string" ? body : JSON.stringify(body) }), env, {});
  const text = await r.text();
  return { status: r.status, headers: r.headers, body: text ? JSON.parse(text) : null };
}
async function link(env, name, origin) { const r = await call(env, "POST", "/v1/devices", { body: { key: KEY, name }, origin }); assert.equal(r.status, 201); return r.body.id + "." + r.body.key; }
const note = (id, t, more = {}) => ({ id: id.padEnd(12, "0"), code: "005930", m: "예시 메모", made: 1000, at: 0, p: null, rm: 0, t, ...more });
const dead = (id, t, more = {}) => note(id, t, { m: "", rm: 1, ...more });
async function two() {
  const env = setup(), a = await link(env, "차트 · 아이폰", CHART), b = await link(env, "스크리너");
  const post = (auth, origin) => async (...rows) => { const r = await call(env, "POST", "/v1/notes", { auth, origin, body: { rows } }); assert.equal(r.status, 200); return r.body.rows; };
  return { env, auth: b, a: post(a, CHART), b: post(b, HOME) };
}

test("두 기기가 따로 쓴 메모가 둘 다 남고, 만든 순서로 온다. 같은 메모는 늦게 고친 쪽", async () => {
  const { a, b } = await two();
  await a(note("bbbb", 10, { made: 2000, at: 1767340800000, p: 70000.5 }));
  assert.deepEqual(await b(note("aaaa", 11, { code: "fut:xyz:SMSN", made: 1500 })), [note("aaaa", 11, { code: "fut:xyz:SMSN", made: 1500 }), note("bbbb", 10, { made: 2000, at: 1767340800000, p: 70000.5 })]);
  await b(note("bbbb", 30, { m: "늦게 고침" }));
  const got = (await a(note("bbbb", 20, { m: "먼저 고침" }))).find((w) => w.id.startsWith("bbbb"));
  assert.deepEqual([got.m, got.t], ["늦게 고침", 30]);
  assert.equal(got.made, 2000, "처음 쓴 때는 안 바뀐다");
});

test("지운 메모는 오래 꺼 둔 기기를 켜도 안 살아나고, 되돌리면 양쪽에 돌아온다", async () => {
  const { a, b } = await two(), old = note("aaaa", 10);
  await a(old); await b(dead("aaaa", 20));
  assert.deepEqual(await a(old), [dead("aaaa", 20)]);
  await b(note("aaaa", 30, { m: "되돌림" }));
  assert.deepEqual(await a(), [note("aaaa", 30, { m: "되돌림" })]);
});

test("때가 같으면 지운 쪽, 그것도 같으면 있던 줄. 한 번에 같은 메모가 두 줄 와도 같다", async () => {
  const { a } = await two();
  await a(note("aaaa", 10));
  assert.equal((await a(note("aaaa", 10, { m: "다른 글" })))[0].m, "예시 메모");
  assert.equal((await a(dead("aaaa", 10)))[0].rm, 1);
  assert.equal((await a(note("aaaa", 10)))[0].rm, 1);
  const got = await a(note("bbbb", 10), dead("bbbb", 12), note("bbbb", 11));
  assert.equal(got.find((w) => w.id.startsWith("bbbb")).rm, 1);
});

test("종목과 처음 쓴 때는 처음 들어온 값을 지킨다", async () => {
  const { a } = await two();
  await a(note("aaaa", 10));
  assert.deepEqual(await a(note("aaaa", 20, { code: "000660", made: 5 })), [note("aaaa", 20)]);
});

test("지운 줄의 글·때·가격은 서버에 남지 않는다 (글을 붙여 보내도)", async () => {
  const { env, a } = await two();
  await a(note("aaaa", 10, { m: "비밀 글", at: 5000, p: 70000 }));
  await a(note("aaaa", 20, { m: "비밀 글", at: 5000, p: 70000, rm: 1 }), note("bbbb", 20, { m: "비밀 글", rm: 1 }));
  const rows = env.DB.raw.prepare("SELECT * FROM notes").all().map((r) => ({ ...r }));
  assert.deepEqual(rows, [dead("aaaa", 20), dead("bbbb", 20)]);
});

test("시계가 하루 앞선 기기가 계속 이기지 않는다", async () => {
  const env = setup(), now = 1767340800000, day = 864e5, send = async (at, t, m) => (await syncNotes(env, { rows: [note("aaaa", t, { m })] }, at)).rows[0];
  assert.equal((await send(now, now + day, "앞선 시계")).t, now + 60000, "지금 + 60초로 당긴다");
  const got = await send(now + 61000, now + 61000, "바른 시계로 1분 뒤에 고침");
  assert.deepEqual([got.m, got.t], ["바른 시계로 1분 뒤에 고침", now + 61000]);
});

test("이상한 줄은 건너뛰고 나머지는 저장, 모르는 칸은 버리고 이상한 값은 비운다", async () => {
  const { env, auth } = await two(), ok = note("aaaa", 10);
  const bad = [null, 3, { ...ok, id: "short" }, { ...ok, id: 123456789 }, { ...ok, id: "ABCDEFGHIJ" }, { ...ok, code: "5930" }, { ...ok, code: 123456 }, { ...ok, code: "fut:" }, { ...ok, code: "fut:<b>" },
    { ...ok, made: 0 }, { ...ok, made: "1" }, { ...ok, t: 1.5 }, { ...ok, t: undefined }, { ...ok, m: " \n\t " }, { ...ok, m: 5 }, { ...ok, m: undefined }];
  const r = await call(env, "POST", "/v1/notes", { auth, body: { rows: [...bad, { ...ok, buy: 99, at: -5, p: "70000", rm: "1" }, note("bbbb", 10, { at: 1.5, p: -1, rm: 2 }), note("cccc", 10, { at: 7, p: 0 })] } });
  assert.equal(r.status, 200);
  assert.equal(r.body.skipped, bad.length);
  assert.deepEqual(r.body.rows, [ok, note("bbbb", 10), note("cccc", 10, { at: 7 })]);
});

test("글: 줄바꿈은 빈칸, 80자까지, 그림 글자는 안 잘리고, 꺾쇠는 글자 그대로", async () => {
  const { a } = await two(), m = async (s, t) => (await a(note("aaaa", t, { m: s })))[0].m;
  assert.equal(await m("  첫 줄\n둘째\u0000줄\u2028끝  ", 1), "첫 줄 둘째 줄 끝");
  assert.equal(await m("가".repeat(100), 2), "가".repeat(80));
  assert.equal(await m("가".repeat(79) + "🚀🚀", 3), "가".repeat(79) + "🚀");
  assert.equal(await m("<img src=x onerror=alert(1)>'\"\\", 4), "<img src=x onerror=alert(1)>'\"\\");
  assert.equal(await m("반쪽\ud83d", 5), "반쪽\ufffd");
  assert.equal(await m("12345", 6), "12345");
});

test("한글로 꽉 찬 3000줄은 되고 3001줄은 413. 다른 주소의 크기 한도는 그대로", async () => {
  const { env, auth } = await two(), full = Array.from({ length: 3001 }, (_, i) => note("n" + String(i).padStart(23, "0"), 1767340800000, { m: "가".repeat(80), made: 1767340800000 + i, at: 1767340800000, p: 123456.78 }));
  const post = (rows) => call(env, "POST", "/v1/notes", { auth, body: { rows } });
  assert.equal((await post(full)).status, 413);
  assert.equal((await post([])).body.rows.length, 0, "넘으면 하나도 안 넣는다");
  const r = await post(full.slice(0, 3000));
  assert.deepEqual([r.status, r.body.rows.length, r.body.skipped], [200, 3000, 0]);
  const before = env.DB.raw.prepare("SELECT total_changes() n").get().n;
  await post(full.slice(0, 3000));
  assert.equal(env.DB.raw.prepare("SELECT total_changes() n").get().n, before, "안 바뀐 줄은 쓰지 않는다");
  assert.equal((await call(env, "POST", "/v1/notes", { auth, body: "x".repeat(1500001) })).status, 413);
  assert.equal((await call(env, "POST", "/v1/stars", { auth, body: "x".repeat(600001) })).status, 413);
  assert.equal((await call(env, "POST", "/v1/notes", { auth, body: { rows: {} } })).status, 400);
});

test("허용한 사이트 셋만, 연동한 기기만. OPTIONS 도", async () => {
  const { env, auth } = await two();
  assert.deepEqual([HOME, CHART, TRIAL], ["https://screener-claude.pages.dev", "https://younggeun.github.io", "https://claude-festive-newton-aqhgnb-chart.screener-83c803.workers.dev"]);
  for (const origin of [HOME, CHART, TRIAL]) {
    const p = await call(env, "OPTIONS", "/v1/notes", { origin });
    assert.deepEqual([p.status, p.headers.get("access-control-allow-origin")], [204, origin]);
    assert.equal((await call(env, "POST", "/v1/notes", { auth, origin, body: { rows: [] } })).status, 200);
    assert.equal((await call(env, "POST", "/v1/notes", { origin, body: { rows: [] } })).status, 401);
  }
  for (const origin of ["https://evil.example", "http://younggeun.github.io", "https://younggeun.github.io.evil.example", "https://x-chart.screener-83c803.workers.dev"]) for (const how of ["OPTIONS", "POST"]) {
    const r = await call(env, how, "/v1/notes", { auth, origin, body: how === "POST" ? { rows: [] } : undefined });
    assert.deepEqual([r.status, r.headers.get("access-control-allow-origin")], [403, null], origin);
  }
});

test("메모를 맞춰도 MY 답과 알림 쪽 표·묶음은 그대로", async () => {
  const { env, auth, a, b } = await two(), star = { code: "005930", name: "종목", added: "2026-12-24", px: 1000, st: "P", t: 5 };
  await call(env, "POST", "/v1/stars", { auth, body: { rows: [star] } });
  await call(env, "PUT", "/v1/groups", { auth, body: { hold: true } });
  const tables = env.DB.raw.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name <> 'notes'").all().map((r) => r.name);
  const look = async () => JSON.stringify([(await call(env, "POST", "/v1/stars", { auth, body: { rows: [] } })).body, (await call(env, "GET", "/v1/watch", { auth })).body, tables.map((t) => env.DB.raw.prepare(`SELECT * FROM ${t}`).all())]);
  const before = await look();
  await a(note("aaaa", 10)); await b(dead("aaaa", 20), note("bbbb", 20));
  assert.ok(tables.includes("watch") && tables.includes("devices"));
  assert.equal(await look(), before);
});

test("저장이 실패해도 로그와 답에 메모 글과 종목이 없다", async () => {
  const { env, auth } = await two(), said = [], was = console.error;
  env.DB.raw.exec("DROP TABLE notes"); console.error = (...x) => said.push(x.join(" "));
  try {
    const r = await call(env, "POST", "/v1/notes", { auth, body: { rows: [note("aaaa", 10, { m: "비밀 글" })] } });
    assert.equal(r.status, 500);
    assert.ok(said.length && !/비밀|005930|aaaa/.test(said.join() + JSON.stringify(r.body)));
  } finally { console.error = was; }
});
