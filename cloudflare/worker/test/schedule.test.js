// 10분 예약 안에서 시각으로 고르는 일들. 실제 요청은 보내지 않는다 (fetch 를 가로챔)
import assert from "node:assert/strict";
import { test } from "node:test";
import worker from "../src/index.js";

const env = { RENDER_HEALTH: "https://render.test/healthz", GH_REPO: "a/screener", GH_WORKFLOW: "scan.yml", GH_SNAP: "close-snap.yml",
  GH_CHART_REPO: "a/chart", GH_CHART: "data.yml", GH_DISPATCH_TOKEN: "t" };

async function run(at, { cron = "*/10 * * * *", reply = () => 204, e = env } = {}) {
  const calls = [], jobs = [], old = globalThis.fetch;
  globalThis.fetch = async (url, o = {}) => {
    calls.push({ url: String(url), body: o.body && JSON.parse(o.body) });
    return new Response(null, { status: String(url).includes("api.github.com") ? reply(String(url)) : 200 });
  };
  try {
    await worker.scheduled({ cron, scheduledTime: Date.parse(at) }, e, { waitUntil: (p) => jobs.push(p) });
    const done = await Promise.allSettled(jobs);
    return { calls, chart: calls.filter((c) => c.url.includes("/a/chart/")), failed: done.filter((d) => d.status === "rejected").length };
  } finally { globalThis.fetch = old; }
}

// 2026-12-30 은 수요일
test("국장 마감 뒤 세 번, 차트 갱신을 auto 로 부른다", async () => {
  for (const t of ["16:20", "17:40", "20:30"]) {
    const { calls, chart } = await run(`2026-12-30T${t}:00+09:00`);
    assert.equal(chart.length, 1, t);
    assert.equal(chart[0].url, "https://api.github.com/repos/a/chart/actions/workflows/data.yml/dispatches");
    assert.deepEqual(chart[0].body, { ref: "main", inputs: { auto: "true" } });
    assert.equal(calls.length, 2, "Render 깨우기도 그대로");
  }
});

test("미장 마감 뒤 07:20 은 한국 화~토", async () => {
  const want = { "2026-12-28": 0, "2026-12-29": 1, "2026-12-30": 1, "2026-12-31": 1, "2027-01-01": 1, "2027-01-02": 1, "2027-01-03": 0 };
  for (const [d, n] of Object.entries(want)) assert.equal((await run(`${d}T07:20:00+09:00`)).chart.length, n, d);
});

test("주말 오후에는 부르지 않는다", async () => {
  for (const d of ["2027-01-02", "2027-01-03"]) for (const t of ["16:20", "17:40", "20:30"]) assert.equal((await run(`${d}T${t}:00+09:00`)).chart.length, 0, d + t);
});

test("평일 하루 144번 중 차트는 네 번, 정규장 봉 저장은 두 번뿐", async () => {
  let chart = 0, snap = 0;
  for (let i = 0; i < 144; i++) {
    const r = await run(new Date(Date.parse("2026-12-30T00:00:00+09:00") + i * 6e5).toISOString());
    chart += r.chart.length; snap += r.calls.filter((c) => c.url.includes("close-snap.yml")).length;
  }
  assert.deepEqual([chart, snap], [4, 2]);
});

test("차트 권한이 없어도 Render 깨우기는 되고, 실패는 기록에 남는다", async () => {
  const { calls, failed } = await run("2026-12-30T16:20:00+09:00", { reply: () => 403 });
  assert.equal(failed, 1);
  assert.ok(calls.some((c) => c.url === env.RENDER_HEALTH));
});

test("저녁 스캔 요청은 그대로", async () => {
  const { calls } = await run("2026-12-30T18:10:00+09:00", { cron: "10 9 * * MON-FRI" });
  assert.deepEqual(calls, [{ url: "https://api.github.com/repos/a/screener/actions/workflows/scan.yml/dispatches", body: { ref: "main", inputs: { auto: "true" } } }]);
});
