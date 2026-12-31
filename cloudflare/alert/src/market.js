// 시장 수급 모으기: 한투는 '지금까지 합계'만 주므로 장중 3분마다 받아 한 줄씩 적고, 화면이 물으면 하루치를 이어 준다.
// 어디서 받는지(market)는 index.js 가 끼운다. 보여 주기만 하고 고르는 데도 알림에도 안 쓴다.
import { clock } from "./watcher.js";

const OPEN = 9 * 60, CLOSE = 15 * 60 + 30, WHO = ["f", "o", "p"];                  // 외국인 · 기관 · 개인
const three = (v) => Array.isArray(v) && v.length === 3 && v.every(Number.isFinite);
const good = (m) => !!m && ["KOSPI", "KOSDAQ"].every((k) => m[k] && m[k].ix > 0 && m[k].pre > 0 && three(m[k].spot) && Array.isArray(m[k].fut));
const spots = (m) => JSON.stringify([m.KOSPI.spot, m.KOSDAQ.spot]);

export async function collect(env, now, { market }) {
  const { day, week, min } = clock(now);
  if (week === 0 || week === 6 || min < OPEN || min >= 16 * 60) return "쉼";
  const got = await market();
  if (!got || !good(got.m)) throw new Error("값을 못 받음");
  if (got.day !== day) return "장이 안 열림";                                       // 휴장일, 또는 첫 분봉이 나오기 전
  // 장이 막 열렸을 때 수급만 아직 어제 마지막 값이면 적지 않는다
  const last = await env.DB.prepare("SELECT v FROM market WHERE day < ?1 ORDER BY day DESC, t DESC LIMIT 1").bind(day).first();
  if (last && spots(JSON.parse(last.v)) === spots(got.m)) return "아직 어제 값";
  // 15:30 뒤에 온 값은 마감 줄을 덮어쓴다 (선물은 15:45 까지, 현물 잠정치도 조금 더 맞춰진다)
  await env.DB.prepare("INSERT INTO market (day, t, v) VALUES (?1, ?2, ?3) ON CONFLICT (day, t) DO UPDATE SET v = excluded.v").bind(day, Math.min(min, CLOSE), JSON.stringify(got.m)).run();
  return "적음";
}

// 가장 최근 장날 하루치. {date, at, t: [시각], m: {KOSPI: {ix: [], pre, spot: {f, o, p}, fut: [[이름, {f, o, p}]]}}}
export async function dayFlow(env) {
  const { results } = await env.DB.prepare("SELECT day, t, v FROM market WHERE day = (SELECT max(day) FROM market) ORDER BY t").all();
  if (!results.length) return { date: null, t: [], m: {} };
  const t = results.map((r) => `${String(Math.floor(r.t / 60)).padStart(2, "0")}:${String(r.t % 60).padStart(2, "0")}`), rows = results.map((r) => JSON.parse(r.v)), m = {};
  const split = (list) => Object.fromEntries(WHO.map((k, i) => [k, list.map((v) => v[i])]));
  for (const k of ["KOSPI", "KOSDAQ"]) {
    const names = [...new Set(rows.flatMap((r) => r[k].fut.filter((x) => three(x[1])).map((x) => x[0])))];
    m[k] = { ix: rows.map((r) => r[k].ix), pre: rows.at(-1)[k].pre, spot: split(rows.map((r) => r[k].spot)),
      fut: names.map((n) => {                                                      // 한 번 못 받은 칸은 앞 값으로, 맨 앞이면 0 으로
        let was = [0, 0, 0];
        return [n, split(rows.map((r) => { const x = r[k].fut.find((y) => y[0] === n); return (was = x && three(x[1]) ? x[1] : was); }))];
      }) };
  }
  return { date: results[0].day, at: t.at(-1), t, m };
}
