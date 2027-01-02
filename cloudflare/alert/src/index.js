// screener-alert: MY(★)를 기기끼리 맞추고, 장중에 정한 가격에 닿으면 폰 알림을 보낸다. 규격 docs/specs/alerts.md
//   POST   /v1/devices      {key: ALERT_KEY, name}  → {id, key}   새 기기 연동
//   GET    /v1/devices                              → {devices}
//   DELETE /v1/devices/:id                                        기기 끊기
//   POST   /v1/stars        {rows}                  → {rows, skipped}   이 기기 줄을 합치고 전체를 돌려줌
//   POST   /v1/notes        {rows}                  → {rows, skipped}   종목 메모. 차트 사이트와 같이 씀 (src/notes.js)
//   GET    /v1/push                                 → {key}       알림 서명 열쇠(공개)
//   PUT    /v1/push         {endpoint, keys}                      이 기기에 알림 켜기. 409 면 만료된 주소
//   DELETE /v1/push                                               이 기기에 알림 끄기
//   POST   /v1/push/test    {wait: 초}                            이 기기에 시험 알림
//   GET    /v1/watch                                → 오늘 보는 가격과 닿은 기록, 켠 묶음, 마지막 MY 저녁 알림(eve)
//   GET    /v1/look                                 → {open, day, ago}   장중 화면을 지금 새로 받을 수 있나, 마지막으로 누른 지 몇 ms
//   POST   /v1/look                                 → 위와 같음   새로 받기 (src/look.js)
//   GET    /v1/market                               → 가장 최근 장날의 시장 수급 (src/market.js). 사이트에 다 보이는 값이라 연동 없이 읽는다
//   PUT    /v1/groups       {pick: true, …}          → {groups}    묶음 켜고 끄기
// 가격 감시는 평일 9:00~15:30 (한국 시각) 1분마다, MY 저녁 알림은 18:00~21:50 에 10분마다, 저녁 스캔이 늦었는지는 18:50·19:50·20:50 에, 시장 수급 모으기는 장중 3분마다 scheduled 로 돈다. 아래 PARTS 에 무엇을 끼우는지만 여기서 정한다.
// 연동과 시장 수급 말고는 모두 "Authorization: Bearer 기기id.기기열쇠". 열쇠·종목은 로그에 남기지 않는다.
import { Refuse } from "./refuse.js";
import { dropDevice, linkDevice, listDevices, whoIs } from "./auth.js";
import { dropPush, listening, pushKey, putPush, sendAll, testPush } from "./push.js";
import { groups, putGroups } from "./groups.js";
import { evening, lastEve } from "./evening.js";
import { checkScan } from "./late.js";
import { look, pressLook } from "./look.js";
import { quote } from "./quotes/naver.js";
import * as flow from "./sources/flow.js";
import * as ipo from "./sources/ipo.js";
import * as my from "./sources/my.js";
import * as pick from "./sources/pick.js";
import { collect, dayFlow } from "./market.js";
import { NOTES_BODY, syncNotes } from "./notes.js";
import { syncStars } from "./stars.js";
import { run, today } from "./watcher.js";

const parts = (env) => ({
  sources: [pick, my, ipo, flow],   // 앞이 먼저
  groups: () => groups(env),
  quote,
  send: (notes) => sendAll(env, notes),
  listening: () => listening(env),
  page: async (path) => { const r = await fetch(new URL("/" + path, env.LEVELS), { signal: AbortSignal.timeout(15000) }); return r.ok ? r.json() : null; },
  market: async () => { const r = await fetch(env.MARKET, { signal: AbortSignal.timeout(25000) }); return r.ok ? r.json() : null; },
  file: async () => {
    const r = await fetch(env.LEVELS, { signal: AbortSignal.timeout(8000) }), doc = r.ok ? await r.json() : null;
    return doc && doc.version === 1 && doc.stocks ? doc : null;
  },
});

// 저녁 10분마다: MY 저녁 알림. 50분에는 스캔이 늦었는지도 (하나가 실패해도 다른 하나는 돈다)
async function night(env, now, p) {
  const min = Math.floor(now / 60000) % 1440 + 540, late = min % 60 >= 50 && min < 21 * 60;
  const got = await Promise.allSettled([evening(env, now, p), ...(late ? [checkScan(env, now, p)] : [])]), bad = got.find((r) => r.status === "rejected");
  if (bad) throw bad.reason;
}

const MAX_BODY = 600000;

async function read(req, max = MAX_BODY) {
  if (Number(req.headers.get("content-length")) > max) throw new Refuse(413, "너무 큼");
  const text = await req.text();
  if (text.length > max) throw new Refuse(413, "너무 큼");
  let v;
  try { v = JSON.parse(text); } catch { /* 아래에서 거절 */ }
  if (!v || typeof v !== "object") throw new Refuse(400, "JSON 이 아님");
  return v;
}

async function route(req, env, ctx) {
  const path = new URL(req.url).pathname, at = `${req.method} ${path}`, now = Date.now();
  if (at === "POST /v1/devices") return [201, await linkDevice(env, await read(req), req.headers.get("cf-connecting-ip") || "", now)];
  if (at === "GET /v1/market") return [200, await dayFlow(env)];
  if (!path.startsWith("/v1/")) throw new Refuse(404, "없는 주소");
  const me = await whoIs(env, req.headers.get("authorization"), now);
  if (at === "POST /v1/stars") return [200, await syncStars(env, await read(req), now)];
  if (at === "POST /v1/notes") return [200, await syncNotes(env, await read(req, NOTES_BODY), now)];
  if (at === "GET /v1/devices") return [200, { devices: await listDevices(env, me) }];
  if (at === "GET /v1/push") return [200, pushKey(env)];
  if (at === "PUT /v1/push") { await putPush(env, me, await read(req)); return [200, { ok: true }]; }
  if (at === "DELETE /v1/push") { await dropPush(env, me); return [200, { ok: true }]; }
  if (at === "POST /v1/push/test") { await testPush(env, me, await read(req), ctx); return [200, { ok: true }]; }
  if (at === "GET /v1/watch") return [200, { ...(await today(env)), groups: await groups(env), eve: await lastEve(env) }];
  if (at === "GET /v1/look") return [200, await look(env, now, parts(env).file)];
  if (at === "POST /v1/look") return [200, await pressLook(env, now, parts(env).file)];
  if (at === "PUT /v1/groups") return [200, { groups: await putGroups(env, await read(req)) }];
  const gone = /^DELETE \/v1\/devices\/([0-9a-z]{1,20})$/.exec(at);
  if (gone) { await dropDevice(env, gone[1]); return [200, { ok: true }]; }
  throw new Refuse(404, "없는 주소");
}

export default {
  async scheduled(event, env) {
    const [name, job] = event.cron?.startsWith("*/10 ") ? ["저녁", night] : event.cron?.startsWith("*/3 ") ? ["시장 수급", collect] : ["감시", run];
    try { await job(env, Date.now(), parts(env)); }
    catch (e) { console.error(`${name}: ${e.message}`); throw e; }
  },
  async fetch(req, env, ctx) {
    const from = req.headers.get("origin"), ok = !!from && env.SITES.split(",").some((s) => s.trim() === from);
    const headers = { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", vary: "Origin", ...(ok ? { "access-control-allow-origin": from } : {}) };
    const reply = (status, body) => new Response(JSON.stringify(body), { status, headers });
    if (!ok) return reply(403, { error: "허용하지 않은 사이트" });
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: { ...headers, "access-control-allow-methods": "GET, POST, PUT, DELETE", "access-control-allow-headers": "authorization, content-type", "access-control-max-age": "86400" } });
    try { return reply(...(await route(req, env, ctx))); }
    catch (e) {
      if (e instanceof Refuse) return reply(e.status, { error: e.message });
      console.error(`${req.method} ${new URL(req.url).pathname}: ${e.message}`);
      return reply(500, { error: "서버 오류" });
    }
  },
};
