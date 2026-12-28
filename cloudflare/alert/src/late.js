// 저녁 스캔이 늦으면 알린다. 평일 18:50·19:50·20:50 에 한 번씩 본다 (스캔은 18:10 에 시작해 보통 18:20 쯤, 늦어도 18:40 쯤 올라온다).
//   아직 없으면 "늦어요" 한 번 → 뒤늦게 올라오면 "올라왔어요" 한 번 → 20:50 에도 없으면 "내일은 쉬어요" 한 번. 휴장일에는 말하지 않는다.
import { clock, notice } from "./watcher.js";

const LAST = 20 * 60 + 45;
const NOTE = {
  late: ["오늘 저녁 스캔이 늦어요", "아직 안 올라왔어요. 올라오면 알려 줄게요."],
  came: ["오늘 저녁 스캔이 올라왔어요", "조금 늦었지만 결과를 볼 수 있어요."],
  miss: ["오늘 스캔이 아직 안 올라왔어요", "밤사이에도 안 올라오면 다음 장날 가격 알림이 쉬어요."],
};

export async function checkScan(env, now, { file, quote, send, listening }) {
  const { day, week, min } = clock(now);
  if (week === 0 || week === 6) return "쉼";
  if (!(await listening())) return "받을 기기 없음";
  let doc = null;
  try { doc = await file(); } catch { /* 아래에서 */ }
  if (!doc) return "가격 파일 못 받음";                                       // 스캔이 늦은 것인지 알 수 없으니 말하지 않는다
  const tell = (kind) => notice(env, day, now, kind, send, NOTE[kind]);
  if (doc.date >= day) {
    const { results } = await env.DB.prepare("SELECT dir FROM sent WHERE day = ?1 AND code = '-' AND dir = 'late'").bind(day).all();
    if (results.length) await tell("came");
    return "올라옴";
  }
  if (doc.next_open > day) return "휴장일";
  // 앞 스캔도 빠졌으면(next_open 이 지난 날) 오늘 장이 열렸는지 삼성전자 시세의 날짜로 본다
  if (doc.next_open !== day && ![...(await quote(["005930"], 0)).values()].some((q) => q.day === day)) return "장이 열렸는지 모름";
  await tell(min >= LAST ? "miss" : "late");
  return "늦음";
}
