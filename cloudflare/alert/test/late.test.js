// 저녁 스캔이 늦으면 알리기
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { d1 } from "./d1.js";
import { checkScan } from "../src/late.js";
import worker from "../src/index.js";

const DAY = "2026-12-29", at = (hm, day = DAY) => Date.parse(`${day}T${hm}:00+09:00`);
const old = { version: 1, date: "2026-12-28", next_open: DAY, stocks: {} }, done = { ...old, date: DAY, next_open: "2026-12-30" };

function setup(file, more = {}) {
  const s = { env: { DB: d1() }, sent: [], file, on: true, traded: DAY, asked: 0 };
  s.go = (hm, day) => checkScan(s.env, at(hm, day), { listening: async () => s.on, send: async (n) => { s.sent.push(...n.map((x) => x.title)); },
    file: async () => { if (s.file instanceof Error) throw s.file; return s.file; }, quote: async () => { s.asked++; return new Map(s.traded ? [["005930", { day: s.traded }]] : []); }, ...more });
  return s;
}

test("제때 올라왔으면 조용하다", async () => {
  const s = setup(done);
  for (const hm of ["18:50", "19:50", "20:50"]) assert.equal(await s.go(hm), "올라옴");
  assert.deepEqual(s.sent, []);
});

test("늦으면 한 번, 올라오면 한 번. 겹쳐 돌아도 한 번씩", async () => {
  const s = setup(old);
  await Promise.all([s.go("18:50"), s.go("18:50")]);
  await s.go("19:50");
  assert.deepEqual(s.sent, ["오늘 저녁 스캔이 늦어요"]);
  s.file = done;
  await s.go("20:50"); await s.go("20:50");
  assert.deepEqual(s.sent, ["오늘 저녁 스캔이 늦어요", "오늘 저녁 스캔이 올라왔어요"]);
});

test("끝까지 안 올라오면 마지막에 한 번 더", async () => {
  const s = setup(old);
  for (const hm of ["18:50", "19:50", "20:50"]) await s.go(hm);
  assert.deepEqual(s.sent, ["오늘 저녁 스캔이 늦어요", "오늘 스캔이 아직 안 올라왔어요"]);
});

test("휴장일·주말·기기 없음·파일을 못 받음에는 말하지 않는다", async () => {
  const s = setup({ ...old, date: "2026-12-30", next_open: "2027-01-04" });
  assert.equal(await s.go("18:50", "2026-12-31"), "휴장일");
  s.file = old;
  assert.equal(await s.go("18:50", "2027-01-02"), "쉼");
  s.on = false; assert.equal(await s.go("18:50"), "받을 기기 없음"); s.on = true;
  s.file = new Error("x"); assert.equal(await s.go("18:50"), "가격 파일 못 받음");
  s.file = null; assert.equal(await s.go("18:50"), "가격 파일 못 받음");
  assert.deepEqual(s.sent, []);
});

test("어제 스캔도 빠졌으면 오늘 장이 열렸는지 보고 말한다", async () => {
  const s = setup({ ...old, date: "2026-12-24", next_open: "2026-12-28" });
  s.traded = "2026-12-28"; assert.equal(await s.go("18:50"), "장이 열렸는지 모름");
  s.traded = null; assert.equal(await s.go("18:50"), "장이 열렸는지 모름");
  assert.deepEqual(s.sent, []);
  s.traded = DAY; await s.go("18:50");
  assert.deepEqual(s.sent, ["오늘 저녁 스캔이 늦어요"]);
});

test("예약 앞 두 줄이 맞는 일을 부른다 (셋째 줄은 market.test.js)", async () => {
  const crons = readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8").match(/^ {2}"([^"]+)",$/gm).map((x) => x.trim().slice(1, -2));
  assert.deepEqual(crons, ["* 0-6 * * MON-FRI", "*/10 9-12 * * MON-FRI", "*/3 0-6 * * MON-FRI"]);
  const asked = [], real = globalThis.fetch;
  globalThis.fetch = async (u) => { asked.push(String(u)); return { ok: false }; };
  try {
    const env = { DB: d1(), LEVELS: "https://x/levels" };
    for (const cron of crons.slice(0, 2)) await worker.scheduled({ cron }, env);      // 받을 기기가 없어 아무 데도 묻지 않는다
  } finally { globalThis.fetch = real; }
  assert.deepEqual(asked, []);
});
