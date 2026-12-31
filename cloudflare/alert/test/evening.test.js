// MY 저녁 알림
import test from "node:test";
import assert from "node:assert/strict";
import { d1 } from "./d1.js";
import { evening, found, lastEve, note } from "../src/evening.js";
import { groups, putGroups } from "../src/groups.js";
import worker from "../src/index.js";

const DAY = "2027-01-04", at = (hm, day = DAY) => Date.parse(`${day}T${hm}:00+09:00`);
const snap = (c, day = DAY) => ({ date: day, c: Object.fromEntries(Object.entries(c).map(([k, [close, prev]]) => [k, ["이름" + k, close, (close / prev - 1) * 100, "", ""]])) });

function setup() {
  const env = { DB: d1() }, s = { env, sent: [], asked: [], files: {} };
  s.go = (hm = "18:20", day) => evening(env, at(hm, day), { groups: () => groups(env), send: async (n) => { s.sent.push(...n); }, page: async (p) => { s.asked.push(p); if (s.files[p] instanceof Error) throw s.files[p]; return s.files[p] ?? null; } });
  s.star = (code, rm = null) => env.DB.raw.prepare("INSERT INTO stars (code, added, name, px, st, rm, t) VALUES (?, '2026-12-24', ?, 100, '', ?, 1)").run(code, "담은" + code, rm);
  s.watch = (code, price, dir, say, close, day = DAY) => env.DB.raw.prepare("INSERT INTO watch (day, code, price, dir, name, say, src, close) VALUES (?, ?, ?, ?, 'x', ?, 'MY', ?)").run(day, code, price, dir, say, close);
  s.hit = (code, price, dir) => env.DB.raw.prepare("INSERT INTO sent (day, code, price, dir, at, name, say) VALUES (?, ?, ?, ?, 1, 'x', 'y')").run(DAY, code, price, dir);
  s.scan = (c, cal = { ev: [], earn: {} }, day = DAY) => { s.files = { "dates.json": [day, "2026-12-30"], [`snap/${day}.json`]: snap(c, day), "cal/latest.json": cal }; };
  return s;
}

test("깨짐·밀림·돌파·버팀·일정을 가려 급한 것부터 한 알림으로", async () => {
  const s = setup();
  for (const c of ["000001", "000002", "000003", "000004", "000005"]) s.star(c);
  s.star("000009", "2026-12-30");                                                   // 뺀 종목
  s.watch("000001", 27000, "down", "지지 27,000 닿음", 28000); s.hit("000001", 27000, "down");
  s.watch("000002", 18350, "up", "뚫을 자리 18,350 넘음", 18000);
  s.watch("000003", 41200, "down", "지지 41,200 닿음", 42000); s.watch("000003", 45000, "up", "뚫을 자리 45,000 넘음", 42000); s.hit("000003", 45000, "up");
  s.watch("000004", 500, "up", "저항 500 넘음", 490); s.hit("000004", 500, "up");
  s.watch("000009", 41200, "down", "지지 41,200 닿음", 42000);
  s.scan({ "000001": [27500, 28000], "000002": [18900, 18000], "000003": [40350, 42000], "000004": [495, 490], "000005": [100, 100], "000009": [1, 1] }, { ev: [["2027-01-07", "000005", "보호예수 끝", "", 0], ["2027-01-08", "000005", "감자", "", 0]], earn: { "000001": ["2027-01-06", 0, ""], "000002": ["2027-01-05", 2, ""] } });
  assert.equal(await s.go(), "알림");
  const e = await lastEve(s.env);
  assert.deepEqual(e.rows.map((x) => [x.code.at(-1), x.k]), [["3", "깨짐"], ["4", "밀림"], ["2", "돌파"], ["1", "버팀"], ["1", "일정"], ["5", "일정"]]);
  assert.deepEqual(s.sent, [{ title: "MY 5종목에 변화", body: "이름000003 지지 41,200 깨짐\n이름000004 저항 500 넘었다 밀림\n이름000002 뚫을 자리 18,350 넘고 마감\n외 3개", url: "https://screener-claude.pages.dev/#my", tag: "eve" }]);
  assert.equal(await s.go("18:30"), "끝남"); assert.equal(s.sent.length, 1);
});

test("어제도 깨져 있던 자리, 안 닿은 자리, 액면분할은 말하지 않는다. 정확히 같은 가격은 지킨 것", () => {
  const w = (price, dir, close) => [{ code: "1", price, dir, close, say: `지지 ${price} 닿음` }], run = (watch, close, prev, sent = []) => found(DAY, [{ code: "1", name: "a" }], watch, sent, snap({ 1: [close, prev] }), null).map((x) => x.k);
  assert.deepEqual(run(w(100, "down", 98), 97, 98), []);
  assert.deepEqual(run(w(100, "down", 110), 105, 110), []);
  assert.deepEqual(run(w(100, "down", 110), 20, 22), []);
  assert.deepEqual(run(w(100, "down", 102), 100, 102, [{ code: "1", price: 100, dir: "down" }]), ["버팀"]);
  assert.deepEqual(run(w(100, "up", 98), 100, 98), []);
  assert.deepEqual(found(DAY, [{ code: "2", name: "없음" }], [], [], snap({}), null), []);
});

test("알림에 쓰는 자리 이름", () => {
  const t = (say, dir = "down") => found(DAY, [{ code: "1" }], [{ code: "1", price: 8220, dir, close: 8500, say }], [], snap({ 1: [8000, 8500] }), null)[0].what;
  assert.deepEqual(["지지 8,220 닿음", "10일선 8,220 닿음", "피벗 8,220까지 내려옴", "돌파 자리로 돌아옴 (8,220)"].map((x) => t(x)), ["지지", "10일선", "피벗", "돌파 자리"]);
});

test("스캔이 올라올 때까지 기다리고, 조용한 날과 꺼 둔 날은 안 울리되 화면에는 남는다", async () => {
  const s = setup();
  assert.equal(await s.go(), "MY 없음"); assert.deepEqual(s.asked, []);
  s.star("000001"); s.files = { "dates.json": ["2026-12-30"] };
  assert.equal(await s.go(), "스캔 기다림"); assert.deepEqual(s.asked, ["dates.json"]);
  assert.equal(await s.go("18:20", "2027-01-03"), "쉼");
  s.scan({ "000001": [100, 100] }); s.files["cal/latest.json"] = new Error("x");
  assert.equal(await s.go("18:40"), "조용함"); assert.deepEqual((await lastEve(s.env)).rows, []);
  await putGroups(s.env, { eve: false });
  s.watch("000001", 95, "down", "지지 95 닿음", 100, "2027-01-05"); s.scan({ "000001": [90, 100] }, undefined, "2027-01-05");
  assert.equal(await s.go("18:20", "2027-01-05"), "꺼 둠"); assert.equal((await lastEve(s.env)).rows.length, 1); assert.deepEqual(s.sent, []);
});

test("같은 일정은 처음 들어온 날만 울린다. 겹쳐 돌아도 한 번", async () => {
  const s = setup(), cal = { ev: [], earn: { "000001": ["2027-01-07", 1, ""] } };
  s.star("000001"); s.scan({ "000001": [100, 100] }, cal);
  await Promise.all([s.go(), s.go()]);
  assert.deepEqual(s.sent.map((n) => n.body), ["이름000001 1/7 실적 발표"]);
  s.scan({ "000001": [100, 100] }, cal, "2027-01-05");
  assert.equal(await s.go("18:20", "2027-01-05"), "조용함"); assert.equal((await lastEve(s.env)).rows.length, 1);
  assert.match(note("2027-01-05", [{ code: "1", name: "a", k: "일정", what: "감자", d: "2027-01-07" }]).body, /모레 감자/);
});

test("저녁 예약: 10분마다 MY 를 보고, 50분에는 늦었는지도 본다. 21:50 에는 늦었는지 안 본다", async () => {
  const real = [globalThis.fetch, Date.now], asked = [], env = { DB: d1(), LEVELS: "https://s.test/levels/latest.json" };
  env.DB.raw.prepare("INSERT INTO stars (code, added, name, px, st, t) VALUES ('000001', '2026-12-24', 'a', 1, '', 1)").run();
  env.DB.raw.prepare("INSERT INTO devices (id, hash, name, made, seen, push) VALUES ('a', 'b', 'c', 1, 1, '{}')").run();
  globalThis.fetch = async (u) => { asked.push(new URL(u).pathname); return { ok: false }; };
  try { for (const [hm, want] of [["18:20", ["/dates.json"]], ["18:50", ["/dates.json", "/levels/latest.json"]], ["21:50", ["/dates.json"]]]) { asked.length = 0; Date.now = () => at(hm); await worker.scheduled({ cron: "*/10 9-12 * * MON-FRI" }, env); assert.deepEqual(asked.sort(), want, hm); } }
  finally { [globalThis.fetch, Date.now] = real; }
});
