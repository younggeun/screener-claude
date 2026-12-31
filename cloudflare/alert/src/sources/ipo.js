// 신규상장: 상장 60거래일 안, 거래가 충분한 종목(시장 탭의 신규상장 칸, ipo/날짜.json)이 첫날 고가를 장중에 넘을 때.
// 시험 35 에서 떨어진 자리라 참고용이다 (research/ipo-first-high-2027-01). 처음에는 꺼져 있다. 하루 다섯 종목 안팎이라 모으지 않고 바로 울린다.
import { won } from "../won.js";

const DAYS = 60, LIMIT = 1.3;   // 하루에 30% 까지만 오르므로 그보다 먼 것은 안 본다

export const name = "신규상장 참고";
export async function rows(doc, env, on, page) {
  if (!on.ipo) return { rows: [] };
  let got = null;
  for (let i = 0; i < 2 && !got; i++) try { got = await page(`ipo/${doc.date}.json`); } catch { /* 한 번 더 */ }
  if (!got) {                                                                   // 못 받으면 아까 정한 것을 그대로 둔다. 다른 알림은 막지 않는다
    const { results } = await env.DB.prepare("SELECT code, name, close, price, dir, say FROM watch WHERE day = ?1 AND src = ?2").bind(doc.next_open, name).all();
    return { rows: results };
  }
  return { rows: got.rows.filter((x) => x.days < DAYS && x.close <= x.h1 && x.h1 <= x.close * LIMIT)
    .map((x) => ({ code: x.code, name: x.name, close: Math.round(x.close), price: Math.round(x.h1), dir: "up", say: `첫날 고가 ${won(x.h1)} 넘음` })) };
}
