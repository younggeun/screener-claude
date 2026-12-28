// 흐름: 켜 둔 묶음의 종목 전부. 수가 많아 바로 울리지 않고 모아서 알린다 (slow)
import { lines } from "./lines.js";

const STATE = { break: "오늘 돌파", near: "뚫기 직전", slip: "뚫었다 밀림", hold: "지지 중", strong: "강한 종목" };   // 자리가 모자라면 앞 묶음부터

export const name = "흐름", slow = true;
export function rows(doc, env, on) {
  const all = Object.entries(doc.stocks);
  return { rows: Object.keys(STATE).filter((k) => on[k]).flatMap((k) => all.filter(([, s]) => s.flow && s.flow.state === STATE[k]))
    .flatMap(([code, s]) => lines(s).map((l) => ({ code, name: s.name, close: s.close, ...l }))) };
}
