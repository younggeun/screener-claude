// 화면 쪽 맞추기(docs/my-sync.js 의 client)를 진짜 Worker 코드와 붙여 본다. 지시서 4, 7-1
import test from "node:test";
import assert from "node:assert/strict";
import worker from "../src/index.js";
import MySync from "../../../docs/my-sync.js";
import { d1 } from "./d1.js";

const SITE = "https://screener-claude.pages.dev", KEY = "test-only-alert-key-0123456789";
const T = Date.parse("2026-12-28T10:00:00+09:00");
const env = () => ({ DB: d1(), ALERT_KEY: KEY, SITES: SITE });
const s = (code, added = "2026-12-24") => ({ code, name: "종목" + code, added, px: 1000, st: "P" });

function device(e, mywl = [], here = SITE) {
  const m = new Map([["mywl", JSON.stringify(mywl)]]), net = { up: true, before: null, calls: 0 };
  const store = { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
  const c = MySync.client({
    url: "https://alert.test", site: SITE, here, store, name: "기기",
    fetch: async (url, opt) => {
      net.calls++;
      if (!net.up) throw new TypeError("offline");
      const r = await worker.fetch(new Request(url, { ...opt, headers: { ...opt.headers, origin: SITE } }), e, {});
      if (net.before) { const f = net.before; net.before = null; f(); }
      return r;
    },
  });
  const now = { t: T };
  return { m, net, c, now, my: () => JSON.parse(m.get("mywl")).map((w) => w.code).sort(),
    star: (code, added) => c.save(MySync.add(c.rows(), s(code, added), now.t += 1000)),
    unstar: (code, day = "2026-12-29", t = now.t += 2 * 86400000) => c.save(MySync.remove(c.rows(), code, day, t)) };
}

test("처음 연동할 때 양쪽을 더하고, 빈 기기는 서버 목록을 받는다", async () => {
  const e = env(), a = device(e, [s("000001"), s("000002")]), b = device(e, [s("000003")]), z = device(e);
  for (const d of [a, b, z]) assert.equal(await d.c.link(KEY), "ok");
  await a.c.sync();
  for (const d of [a, b, z]) assert.deepEqual(d.my(), ["000001", "000002", "000003"]);
});

test("담고 빼면 다른 기기에도 똑같이 보인다", async () => {
  const e = env(), a = device(e), b = device(e);
  await a.c.link(KEY); await b.c.link(KEY);
  a.star("000001"); await a.c.sync(); await b.c.sync();
  assert.deepEqual(b.my(), ["000001"]);
  b.unstar("000001"); await b.c.sync(); await a.c.sync();
  assert.deepEqual(a.my(), []);
  await b.c.sync();
  assert.deepEqual(b.my(), []);
});

test("ALERT_KEY 는 기기에 저장하지 않는다", async () => {
  const a = device(env());
  await a.c.link(KEY);
  assert.ok(![...a.m.values()].some((v) => v.includes(KEY)));
});

test("서버에 못 닿으면 기기에 두고 다음에 보낸다", async () => {
  const e = env(), a = device(e), b = device(e);
  await a.c.link(KEY); await b.c.link(KEY);
  a.net.up = false; a.star("000001"); await a.c.sync();
  assert.equal(a.c.state.msg, "fail");
  assert.deepEqual(a.my(), ["000001"]);
  a.net.up = true; await a.c.sync(); await b.c.sync();
  assert.equal(a.c.state.msg, "ok");
  assert.deepEqual(b.my(), ["000001"]);
});

test("보내는 사이에 담거나 뺀 것이 답에 덮이지 않는다", async () => {
  const e = env(), a = device(e, [s("000001")]);
  await a.c.link(KEY);
  a.net.before = () => { a.star("000002"); a.unstar("000001"); };
  await a.c.sync();
  assert.deepEqual(a.my(), ["000002"]);
  await a.c.sync();
  const b = device(e); await b.c.link(KEY);
  assert.deepEqual(b.my(), ["000002"]);
});

test("서버가 안 받은 이상한 줄도 기기에서는 사라지지 않는다", async () => {
  const a = device(env(), [s("abcdef"), s("000001")]);
  await a.c.link(KEY); await a.c.sync();
  assert.deepEqual(a.my(), ["000001", "abcdef"]);
});

test("끊긴 기기는 목록을 그대로 두고 연동만 풀린다", async () => {
  const e = env(), a = device(e, [s("000001")]), b = device(e);
  await a.c.link(KEY); await b.c.link(KEY);
  const me = (await b.c.devices()).find((d) => !d.me);
  await b.c.unlink(me.id);
  await a.c.sync();
  assert.equal(a.c.linked(), false);
  assert.equal(a.c.state.msg, "out");
  assert.deepEqual(a.my(), ["000001"]);
});

test("이 기기를 끊으면 연동이 풀리고, 못 닿아도 이 기기에서는 풀린다", async () => {
  const e = env(), a = device(e), b = device(e);
  await a.c.link(KEY); await b.c.link(KEY);
  await a.c.unlink((await a.c.devices()).find((d) => d.me).id);
  assert.equal(a.c.linked(), false);
  assert.equal((await b.c.devices()).length, 1);
});

test("연동하지 않은 기기는 서버를 부르지 않는다", async () => {
  const a = device(env());
  a.star("000001"); await a.c.sync();
  assert.equal(a.net.calls, 0);
  assert.deepEqual(a.my(), ["000001"]);
});

test("틀린 열쇠·막힘·못 닿음을 구분해 알려 준다", async () => {
  const a = device(env());
  for (let i = 0; i < 5; i++) assert.equal(await a.c.link("wrong"), "key");
  assert.equal(await a.c.link(KEY), "wait");
  a.net.up = false;
  assert.equal(await a.c.link(KEY), "net");
  assert.equal(a.c.linked(), false);
});

test("다른 주소에서 열면 서버를 부르지 않고 주소가 다르다고 알려 준다", async () => {
  // 브라우저는 허용 안 된 주소의 요청을 막고 이유를 안 알려 줘서, 부르기 전에 스스로 확인해야 한다
  for (const here of ["https://younggeun.github.io", "https://claude-x.screener-claude.pages.dev"]) {
    const a = device(env(), [s("000001")], here);
    assert.equal(a.c.away, true);
    assert.equal(await a.c.link(KEY), "site");
    a.m.set("mylink", '{"id":"a1","key":"k"}');
    await a.c.sync();
    assert.equal(a.net.calls, 0);
    assert.deepEqual(a.my(), ["000001"]);
  }
  assert.equal(device(env()).c.away, false);
});

test("저장 칸이 깨져 있어도 멈추지 않는다", async () => {
  const a = device(env());
  a.m.set("mywl", "{깨짐"); a.m.set("mylink", "깨짐");
  assert.deepEqual(a.c.rows(), []);
  assert.equal(a.c.linked(), false);
});
