// 종목 하나에서 볼 자리: 흐름의 뚫을 자리와 지지 자리. 흐름 칸이 없으면 일봉 저항1·지지1
import { won } from "../won.js";

export function lines(s) {
  const f = s.flow, up = (p, w) => ({ price: p, dir: "up", say: `${w} ${won(p)} 넘음` }), down = (p, w) => ({ price: p, dir: "down", say: `${w} ${won(p)} 닿음` });
  if (f && f.state === "오늘 돌파") return [{ price: f.top, dir: "down", say: `돌파 자리로 돌아옴 (${won(f.top)})` }];
  if (f) return [up(f.top, "뚫을 자리"), ...(f.sup ? [down(f.sup, "지지")] : [])];
  const near = (kind) => (s.lines || []).find((x) => x.tf === "D" && x.kind === kind), r = near("resistance"), g = near("support");
  return [...(r ? [up(r.price, "저항")] : []), ...(g ? [down(g.price, "지지")] : [])];
}
