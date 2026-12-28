// 네이버 답 읽기. 모양은 Chart 저장소 worker/quote.js 와 그 시험에서 본 것
import test from "node:test";
import assert from "node:assert/strict";
import { parse, quote } from "../src/quotes/naver.js";

const raw = (code, more = {}) => ({ itemCode: code, closePrice: "185,400", openPrice: "180,600", highPrice: "185,700", lowPrice: "179,900", compareToPreviousClosePrice: "5,400", fluctuationsRatio: "3.00", localTradedAt: "2026-12-28T09:30:35.8+09:00", marketStatus: "OPEN", ...more });
const answer = (list) => new Response(JSON.stringify({ datas: list }));

test("현재가와 전일 종가", () => {
  assert.deepEqual(parse(raw("005930")), { day: "2026-12-28", open: true, o: 180600, h: 185700, l: 179900, c: 185400, prev: 180000 });
  assert.equal(parse(raw("005930", { marketStatus: "CLOSE" })).open, false);
});

test("내린 날: 내린 폭에 부호가 있든 없든 전일 종가가 맞다", () => {
  const down = { closePrice: "97,000", openPrice: "99,000", highPrice: "99,500", lowPrice: "96,000", fluctuationsRatio: "-3.00" };
  for (const v of ["-3,000", "3,000", undefined]) assert.equal(parse(raw("x", { ...down, compareToPreviousClosePrice: v })).prev, 100000);
  assert.equal(parse(raw("x", { ...down, closePrice: "99,000", compareToPreviousClosePrice: "0", fluctuationsRatio: "0.00" })).prev, 99000);
});

test("앞뒤가 안 맞거나 빠진 답은 버린다", () => {
  for (const bad of [{ closePrice: "" }, { openPrice: "0" }, { highPrice: "100" }, { fluctuationsRatio: undefined }, { fluctuationsRatio: "9.00" }, { localTradedAt: null }]) assert.equal(parse(raw("x", bad)), null, JSON.stringify(bad));
});

test("한 번에 받고, 빠진 종목만 하나씩", async () => {
  const urls = [], codes = Array.from({ length: 25 }, (_, i) => String(100000 + i));
  const got = await quote(codes, 0, 25, async (u) => { urls.push(u); const list = u.split("/").at(-1).split(","); return answer(list.filter((c) => c !== "100003" || list.length === 1).map((c) => raw(c))); });
  assert.equal(got.size, 25);
  assert.equal(urls.length, 3);
});

test("한 번에 받기가 안 되는 서버면 하나씩, 1분에 10개까지 돌아가며", async () => {
  const codes = Array.from({ length: 30 }, (_, i) => String(100000 + i)), seen = new Set();
  let n = 0;
  const one = async (u) => { n++; const list = u.split("/").at(-1).split(","); return list.length > 1 ? new Response("", { status: 400 }) : answer(list.map((c) => raw(c))); };
  for (let m = 540; m < 545; m++) for (const c of (await quote(codes, m, 30, one)).keys()) seen.add(c);
  assert.equal(seen.size, 30);
  assert.ok(n <= 5 * 12);
});

test("하나씩 받을 때 급한 종목이 먼저 돌고, 나머지도 언젠가 온다", async () => {
  const codes = Array.from({ length: 160 }, (_, i) => String(100000 + i)), at = new Map();
  const one = async (u) => { const list = u.split("/").at(-1).split(","); return list.length > 1 ? new Response("", { status: 400 }) : answer(list.map((c) => raw(c))); };
  for (let m = 0; m < 45; m++) for (const c of (await quote(codes, m, 12, one)).keys()) if (!at.has(c)) at.set(c, m);
  assert.ok(codes.slice(0, 12).every((c) => at.get(c) < 2)); assert.equal(at.size, 160);
});

test("서버가 죽거나 묻지 않은 종목을 주면 빈 채로", async () => {
  assert.equal((await quote(["005930", "000660"], 0, 2, async () => { throw new Error("x"); })).size, 0);
  assert.equal((await quote(["005930"], 0, 1, async () => answer([raw("999999")]))).size, 0);
  assert.equal((await quote(["005930"], 0, 1, async () => new Response("<html>"))).size, 0);
});
