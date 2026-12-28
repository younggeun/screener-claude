// 진짜 D1 에서 감시 한 바퀴 (wrangler dev, GitHub 안에서만). 시세와 가격 파일은 지어낸 것이고 바깥에는 아무것도 묻거나 보내지 않는다.
import { run, today } from "../src/watcher.js";
import { groups, putGroups } from "../src/groups.js";
import * as flow from "../src/sources/flow.js";
import * as my from "../src/sources/my.js";
import * as pick from "../src/sources/pick.js";

const at = (hm) => Date.parse(`2026-12-28T${hm}:00+09:00`), q = (c, more) => ({ day: "2026-12-28", open: true, o: c, h: c, l: c, c, prev: c, ...more });

export default {
  async fetch(req, env) {
    const sent = [], file = { version: 1, date: "2026-12-24", next_open: "2026-12-28", stocks: {
      "192820": { name: "코스맥스", tier: "픽", rank: 1, close: 344000, lines: [], alert: { price: 361000, dir: "up", label: "돌파선" } },
      "000002": { name: "나", tier: "흐름", rank: 2, close: 1000, lines: [], flow: { state: "오늘 돌파", top: 950 } },
      "000001": { name: "가", tier: "흐름", rank: 1, close: 8000, lines: [], flow: { state: "지지 중", top: 8220, sup: 7500 } },
    } };
    let quotes = { "192820": q(350000, { prev: 344000 }) };
    const parts = { sources: [pick, my, flow], groups: () => groups(env), file: async () => file, listening: async () => true, send: async (n) => { sent.push(...n.map((x) => x.title)); }, quote: async (codes) => new Map(codes.filter((c) => quotes[c]).map((c) => [c, quotes[c]])) };
    try {
      await env.DB.batch(["watch", "sent", "days", "stars", "switches"].map((t) => env.DB.prepare(`DELETE FROM ${t}`)));
      await putGroups(env, { break: true });
      await run(env, at("09:00"), parts);
      quotes = { "192820": q(362000, { prev: 344000 }) };
      await Promise.all([run(env, at("09:01"), parts), run(env, at("09:01"), parts)]);
      await env.DB.prepare("INSERT INTO stars (code, added, name, px, st, rm, t) VALUES ('000001', '2026-12-24', '가', 8000, 'P', NULL, 5)").run();
      quotes["000001"] = q(8300, { prev: 8000, o: 8000, l: 8000 });
      await run(env, at("11:00"), parts);
      quotes["000001"] = q(7500, { prev: 8000, o: 8000, h: 8300 });
      await run(env, at("11:01"), parts);
      quotes["000002"] = q(940, { prev: 1000, o: 1000, h: 1000 });
      await Promise.all([run(env, at("11:02"), parts), run(env, at("11:02"), parts)]);
      const t = await today(env), got = JSON.stringify([sent, t.state, t.watch.length, t.sent.length, t.sent.filter((x) => x.rang).length]);
      return new Response(got === JSON.stringify([["코스맥스 돌파선 361,000 넘음", "가 지지 7,500 닿음", "나 돌파 자리로 돌아옴 (950)"], "ok", 4, 4, 3]) ? "같음" : got);
    } catch (e) { return new Response("오류 " + e.message); }
  },
};
