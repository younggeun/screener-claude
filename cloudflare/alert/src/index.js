// screener-alert: MY(★)를 기기끼리 맞추고, 폰 알림을 보낸다. 규격 docs/specs/alerts.md
//   POST   /v1/devices      {key: ALERT_KEY, name}  → {id, key}   새 기기 연동
//   GET    /v1/devices                              → {devices}
//   DELETE /v1/devices/:id                                        기기 끊기
//   POST   /v1/stars        {rows}                  → {rows, skipped}   이 기기 줄을 합치고 전체를 돌려줌
//   GET    /v1/push                                 → {key}       알림 서명 열쇠(공개)
//   PUT    /v1/push         {endpoint, keys}                      이 기기에 알림 켜기. 409 면 만료된 주소
//   DELETE /v1/push                                               이 기기에 알림 끄기
//   POST   /v1/push/test    {wait: 초}                            이 기기에 시험 알림
// 연동 말고는 모두 "Authorization: Bearer 기기id.기기열쇠". 열쇠·종목은 로그에 남기지 않는다.
import { Refuse } from "./refuse.js";
import { dropDevice, linkDevice, listDevices, whoIs } from "./auth.js";
import { dropPush, pushKey, putPush, testPush } from "./push.js";
import { syncStars } from "./stars.js";

const MAX_BODY = 600000;

async function read(req) {
  if (Number(req.headers.get("content-length")) > MAX_BODY) throw new Refuse(413, "너무 큼");
  const text = await req.text();
  if (text.length > MAX_BODY) throw new Refuse(413, "너무 큼");
  let v;
  try { v = JSON.parse(text); } catch { /* 아래에서 거절 */ }
  if (!v || typeof v !== "object") throw new Refuse(400, "JSON 이 아님");
  return v;
}

async function route(req, env, ctx) {
  const path = new URL(req.url).pathname, at = `${req.method} ${path}`, now = Date.now();
  if (at === "POST /v1/devices") return [201, await linkDevice(env, await read(req), req.headers.get("cf-connecting-ip") || "", now)];
  if (!path.startsWith("/v1/")) throw new Refuse(404, "없는 주소");
  const me = await whoIs(env, req.headers.get("authorization"), now);
  if (at === "POST /v1/stars") return [200, await syncStars(env, await read(req), now)];
  if (at === "GET /v1/devices") return [200, { devices: await listDevices(env, me) }];
  if (at === "GET /v1/push") return [200, pushKey(env)];
  if (at === "PUT /v1/push") { await putPush(env, me, await read(req)); return [200, { ok: true }]; }
  if (at === "DELETE /v1/push") { await dropPush(env, me); return [200, { ok: true }]; }
  if (at === "POST /v1/push/test") { await testPush(env, me, await read(req), ctx); return [200, { ok: true }]; }
  const gone = /^DELETE \/v1\/devices\/([0-9a-z]{1,20})$/.exec(at);
  if (gone) { await dropDevice(env, gone[1]); return [200, { ok: true }]; }
  throw new Refuse(404, "없는 주소");
}

export default {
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
