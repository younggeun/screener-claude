// 가격 감시. 지시서 6, 7-3 ~ 7-6
import test from "node:test";
import assert from "node:assert/strict";
import { d1 } from "./d1.js";
import { run, today } from "../src/watcher.js";
import * as flow from "../src/sources/flow.js";
import * as ipo from "../src/sources/ipo.js";
import { groups, putGroups } from "../src/groups.js";
import * as my from "../src/sources/my.js";
import * as pick from "../src/sources/pick.js";

const DAY = "2026-12-28", at = (hm, day = DAY) => Date.parse(`${day}T${hm}:00+09:00`);
const q = (c, more = {}) => ({ day: DAY, open: true, o: c, h: c, l: c, c, prev: c, ...more });
const stock = (name, close, more = {}) => ({ name, tier: "흐름", rank: 1, close, lines: [], ...more });
const doc = (stocks, more = {}) => ({ version: 1, date: "2026-12-24", next_open: DAY, stocks, ...more });
const PICKS = {
  "192820": stock("코스맥스", 344000, { tier: "픽", rank: 1, alert: { price: 361000, dir: "up", label: "피벗" } }),
  "111111": stock("돌파주", 8500, { tier: "픽", rank: 2, alert: { price: 8220, dir: "down", label: "피벗" } }),
  "008930": stock("한미사이언스", 60000, { tier: "픽", rank: 3, alert: { price: 59040, dir: "down", label: "10일선" } }),
};

function setup(file, more = {}) {
  const env = { DB: d1() }, sent = [], s = { env, sent, file, quotes: {}, asked: [], on: true };
  s.parts = { sources: [pick, my, flow], groups: () => groups(env), listening: async () => s.on, send: async (n) => { sent.push(...n); }, file: async () => { if (s.file instanceof Error) throw s.file; return s.file; },
    quote: async (codes, turn, first) => { s.asked.push(codes); s.first = first; return new Map(codes.filter((c) => s.quotes[c]).map((c) => [c, s.quotes[c]])); }, ...more };
  s.go = (hm, day) => run(env, at(hm, day), s.parts);
  s.star = (code, more = {}) => env.DB.raw.prepare("INSERT OR REPLACE INTO stars (code, added, name, px, st, rm, t) VALUES (?, ?, ?, 100, '', ?, ?)").run(code, more.added || "2026-12-24", code, more.rm || null, more.t || 1000);
  s.titles = () => sent.map((n) => n.title);
  return s;
}

test("픽 세 가지: 피벗 넘음, 피벗까지 내려옴, 이평선 닿음", async () => {
  const s = setup(doc(PICKS));
  s.quotes = { "192820": q(350000, { prev: 344000 }), "111111": q(8400, { prev: 8500 }), "008930": q(59500, { prev: 60000 }) };
  await s.go("09:00");
  assert.deepEqual(s.sent, []);
  s.quotes = { "192820": q(361500, { prev: 344000, o: 350000, l: 350000 }), "111111": q(8210, { prev: 8500, o: 8400, h: 8400 }), "008930": q(59040, { prev: 60000, o: 59500, h: 59500 }) };
  await s.go("09:01");
  const by = (w) => s.sent.find((n) => n.title.startsWith(w));
  assert.deepEqual(s.titles().sort(), ["돌파주 피벗 8,220까지 내려옴", "코스맥스 피벗 361,000 넘음", "한미사이언스 10일선 59,040 닿음"]);
  assert.equal(by("코스맥스").body, "지금 361,500 (+5.1%) · 오늘 픽");
  assert.equal(by("돌파주").body, "지금 8,210 (−3.4%) · 오늘 픽");
  assert.equal(by("코스맥스").url, "https://younggeun.github.io/Chart/stock/#192820");
});

test("위로: 바로 아래와 똑같은 가격은 안 울리고, 넘으면 한 번만. 다음 날은 다시", async () => {
  const s = setup(doc({ "192820": PICKS["192820"] })), px = (c) => { s.quotes = { "192820": q(c, { prev: 344000, o: 350000, l: 350000 }) }; };
  for (const [hm, c, n] of [["09:00", 360500, 0], ["09:01", 361000, 0], ["09:02", 361500, 1], ["09:03", 358000, 1], ["10:00", 363000, 1]]) { px(c); await s.go(hm); assert.equal(s.sent.length, n, hm); }
  s.file = doc({ "192820": PICKS["192820"] }, { next_open: "2026-12-29" });
  s.quotes = { "192820": q(362000, { prev: 350000, day: "2026-12-29" }) };
  await s.go("09:00", "2026-12-29");
  assert.equal(s.sent.length, 2);
});

test("아래로: 똑같은 가격이면 닿은 것", async () => {
  const s = setup(doc({ "008930": PICKS["008930"] }));
  s.quotes = { "008930": q(59050, { prev: 60000 }) }; await s.go("09:00"); assert.equal(s.sent.length, 0);
  s.quotes = { "008930": q(59040, { prev: 60000, h: 59050, o: 59050 }) }; await s.go("09:01"); assert.equal(s.sent.length, 1);
});

test("1분 사이에 찍고 돌아온 것도 잡는다", async () => {
  const s = setup(doc({ "192820": PICKS["192820"] }));
  s.quotes = { "192820": q(355000, { prev: 344000 }) }; await s.go("09:00");
  s.quotes = { "192820": q(358000, { prev: 344000, h: 361500, o: 355000 }) }; await s.go("09:01");
  assert.equal(s.sent[0].body, "지금 358,000 (+4.1%) · 오늘 픽");
});

test("전일 종가가 이미 넘었거나 깨져 있으면 안 울린다", async () => {
  const s = setup(doc(PICKS));
  s.quotes = { "192820": q(362000, { prev: 361500 }), "111111": q(8100, { prev: 8200 }), "008930": q(59000, { prev: 59040 }) };
  s.file.stocks["192820"] = { ...PICKS["192820"], close: 361500 };
  await s.go("09:00");
  assert.deepEqual(s.sent, []);
});

test("시가부터 뛰어넘으면 적어 준다", async () => {
  const s = setup(doc(PICKS));
  s.quotes = { "192820": q(362000, { prev: 344000 }), "008930": q(58000, { prev: 60000 }) };
  await s.go("09:00");
  assert.deepEqual(s.sent.map((n) => n.title.slice(0, 3) + n.body.split(" · ")[0]).sort(), ["코스맥시가부터 위", "한미사시가부터 아래"]);
});

test("MY 다섯 갈래: 뚫을 자리, 지지, 오늘 돌파한 자리, 흐름이 없으면 일봉 저항1·지지1, 가격 없음", async () => {
  const line = (tf, kind, price) => ({ tf, kind, price });
  const s = setup(doc({
    "000001": stock("가", 8000, { flow: { state: "지지 중", top: 8220, sup: 6500 } }),
    "000002": stock("나", 8000, { flow: { state: "지지 중", top: 9000, sup: 7900 } }),
    "000003": stock("다", 8000, { flow: { state: "오늘 돌파", top: 7800 } }),
    "000004": stock("라", 8000, { tier: "다음 순위", lines: [line("W", "resistance", 8050), line("D", "resistance", 8100), line("D", "resistance", 8300), line("D", "support", 7000)] }),
    "000005": stock("흐름만", 8000, { flow: { state: "지지 중", top: 8010, sup: 7990 } }),
    "000006": stock("선 없음", 8000),
  }));
  for (const c of ["000001", "000002", "000003", "000004", "000006", "000007"]) s.star(c);
  s.quotes = { "000001": q(8300, { prev: 8000, o: 8000, l: 8000 }), "000002": q(7850, { prev: 8000, o: 8000, h: 8000 }), "000003": q(7800, { prev: 8000, o: 8000, h: 8000 }), "000005": q(9999, { prev: 8000 }) };
  await s.go("09:00");
  s.quotes = { ...s.quotes, "000004": q(8110, { prev: 8000, o: 8000, l: 8000 }) };
  await s.go("09:01");
  assert.deepEqual(s.titles().sort(), ["가 뚫을 자리 8,220 넘음", "나 지지 7,900 닿음", "다 돌파 자리로 돌아옴 (7,800)", "라 저항 8,100 넘음"].sort());
  assert.ok(s.sent.every((n) => n.body.endsWith(" · MY")));
  assert.ok(!s.asked.flat().includes("000005"));
  assert.deepEqual((await today(s.env)).more.none.sort(), ["000006", "000007"]);
});

test("픽이면서 MY: 다른 가격은 둘 다, 같은 가격은 한 번", async () => {
  const s = setup(doc({ "192820": { ...PICKS["192820"], flow: { state: "지지 중", top: 361000, sup: 330000 } } }));
  s.star("192820");
  s.quotes = { "192820": q(362000, { prev: 344000, o: 344000, l: 329000 }) };
  await s.go("09:00");
  assert.deepEqual(s.titles().sort(), ["코스맥스 지지 330,000 닿음", "코스맥스 피벗 361,000 넘음"]);
  assert.ok(s.sent.find((n) => n.title.includes("피벗")).body.endsWith("오늘 픽"));
});

test("장중에 담으면 그때부터 보고, 이미 지나간 자리는 안 울린다. 빼면 안 본다", async () => {
  const f = { flow: { state: "지지 중", top: 8220, sup: 7500 } }, s = setup(doc({ "000001": stock("가", 8000, f), "000002": stock("나", 8000, f) }));
  s.star("000002");
  s.quotes = { "000001": q(8300, { prev: 8000, o: 8000, l: 8000 }), "000002": q(8000) };
  await s.go("09:00");
  s.star("000001", { t: 2000 });
  await s.go("11:00");
  assert.deepEqual(s.sent, []);
  assert.deepEqual((await today(s.env)).sent.map((x) => [x.code, x.price, x.rang]), [["000001", 8220, false]]);
  s.quotes["000001"] = q(7490, { prev: 8000, o: 8000, h: 8300 });
  await s.go("11:01");
  assert.deepEqual(s.titles(), ["가 지지 7,500 닿음"]);
  s.star("000002", { t: 3000, rm: "2026-12-24" });
  s.quotes["000002"] = q(8300, { prev: 8000 });
  await s.go("11:02");
  assert.equal(s.sent.length, 1);
  assert.deepEqual([...new Set((await today(s.env)).watch.map((w) => w.code))], ["000001"]);
});

test("장중에 담은 종목의 현재가를 그 1분에 못 받아도, 지나간 자리로 나중에 울리지 않는다", async () => {
  const s = setup(doc({ "000001": stock("가", 8000, { flow: { state: "지지 중", top: 8220 } }), "192820": PICKS["192820"] }));
  s.quotes = { "192820": q(344000) }; await s.go("09:00");
  s.star("000001"); await s.go("11:00");
  s.quotes["000001"] = q(8300, { prev: 8000 }); await s.go("11:01"); await s.go("11:02");
  assert.deepEqual(s.sent, []);
});

test("실행 둘이 겹쳐도 한 번", async () => {
  const s = setup(doc(PICKS));
  s.quotes = { "192820": q(362000, { prev: 344000 }) };
  await s.go("09:00"); s.env.DB.raw.exec("DELETE FROM sent"); s.sent.length = 0;
  await Promise.all([s.go("09:01"), s.go("09:01")]);
  assert.equal(s.sent.length, 1);
});

const many = (n, from = 0) => Object.fromEntries(Array.from({ length: n }, (_, i) => [String(200000 + from + i), stock("종목" + (from + i), 1000, { tier: "픽", rank: from + i, alert: { price: 1100, dir: "up", label: "피벗" } })]));

test("같은 1분에 셋까지는 따로, 넷부터 하나로", async () => {
  for (const [n, want] of [[3, 3], [4, 1]]) {
    const s = setup(doc(many(n)));
    s.quotes = Object.fromEntries(Object.keys(s.file.stocks).map((c) => [c, q(1110, { prev: 1000 })]));
    await s.go("09:00");
    assert.equal(s.sent.length, want);
    if (n === 4) { assert.equal(s.sent[0].title, "4종목이 자리에 닿음"); assert.ok(s.sent[0].body.startsWith("종목0 피벗 1,100 넘음\n")); }
  }
});

test("하루 20개까지, 그 뒤에는 한 번 말하고 적기만", async () => {
  const s = setup(doc(many(25))), codes = Object.keys(s.file.stocks);
  for (let i = 0; i < 25; i++) {
    s.quotes = Object.fromEntries(codes.map((c, k) => [c, q(k <= i ? 1110 : 1000, { prev: 1000 })]));
    await s.go(`10:${String(i).padStart(2, "0")}`);
    if (i === 0) { s.env.DB.raw.exec("UPDATE watch SET fresh = 0; DELETE FROM sent"); s.sent.length = 0; }
  }
  assert.equal(s.sent.filter((n) => n.title.includes("넘음")).length, 20);
  assert.equal(s.sent.length, 21);
  assert.equal(s.sent[20].title, "바로 울리는 알림 20개를 다 썼어요");
  assert.equal((await today(s.env)).sent.filter((x) => x.code !== "-").length, 25);
});

test("160종목까지만 보고, 넘친 종목을 알려 준다. 픽이 먼저, MY 는 최근에 담은 것부터", async () => {
  const f = { flow: { state: "지지 중", top: 1200 } }, mine = Object.fromEntries(Array.from({ length: 161 }, (_, i) => [String(300000 + i), stock("내" + i, 1000, f)]));
  const s = setup(doc({ ...mine, "192820": PICKS["192820"] }));
  Object.keys(mine).forEach((c, i) => s.star(c, { t: 1000 + i }));
  await s.go("09:00");
  const t = await today(s.env);
  assert.equal(new Set(t.watch.map((w) => w.code)).size, 160);
  assert.ok(t.watch.some((w) => w.code === "192820"));
  assert.deepEqual(t.more.over.sort(), ["300000", "300001"]);
});

test("종가가 5% 넘게 다르면 그 종목은 뺀다", async () => {
  const s = setup(doc({ "192820": PICKS["192820"], "008930": PICKS["008930"] }));
  s.quotes = { "192820": q(362000, { prev: 344000 }), "008930": q(59000, { prev: 63100 }) };
  await s.go("09:00");
  assert.deepEqual(s.titles(), ["코스맥스 피벗 361,000 넘음"]);
});

test("어제 스캔이 없으면: 장이 열린 날만 한 번 말하고 쉰다. 파일이 제대로 오면 본다", async () => {
  const s = setup(doc(PICKS, { next_open: "2026-12-24" }));
  s.quotes = { "005930": q(100, { open: false }), "192820": q(362000, { prev: 344000 }) };
  await s.go("09:00"); assert.deepEqual(s.sent, []);
  s.quotes["005930"] = q(100, { day: "2026-12-24" }); await s.go("09:01"); assert.deepEqual(s.sent, []);
  s.quotes["005930"] = q(100); await s.go("09:02"); await s.go("09:03"); await s.go("09:20");
  assert.deepEqual(s.titles(), ["어제 스캔이 없어 알림을 쉬어요"]);
  s.quotes["111111"] = q(8400, { prev: 8500 }); s.file = doc(PICKS); await s.go("09:31");
  s.quotes["111111"] = q(8200, { prev: 8500 }); await s.go("09:32");
  assert.ok(s.titles().includes("돌파주 피벗 8,220까지 내려옴"));
});

test("알림 칸이 없는 옛 파일이면 조용히 쉰다", async () => {
  const s = setup(doc(PICKS, { next_open: undefined }));
  s.quotes = { "005930": q(100), "192820": q(362000, { prev: 344000 }) };
  for (const hm of ["09:00", "09:30"]) await s.go(hm);
  assert.deepEqual(s.sent, []);
});

test("가격 파일을 못 받으면 10분 뒤 한 번 말하고, 보던 중이면 하던 대로 본다", async () => {
  const s = setup(new Error("x"));
  s.quotes = { "005930": q(100), "192820": q(350000, { prev: 344000 }) };
  for (const hm of ["09:00", "09:05", "09:10", "09:11", "09:12"]) await s.go(hm);
  assert.deepEqual(s.titles(), ["가격 파일을 못 받아 알림을 쉬어요"]);
  const k = setup(doc(PICKS)); k.quotes = s.quotes; await k.go("09:00");
  k.file = new Error("x"); k.star("000001"); k.quotes["192820"] = q(362000, { prev: 344000 }); await k.go("09:30");
  assert.deepEqual(k.titles(), ["코스맥스 피벗 361,000 넘음"]);
});

test("현재가를 10분 넘게 못 받으면 한 번 말하고, 돌아오면 그사이 닿은 것까지 본다", async () => {
  const s = setup(doc(PICKS));
  s.quotes = { "192820": q(350000, { prev: 344000 }) }; await s.go("10:00");
  s.quotes = {}; for (let m = 1; m <= 15; m++) await s.go(`10:${String(m).padStart(2, "0")}`);
  assert.deepEqual(s.titles(), ["현재가를 10분 넘게 못 받고 있어요"]);
  s.quotes = { "192820": q(359000, { prev: 344000, h: 362000 }) };
  const t = setup(doc(PICKS)); t.quotes = { "192820": q(350000, { prev: 344000 }) }; await t.go("09:00"); t.quotes = s.quotes; await t.go("09:20");
  assert.deepEqual(t.titles(), ["코스맥스 피벗 361,000 넘음"]);
});

test("장 밖, 주말, 장이 안 열린 날, 어제 시세에는 안 울린다", async () => {
  const s = setup(doc(PICKS)), hit = q(362000, { prev: 344000 });
  s.quotes = { "192820": hit };
  for (const hm of ["08:59", "15:31"]) assert.equal(await s.go(hm), "쉼");
  s.file = doc(PICKS, { next_open: "2026-12-26" }); assert.equal(await s.go("10:00", "2026-12-26"), "쉼");
  s.file = doc(PICKS);
  s.quotes = { "192820": { ...hit, open: false } }; await s.go("09:00");
  s.quotes = { "192820": { ...hit, day: "2026-12-24" } }; await s.go("09:01");
  assert.deepEqual(s.sent, []);
  s.quotes = { "192820": hit }; await s.go("15:30");
  assert.equal(s.sent.length, 1);
});

test("긴 연휴 뒤 첫날", async () => {
  const D = "2027-01-04", s = setup(doc({ "192820": PICKS["192820"] }, { date: "2026-12-30", next_open: D }));
  s.quotes = { "192820": q(362000, { prev: 344000, day: D }) };
  await s.go("09:00", D);
  assert.equal(s.sent.length, 1);
});

test("알림을 켠 기기가 없으면 아무것도 묻지 않고, 장중에 켜면 지나간 자리는 안 울린다", async () => {
  const s = setup(doc(PICKS)); s.on = false; s.quotes = { "192820": q(362000, { prev: 344000 }) };
  await s.go("09:00"); assert.deepEqual(s.asked, []);
  s.on = true; await s.go("13:00"); await s.go("13:01");
  assert.deepEqual(s.sent, []);
});

test("지어낸 출처와 보내기를 끼워도 watcher 는 그대로 돈다", async () => {
  const out = [], s = setup(doc({}), { sources: [{ name: "직접", rows: () => ({ rows: [{ code: "AAPL", name: "애플", close: 100, price: 110, dir: "up", say: "내 가격 110 넘음" }, { code: "BAD", name: "x", close: 1, price: 1.5, dir: "up", say: "x" }] }) }], send: async (n) => out.push(...n) });
  s.quotes = { AAPL: q(111, { prev: 100 }) };
  await s.go("09:00");
  assert.deepEqual(out.map((n) => n.title), ["애플 내 가격 110 넘음"]);
});

test("알림 글에 매수·매도가 없다", async () => {
  const { readFileSync, readdirSync } = await import("node:fs"), dir = new URL("../src/", import.meta.url);
  for (const f of readdirSync(dir, { recursive: true }).filter((f) => f.endsWith(".js"))) assert.ok(!/매수|매도/.test(readFileSync(new URL(f, dir), "utf8")), f);
});

// ---- 묶음 켜고 끄기, 흐름은 모아서 ----
const FLOW = (st, more = {}) => stock(st, 8000, { flow: { state: st, top: 8220, sup: 7500, ...more } });
const FIVE = { "000011": stock("돌파", 8000, { flow: { state: "오늘 돌파", top: 7800 } }), "000012": FLOW("뚫기 직전"), "000013": FLOW("지지 중"), "000014": FLOW("뚫었다 밀림"), "000015": FLOW("강한 종목") };
const watched = async (s) => [...new Set((await today(s.env)).watch.map((w) => w.code))].sort();

test("처음에는 픽과 MY 만. 묶음을 켜고 끄면 그 묶음만 더해지고 빠진다", async () => {
  const s = setup(doc({ ...FIVE, "192820": PICKS["192820"] })); s.star("000015");
  await s.go("09:00"); assert.deepEqual(await watched(s), ["000015", "192820"]);
  await putGroups(s.env, { break: true, hold: true }); await s.go("09:01"); assert.deepEqual(await watched(s), ["000011", "000013", "000015", "192820"]);
  await putGroups(s.env, { pick: false, my: false, hold: false }); await s.go("09:02"); assert.deepEqual(await watched(s), ["000011"]);
  await putGroups(s.env, { break: false }); assert.equal(await s.go("09:03"), "볼 가격 없음");
  await assert.rejects(putGroups(s.env, { all: true })); await assert.rejects(putGroups(s.env, { pick: 1 })); await assert.rejects(putGroups(s.env, {}));
});

test("묶음은 새 스캔을 저절로 따라간다", async () => {
  const s = setup(doc({ "000013": FLOW("지지 중"), "000014": FLOW("뚫었다 밀림") })); await putGroups(s.env, { hold: true });
  await s.go("09:00"); assert.deepEqual(await watched(s), ["000013"]);
  s.file = doc({ "000013": FLOW("뚫었다 밀림"), "000014": FLOW("지지 중") }, { next_open: "2026-12-29" });
  await s.go("09:00", "2026-12-29"); assert.deepEqual(await watched(s), ["000014"]);
});

test("흐름은 처음 닿으면 바로, 그 뒤로는 30분씩 모아서, 장 끝에 남은 것까지", async () => {
  const s = setup(doc(many(0))); s.file.stocks = Object.fromEntries(Array.from({ length: 6 }, (_, i) => ["00002" + i, stock("흐" + i, 8000, { flow: { state: "지지 중", top: 8220 } })]));
  await putGroups(s.env, { hold: true });
  const up = (n) => { s.quotes = Object.fromEntries(Object.keys(s.file.stocks).map((c, i) => [c, q(i < n ? 8300 : 8000, { prev: 8000, o: 8000, l: 8000 })])); };
  up(0); await s.go("09:00"); up(1); await s.go("09:01");
  assert.deepEqual([s.titles(), s.sent[0].body], [["흐0 뚫을 자리 8,220 넘음"], "지금 8,300 (+3.8%) · 흐름"]);
  up(2); await s.go("09:02"); up(4); await s.go("09:20"); await s.go("09:30"); assert.equal(s.sent.length, 1);
  assert.equal((await today(s.env)).sent.filter((x) => x.wait).length, 3);
  await s.go("09:31"); assert.equal(s.sent.length, 2); assert.equal(s.sent[1].title, "흐름 3종목이 자리에 닿음");
  await s.go("10:30"); assert.equal(s.sent.length, 2);
  up(5); await s.go("15:20"); up(6); await s.go("15:21"); assert.equal(s.sent.length, 3); await s.go("15:29"); assert.equal(s.titles()[3], "흐5 뚫을 자리 8,220 넘음");
});

test("흐름이 아무리 많이 울려도 픽과 MY 의 하루 20번은 그대로다", async () => {
  const s = setup(doc({ ...many(9), ...Object.fromEntries(Array.from({ length: 60 }, (_, i) => [String(400000 + i), stock("흐" + i, 8000, { flow: { state: "지지 중", top: 8220 } })])) }));
  await putGroups(s.env, { hold: true });
  const flows = Object.keys(s.file.stocks).filter((c) => c[0] === "4");
  for (let i = 0; i < 60; i++) { s.quotes = Object.fromEntries(flows.map((c, k) => [c, q(k <= i ? 8300 : 8000, { prev: 8000 })])); await s.go(`${9 + Math.floor((i * 6) / 60)}:${String((i * 6) % 60).padStart(2, "0")}`.padStart(5, "0")); }
  assert.ok(s.sent.length <= 14, String(s.sent.length)); const n = s.sent.length;
  for (let k = 1; k <= 9; k++) { s.quotes = Object.fromEntries(Object.keys(many(9)).map((c, i) => [c, q(i < k ? 1110 : 1000, { prev: 1000 })])); await s.go(`15:0${k}`); }
  assert.equal(s.sent.slice(n).filter((x) => x.body.endsWith("오늘 픽")).length, 9);
});

test("모으는 사이에 끄면 안 울리고, 실행이 겹쳐도 한 번만 보낸다", async () => {
  const f = (n) => stock(n, 8000, { flow: { state: "지지 중", top: 8220 } }), hit = q(8300, { prev: 8000, o: 8000, l: 8000 });
  const s = setup(doc({ "000021": f("가"), "000022": f("나") })); await putGroups(s.env, { hold: true });
  s.quotes = { "000021": hit, "000022": q(8000) }; await s.go("09:00"); s.quotes["000022"] = hit; await s.go("09:05");
  await putGroups(s.env, { hold: false, break: true }); s.file.stocks["000011"] = FIVE["000011"]; s.quotes["000011"] = q(8000); await s.go("09:06"); await s.go("09:40");
  assert.equal(s.sent.length, 1);
  const t = setup(doc({ "000021": f("가"), "000022": f("나") })); await putGroups(t.env, { hold: true });
  t.quotes = { "000021": q(8000), "000022": q(8000) }; await t.go("09:00"); t.quotes = { "000021": hit, "000022": hit };
  await Promise.all([t.go("09:01"), t.go("09:01")]); assert.deepEqual(t.titles(), ["흐름 2종목이 자리에 닿음"]);
});

test("MY 에 담은 흐름 종목은 모으지 않고 바로. 시세는 픽과 MY 를 앞에 둔다", async () => {
  const s = setup(doc({ "000013": FLOW("지지 중"), "000012": FLOW("뚫기 직전"), "192820": PICKS["192820"] })); await putGroups(s.env, { hold: true, near: true }); s.star("000013");
  s.quotes = { "000013": q(8000) }; await s.go("09:00");
  assert.deepEqual([s.first, s.asked[0].slice(0, 2).sort(), s.asked[0].length], [2, ["000013", "192820"], 3]);
  s.quotes = { "000013": q(8300, { prev: 8000, o: 8000, l: 8000 }) }; await s.go("09:01"); assert.ok(s.sent[0].body.endsWith(" · MY"));
  assert.deepEqual([(await today(s.env)).got, (await today(s.env)).asked], [1, 3]);
});

test("흐름으로 보던 종목을 장중에 MY 에 담으면 그때부터는 바로 울린다", async () => {
  const f = (n) => stock(n, 8000, { flow: { state: "지지 중", top: 8220 } }), hit = q(8300, { prev: 8000, o: 8000, l: 8000 });
  const s = setup(doc({ "000021": f("가"), "000022": f("나") })); await putGroups(s.env, { hold: true });
  s.quotes = { "000021": hit, "000022": q(8000) }; await s.go("09:00"); s.star("000022"); await s.go("09:10");
  s.quotes["000022"] = hit; await s.go("09:11");
  assert.deepEqual(s.sent.map((n) => n.body.split(" · ").at(-1)), ["흐름", "MY"]);
});

test("신규상장: 켰을 때만, 첫날 고가 밑에 있고 하루에 닿을 수 있는 종목만, 넘으면 바로", async () => {
  const s = setup(doc({})), r = (code, h1, close, days = 10) => ({ code, name: "새" + code, h1, close, days });
  let bad = false; const asked = [];
  s.parts.sources = [pick, my, ipo, flow];
  s.parts.page = async (p) => { asked.push(p); if (bad) throw new Error("x"); return { rows: [r("000001", 10000, 9000), r("000002", 10000, 7000), r("000003", 10000, 10500), r("000004", 10000, 9000, 60), r("000005", 10000, 10000)] }; };
  s.quotes = { "000001": q(9500, { prev: 9000 }), "000005": q(10000) };
  await s.go("09:00"); assert.deepEqual(asked, []);                                // 처음에는 꺼짐
  await putGroups(s.env, { ipo: true }); await s.go("09:01");
  assert.deepEqual(asked, ["ipo/2026-12-24.json"]);
  assert.deepEqual((await today(s.env)).watch.map((w) => [w.code, w.say]), [["000001", "첫날 고가 10,000 넘음"], ["000005", "첫날 고가 10,000 넘음"]]);
  bad = true; s.star("777777"); await s.go("09:02");                                // 다시 맞추다 못 받아도 보던 것은 그대로
  assert.equal((await today(s.env)).watch.length, 2);
  s.quotes["000001"] = q(10100, { prev: 9000, o: 9500, l: 9500 }); await s.go("09:03"); await s.go("09:04");
  assert.deepEqual(s.sent.map((n) => [n.title, n.body]), [["새000001 첫날 고가 10,000 넘음", "지금 10,100 (+12.2%) · 신규상장 참고"]]);
});

test("신규상장 파일을 아침에 못 받아도 다른 알림은 온다", async () => {
  const s = setup(doc(PICKS)); s.parts.sources = [pick, my, ipo, flow]; s.parts.page = async () => { throw new Error("x"); };
  await putGroups(s.env, { ipo: true });
  s.quotes = { "192820": q(361500, { prev: 344000, o: 350000, l: 350000 }) }; await s.go("09:00");
  assert.deepEqual(s.titles(), ["코스맥스 피벗 361,000 넘음"]);
});
