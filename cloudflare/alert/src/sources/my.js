// MY: 담은 종목의 자리 (lines.js)
import MySync from "../../../../docs/my-sync.js";
import { lines } from "./lines.js";

export const name = "MY";
// 담거나 빼면 값이 달라진다
export const sig = async (env) => (await env.DB.prepare("SELECT count(*) || ':' || coalesce(sum(t), 0) AS s FROM stars").first()).s;

export async function rows(doc, env, on) {
  if (!on.my) return { rows: [] };
  const all = (await env.DB.prepare("SELECT code, name, added, px, st, t, rm FROM stars").all()).results;
  const mine = MySync.view(all).live.sort((a, b) => b.t - a.t), out = [], none = [];   // 최근에 담은 것부터
  for (const w of mine) {
    const s = doc.stocks[w.code], ls = s ? lines(s) : [];
    if (!ls.length) none.push(w.code);
    for (const l of ls) out.push({ code: w.code, name: s.name, close: s.close, ...l });
  }
  return { rows: out, none };
}
