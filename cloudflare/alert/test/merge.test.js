// MY 합치는 규칙 (docs/my-sync.js 의 순수 함수). 지시서 7-1
import test from "node:test";
import assert from "node:assert/strict";
import MySync from "../../../docs/my-sync.js";

const { merge, view, add, remove } = MySync;
const DAY = 86400000, T = Date.parse("2026-12-28T10:00:00+09:00");
const row = (code, added, t, more = {}) => ({ code, name: "종목" + code, added, px: 1000, st: "P", t, ...more });
const codes = (rows) => view(rows).live.map((w) => w.code + "@" + w.added);

test("같은 종목·같은 담은 날은 늦게 바꾼 쪽이 이긴다 (순서와 무관)", () => {
  const a = row("000001", "2026-12-24", 10), b = { ...a, t: 20, rm: "2026-12-28" };
  assert.deepEqual(merge([a], [b]), [b]);
  assert.deepEqual(merge([b], [a]), [b]);
});

test("때가 똑같으면 뺀 쪽이 이긴다", () => {
  const a = row("000001", "2026-12-24", 10), b = { ...a, rm: "2026-12-28" };
  assert.ok(merge([a], [b])[0].rm);
  assert.ok(merge([b], [a])[0].rm);
});

test("뺀 종목은 다른 기기의 옛 줄 때문에 되살아나지 않는다", () => {
  const phone = [row("000001", "2026-12-24", T)], pc = remove(phone, "000001", "2026-12-28", T + 3 * DAY);
  assert.deepEqual(codes(merge(pc, phone)), []);
  assert.deepEqual(codes(merge(phone, pc)), []);
});

test("t 가 없던 옛 줄은 담은 날 0시로 본다", () => {
  const old = { code: "000001", name: "가", added: "2026-12-24", px: 1000, st: "P" };
  const rm = row("000001", "2026-12-24", T, { rm: "2026-12-28" });
  assert.deepEqual(codes(merge([rm], [old])), []);
  assert.equal(merge([], [old])[0].t, Date.parse("2026-12-24T00:00:00+09:00"));
});

test("뺐다가 다른 날 다시 담으면 새 줄이고, 앞 기록도 남는다", () => {
  let r = add([], row("000001", "2026-12-21"), T - 7 * DAY);
  r = remove(r, "000001", "2026-12-23", T - 5 * DAY);
  r = add(r, row("000001", "2026-12-28"), T);
  assert.equal(r.length, 2);
  assert.deepEqual(codes(r), ["000001@2026-12-28"]);
  assert.equal(r.find((w) => w.added === "2026-12-21").rm, "2026-12-23");
});

test("뺐다가 같은 스캔 날짜로 다시 담으면 그 줄이 살아난다", () => {
  let r = add([], row("000001", "2026-12-28"), T);
  r = remove(r, "000001", "2026-12-28", T + 1000);
  r = add(r, row("000001", "2026-12-28"), T + 2000);
  assert.equal(r.length, 1);
  assert.deepEqual(codes(r), ["000001@2026-12-28"]);
});

test("담은 날 바로 빼면 rm = added (기록 비교에서 뺌), 나중에 빼면 그날", () => {
  const r = add([], row("000001", "2026-12-24"), T);
  assert.equal(remove(r, "000001", "2026-12-28", T + 3600e3)[0].rm, "2026-12-24");
  assert.equal(remove(r, "000001", "2026-12-29", T + 2 * DAY)[0].rm, "2026-12-29");
});

test("두 기기가 다른 날 담았으면 먼저 담은 줄만 보이고, 빼면 둘 다 빠진다", () => {
  const r = merge([row("000001", "2026-12-28", T)], [row("000001", "2026-12-24", T - 4 * DAY)]);
  assert.deepEqual(codes(r), ["000001@2026-12-24"]);
  assert.deepEqual(codes(remove(r, "000001", "2026-12-29", T + DAY)), []);
});

test("한쪽이 모르는 줄이 있어도, 마지막으로 한 일이 빼기면 안 보인다", () => {
  const phone = remove([row("000001", "2026-12-21", T - 7 * DAY)], "000001", "2026-12-29", T + DAY);
  const pc = [row("000001", "2026-12-28", T)];           // 폰은 이 줄을 모른 채 뺐다
  assert.deepEqual(codes(merge(phone, pc)), []);
  assert.deepEqual(codes(merge(pc, phone)), []);
});

test("다른 기기에서 잘못 눌러 담았다 뺀 것은 원래 담은 줄을 건드리지 않는다", () => {
  const pc = remove(add([], row("000001", "2026-12-28"), T), "000001", "2026-12-28", T + 1000);
  assert.deepEqual(codes(merge([row("000001", "2026-12-21", T - 7 * DAY)], pc)), ["000001@2026-12-21"]);
});

test("기기 시계가 늦어도 빼기·담기가 앞 기록을 이긴다", () => {
  const r = [row("000001", "2026-12-24", T)], off = remove(r, "000001", "2026-12-28", T - 9e6);
  assert.deepEqual(codes(merge(r, off)), []);
  assert.deepEqual(codes(merge(off, add(off, row("000001", "2026-12-28"), T - 8e6))), ["000001@2026-12-28"]);
});

test("세 기기를 어떤 순서로 합쳐도 결과가 같다", () => {
  const a = [row("000001", "2026-12-21", 5), row("000002", "2026-12-24", 9)];
  const b = [row("000001", "2026-12-21", 8, { rm: "2026-12-24" }), row("000001", "2026-12-28", 12)];
  const c = [row("000002", "2026-12-23", 3), row("000001", "2026-12-28", 12, { rm: "2026-12-28" })];
  const s = (r) => JSON.stringify([...r].sort((x, y) => (x.code + x.added < y.code + y.added ? -1 : 1)));
  const all = [[a, b, c], [a, c, b], [b, a, c], [b, c, a], [c, a, b], [c, b, a]].map((o) => s(o.reduce(merge, [])));
  assert.equal(new Set(all).size, 1);
});
