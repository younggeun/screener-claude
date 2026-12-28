// 오늘 픽: 스캔이 픽마다 적어 준 alert 칸 하나 {price, dir, label}
import { won } from "../won.js";

const words = (label, p, dir) => (dir === "up" ? `${label} ${won(p)} 넘음` : label.endsWith("일선") ? `${label} ${won(p)} 닿음` : `${label} ${won(p)}까지 내려옴`);

export const name = "오늘 픽";
export function rows(doc, env, on) {
  if (!on.pick) return { rows: [] };
  const out = Object.entries(doc.stocks).filter(([, s]) => s.tier === "픽" && s.alert).sort((a, b) => a[1].rank - b[1].rank)
    .map(([code, s]) => ({ code, name: s.name, close: s.close, price: s.alert.price, dir: s.alert.dir, say: words(s.alert.label, s.alert.price, s.alert.dir) }));
  return { rows: out };
}
