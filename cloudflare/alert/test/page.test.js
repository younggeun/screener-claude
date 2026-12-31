// 화면(docs/index.html)의 MY 부분만 떼어, 가짜 문서 위에서 돌려 본다. 화면과 my-sync.js 가 맞물리는지 확인.
import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import { readFileSync } from "node:fs";

const html = readFileSync(new URL("../../../docs/index.html", import.meta.url), "utf8");
const sync = readFileSync(new URL("../../../docs/my-sync.js", import.meta.url), "utf8");
const push = readFileSync(new URL("../../../docs/my-push.js", import.meta.url), "utf8");
const part = html.slice(html.indexOf("const MYNAME="), html.indexOf("function snapNeed()"));

function page({ store = {}, fetch = async () => { throw new TypeError("offline"); }, ua = "iPhone Safari", blocked = false, origin = "https://screener-claude.pages.dev", push: perm } = {}) {
  const m = new Map(Object.entries(store)), on = {}, stars = [];
  const localStorage = blocked ? new Proxy({}, { get() { throw new Error("SecurityError"); } })
    : { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k) };
  const ctx = vm.createContext({
    location: { origin }, localStorage, fetch, setTimeout: () => 1, clearTimeout() {}, Date, confirm: () => true, console,
    navigator: { userAgent: ua, maxTouchPoints: 5, ...(perm ? { serviceWorker: {} } : {}) }, ...(perm ? { PushManager() {}, Notification: { permission: perm } } : {}), btoa, atob, matchMedia: () => ({ matches: false }), addEventListener: (k, f) => { on[k] = f; },
    document: { visibilityState: "visible", addEventListener: (k, f) => { on[k] = f; }, querySelectorAll: () => stars },
  });
  vm.runInContext(`var R={date:'2026-12-28'},tab='picks',DATES=['2026-12-28'],$=()=>null,render=()=>{};
    var esc=s=>String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])),md=d=>d,f=n=>Number(n).toLocaleString('ko-KR');`, ctx);
  vm.runInContext(sync, ctx); vm.runInContext("var window=globalThis;" + push, ctx);
  vm.runInContext(part + ";Object.assign(globalThis,{toggleStar,myBox,MYC,MYNAME,wl:()=>WL,devs:v=>{myDev=v},watch:v=>{myW=v},waPaint,waSet,grp:()=>myW.groups})", ctx);
  return { ctx, m, on, stars };
}
const button = (code) => ({ dataset: { star: code, nm: "종목" + code, px: "1200", st: "P" } });

test("☆ 를 누르면 예전과 같은 칸에 때(t)만 더해 저장하고, 다시 누르면 뺀 기록이 남는다", () => {
  const p = page();
  p.ctx.toggleStar(button("005930"));
  const w = JSON.parse(p.m.get("mywl"))[0];
  assert.deepEqual(Object.keys(w).sort(), ["added", "code", "name", "px", "st", "t"]);
  assert.deepEqual([w.code, w.added, w.px, w.st], ["005930", "2026-12-28", 1200, "P"]);
  p.ctx.toggleStar(button("005930"));
  assert.deepEqual(JSON.parse(p.m.get("mywl")), []);
  assert.equal(JSON.parse(p.m.get("myold"))[0].rm, "2026-12-28");
});

test("예전에 저장한 MY 가 그대로 보인다", () => {
  const old = [{ code: "005930", name: "삼성전자", added: "2026-12-21", px: 1, st: "" }, { code: "000660", name: "하이닉스", added: "2026-12-24", px: 2, st: "W" }];
  assert.deepEqual(Array.from(page({ store: { mywl: JSON.stringify(old) } }).ctx.wl(), (w) => w.name), ["삼성전자", "하이닉스"]);
});

test("저장 공간이 막혀 있어도 화면이 멈추지 않는다", () => {
  const p = page({ blocked: true });
  p.ctx.toggleStar(button("005930"));
  assert.equal(p.ctx.wl().length, 1);
  assert.match(p.ctx.myBox(), /기기 연동/);
});

test("연동 전에는 열쇠 칸, 연동 뒤에는 기기 목록과 끊기", () => {
  assert.match(page().ctx.myBox(), /<form.*type="password"/s);
  const p = page({ store: { mylink: '{"id":"a1","key":"k"}' } });
  p.ctx.devs([{ id: "a1", name: "<i>폰", me: true, seen: Date.now() }, { id: "b2", name: "PC 크롬", me: false, seen: Date.now() }]);
  const h = p.ctx.myBox();
  assert.ok(!h.includes("<form") && !h.includes("<i>폰"));
  assert.equal(h.match(/data-cut=/g).length, 2);
});

test("연동한 아이폰 사파리에는 홈 화면에 추가하라고, 켤 수 있는 앱에는 켜기 버튼을 보여 준다", () => {
  const store = { mylink: '{"id":"a1","key":"k"}' };
  const h = page({ store }).ctx.myBox();
  assert.match(h, /홈 화면에 추가/);
  assert.ok(!h.includes('id="puon"'));
  assert.ok(!page().ctx.myBox().includes("폰 알림"));
  const p = page({ store: { ...store, mypush: "1" }, push: "granted" }).ctx;
  assert.match(p.myBox(), /id="putest"/);
  assert.match(page({ store, push: "default" }).ctx.myBox(), /id="puon"/);
});

test("가격 알림: 오늘 보는 자리와 닿은 기록, 쉬는 까닭, 가격 없는 MY", () => {
  const p = page({ store: { mylink: '{"id":"a1","key":"k"}' } });
  assert.ok(!p.ctx.myBox().includes("가격 알림"));
  p.ctx.watch({ day: null }); assert.match(p.ctx.myBox(), /평일 9:00~15:30/);
  const at = Date.parse("2026-12-28T09:12:00+09:00"), hit = { code: "192820", name: "<b>코스맥스", say: "피벗 361,000 넘음", at, px: 361500, rang: true };
  p.ctx.watch({ day: "2026-12-28", state: "ok", quote: at, more: { none: ["000001"], over: ["000002"] }, watch: [{ code: "192820" }, { code: "192820" }, { code: "000660" }], sent: [hit, { ...hit, code: "000660", name: "나", rang: false }, { code: "-", say: "안내", at }] });
  const h = p.ctx.myBox();
  assert.match(h, /2종목, 3자리 · 현재가 09:12/); assert.match(h, /닿은 자리 2개/); assert.match(h, /09:12 · 그때 361,500원</); assert.match(h, /안 울림/);
  assert.ok(!h.includes("<b>코스맥스") && !h.includes("안내"));
  p.stars.push(...["000001", "000002", "192820"].map((al) => ({ dataset: { al } }))); p.ctx.waPaint();
  assert.deepEqual(p.stars.map((x) => x.textContent), [" · 알림 가격 없음", " · 종목이 너무 많아 알림은 안 봐요", ""]);
  p.ctx.watch({ day: "2026-12-28", state: "old", more: {}, watch: [], sent: [] }); assert.match(p.ctx.myBox(), /쉼: 어제 스캔이 없어요/);
});

test("묶음 스위치: 종목 수와 켜짐이 보이고, 누르면 서버에 적고, 못 적으면 되돌린다", async () => {
  let ok = true; const asked = [];
  const p = page({ store: { mylink: '{"id":"a1","key":"k"}' }, fetch: async (u, o) => { asked.push([o.method, u.split(".dev")[1], o.body]); if (!ok) throw new TypeError("offline"); return Response.json({ groups: JSON.parse(o.body) }); } });
  vm.runInContext("R.picks=[1,2];R.wide=[{st:'지지 중'},{st:'지지 중'},{st:'오늘 돌파'}];R.strong=[]", p.ctx);
  p.ctx.watch({ day: null, groups: { pick: true, my: true, break: false, near: false, hold: false, slip: false, strong: false } });
  const row = (k) => p.ctx.myBox().match(new RegExp(`<li><span>([^]*?)</span><button[^>]*aria-checked="(\\w+)"[^>]*data-grp="${k}"`)), see = (k) => { const h = p.ctx.myBox(), end = h.indexOf(`data-grp="${k}"`), li = h.slice(h.lastIndexOf("<li>", end), end); return [li.replace(/<button.*/s, "").replace(/<[^>]+>/g, ""), /aria-checked="true"/.test(li)]; };
  assert.ok(row("pick")); assert.deepEqual([see("pick"), see("my"), see("hold"), see("break")], [["오늘 픽 2종목", true], ["MY 0종목", true], ["지지 중 2종목", false], ["오늘 돌파 1종목", false]]);
  await p.ctx.waSet("hold"); assert.deepEqual(asked, [["PUT", "/v1/groups", '{"hold":true}']]); assert.equal(see("hold")[1], true);
  ok = false; await p.ctx.waSet("pick"); assert.equal(see("pick")[1], true); assert.match(p.ctx.myBox(), /바꾸지 못했어요/);
});

test("옛 주소에서는 열쇠 칸 대신 새 주소로 가는 길과 옮기는 법을 보여 준다", () => {
  const old = JSON.stringify([{ code: "005930", name: "삼성전자", added: "2026-12-21", px: 1, st: "" }]);
  const h = page({ origin: "https://younggeun.github.io", store: { mywl: old } }).ctx.myBox();
  assert.ok(!h.includes("<form") && !h.includes("password"));
  assert.match(h, /href="https:\/\/screener-claude\.pages\.dev\/"/);
  assert.match(h, /1종목.*내보내기.*가져오기/s);
  assert.ok(!page({ origin: "https://younggeun.github.io" }).ctx.myBox().includes("내보내기"));
});

test("기기 이름", () => {
  assert.equal(page().ctx.MYNAME, "아이폰 사파리");
  assert.equal(page({ ua: "Mozilla/5.0 (Windows NT 10.0) Chrome/140 Safari/537" }).ctx.MYNAME, "PC 크롬");
});

test("저녁에 생긴 일: 가장 최근 스캔 날 것만, 급한 것부터, 스위치와 함께", () => {
  const p = page({ store: { mylink: '{"id":"a1","key":"k"}' } }), rows = [{ code: "1", name: "<i>나쁜</i>", k: "깨짐", what: "지지", price: 41200, close: 40350 }, { code: "2", name: "나", k: "일정", what: "실적 발표", d: "2026-12-30" }];
  p.ctx.watch({ day: null, groups: { eve: true }, eve: { day: "2026-12-28", rows } });
  const h = vm.runInContext("eveBox()", p.ctx);
  assert.match(h, /&lt;i&gt;나쁜.*지지 <b>41,200<\/b> 밑에서 마감 · <span class="nw">종가 40,350<\/span>.*지지 깨짐.*2026-12-30 실적 발표.*aria-checked="true"/s); assert.ok(!h.includes("<i>나쁜"));
  p.ctx.watch({ day: null, groups: { eve: false }, eve: { day: "2026-12-28", rows: [] } }); assert.match(vm.runInContext("eveBox()", p.ctx), /없어요.*aria-checked="false"/s);
  p.ctx.watch({ day: null, groups: {}, eve: { day: "2026-12-24", rows } }); assert.equal(vm.runInContext("eveBox()", p.ctx), "");
});

test("신규상장 스위치는 서버가 알 때만, 참고용이라는 말과 함께 보인다", () => {
  const p = page({ store: { mylink: '{"id":"a1","key":"k"}' } }), g = { pick: true, my: true, break: false, near: false, hold: false, slip: false, strong: false };
  vm.runInContext("R.picks=[];R.wide=[];R.strong=[]", p.ctx);
  p.ctx.watch({ day: null, groups: g }); assert.ok(!p.ctx.myBox().includes("첫날 고가"));
  p.ctx.watch({ day: null, groups: { ...g, ipo: false } }); assert.match(p.ctx.myBox(), /참고용이에요.*aria-checked="false"[^>]*data-grp="ipo"/s);
});
