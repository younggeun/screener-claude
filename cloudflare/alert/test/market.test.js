// 시장 수급 모으기: 언제 적고 언제 안 적는지, 화면에 주는 모양
import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { collect, dayFlow } from "../src/market.js";
import worker from "../src/index.js";
import { d1 } from "./d1.js";

const at = (s) => Date.parse(s + "+09:00"), SITE = "https://screener-claude.pages.dev";
const val = (day, n, fut = [n, 0, -n]) => ({ day, m: {
  KOSPI: { ix: 5000 + n, pre: 5000, spot: [n, -2 * n, n], fut: [["코스피200 선물", fut]] },
  KOSDAQ: { ix: 700 + n, pre: 700, spot: [-n, n, 0], fut: [["코스닥150 선물", [1, 2, 3]]] } } });
const put = (env, when, v) => collect(env, at(when), { market: async () => v });
const rows = (env) => env.DB.raw.prepare("SELECT count(*) n FROM market").get().n;

test("장중에 받은 것을 한 줄씩 적고, 하루치를 이어 준다", async () => {
  const env = { DB: d1() }, D = "2027-01-04";
  assert.equal(await put(env, D + "T09:03:20", val(D, 10)), "적음");
  await put(env, D + "T09:06:00", val(D, 20, null));                 // 선물만 못 받음 → 앞 값
  await put(env, D + "T09:12:00", val(D, 30));                       // 한 번 건너뛰어도 시각은 그대로
  const f = await dayFlow(env);
  assert.deepEqual([f.date, f.at, f.t], [D, "09:12", ["09:03", "09:06", "09:12"]]);
  assert.deepEqual(f.m.KOSPI.ix, [5010, 5020, 5030]);
  assert.deepEqual(f.m.KOSPI.spot, { f: [10, 20, 30], o: [-20, -40, -60], p: [10, 20, 30] });
  assert.deepEqual(f.m.KOSPI.fut, [["코스피200 선물", { f: [10, 10, 30], o: [0, 0, 0], p: [-10, -10, -30] }]]);
});

test("15:30 뒤 값은 마감 줄을 덮어쓴다", async () => {
  const env = { DB: d1() }, D = "2027-01-04";
  await put(env, D + "T15:30:00", val(D, 1)); await put(env, D + "T15:57:00", val(D, 2));
  const f = await dayFlow(env);
  assert.deepEqual([f.t, f.m.KOSPI.ix], [["15:30"], [5002]]);
});

test("휴장일·장 시간 밖·아직 어제 값이면 적지 않는다", async () => {
  const env = { DB: d1() };
  assert.equal(await put(env, "2027-01-01T11:00:00", val("2026-12-30", 5)), "장이 안 열림");
  for (const w of ["2027-01-04T08:59:00", "2027-01-04T16:00:00", "2027-01-02T11:00:00"]) assert.equal(await put(env, w, null), "쉼");
  assert.equal(rows(env), 0);
  await put(env, "2027-01-04T15:30:00", val("2027-01-04", 7));
  assert.equal(await put(env, "2027-01-05T09:00:00", val("2027-01-05", 7)), "아직 어제 값");
  assert.equal(await put(env, "2027-01-05T09:03:00", val("2027-01-05", 1)), "적음");
  assert.equal((await dayFlow(env)).date, "2027-01-05");
});

test("못 받거나 모양이 틀리면 적지 않고 오류로 남긴다", async () => {
  const env = { DB: d1() }, D = "2027-01-04", bad = val(D, 1); bad.m.KOSDAQ.spot = [1, null, 2];
  for (const v of [null, {}, bad]) await assert.rejects(put(env, D + "T10:00:00", v));
  assert.equal(rows(env), 0);
});

test("예약 셋째 줄이 부르고, 사이트는 연동 없이 읽는다", async () => {
  const D = "2027-01-04", env = { DB: d1(), SITES: SITE, MARKET: "https://market.test/" }, asked = [];
  mock.timers.enable({ apis: ["Date"], now: at(D + "T10:00:00") });
  mock.method(globalThis, "fetch", async (u) => { asked.push(String(u)); return Response.json(val(D, 3)); });
  try {
    await worker.scheduled({ cron: "*/3 0-6 * * MON-FRI" }, env);
    assert.deepEqual(asked, ["https://market.test/"]);
    const get = (origin) => worker.fetch(new Request("https://a.test/v1/market", { headers: { origin } }), env, {});
    assert.equal((await (await get(SITE)).json()).at, "10:00");
    assert.equal((await get("https://other.test")).status, 403);
  } finally { mock.timers.reset(); mock.restoreAll(); }
});

test("아직 모은 것이 없으면 빈 답", async () => { assert.deepEqual(await dayFlow({ DB: d1() }), { date: null, t: [], m: {} }); });
