// MY: 담은 종목의 뚫을 자리와 지지 자리. 흐름 칸이 없으면 일봉 저항1·지지1
import MySync from "../../../../docs/my-sync.js";
import { won } from "../won.js";

export const name = "MY";
// 담거나 빼면 값이 달라진다
export const sig = async (env) => (await env.DB.prepare("SELECT count(*) || ':' || coalesce(sum(t), 0) AS s FROM stars").first()).s;

function lines(s) {
  const f = s.flow, up = (p, w) => ({ price: p, dir: "up", say: `${w} ${won(p)} 넘음` }), down = (p, w) => ({ price: p, dir: "down", say: `${w} ${won(p)} 닿음` });
  if (f && f.state === "오늘 돌파") return [{ price: f.top, dir: "down", say: `돌파 자리로 돌아옴 (${won(f.top)})` }];
  if (f) return [up(f.top, "뚫을 자리"), ...(f.sup ? [down(f.sup, "지지")] : [])];
  const near = (kind) => (s.lines || []).find((x) => x.tf === "D" && x.kind === kind), r = near("resistance"), g = near("support");
  return [...(r ? [up(r.price, "저항")] : []), ...(g ? [down(g.price, "지지")] : [])];
}

export async function rows(doc, env) {
  const all = (await env.DB.prepare("SELECT code, name, added, px, st, t, rm FROM stars").all()).results;
  const mine = MySync.view(all).live.sort((a, b) => b.t - a.t), out = [], none = [];   // 최근에 담은 것부터
  for (const w of mine) {
    const s = doc.stocks[w.code], ls = s ? lines(s) : [];
    if (!ls.length) none.push(w.code);
    for (const l of ls) out.push({ code: w.code, name: s.name, close: s.close, ...l });
  }
  return { rows: out, none };
}
