// MY 저녁 알림: 저녁 스캔이 올라오면 MY 종목이 종가로 어떻게 끝났는지 하루 한 번. 평일 18:00~21:50 에 10분마다 본다.
//   자리는 그날 장중에 보던 것(watch), 종가는 스캔의 전 종목 종가(snap/날짜.json), 일정은 cal/latest.json. 새로 정하는 가격은 없다.
//   깨짐 지지 밑에서 마감 · 밀림 장중에 넘었다가 다시 밑에서 마감 · 돌파 넘고 마감 · 버팀 지지에 닿고 위에서 마감 · 일정 사흘 안
// 가격은 어제 종가와 견줘 오늘 바뀐 것만. 일정은 처음 사흘 안에 들어온 날에만 울리고 화면에는 계속 보인다.
import MySync from "../../../docs/my-sync.js";
import { won } from "./won.js";
import { clock } from "./watcher.js";

export const RANK = ["깨짐", "밀림", "돌파", "버팀", "일정"];
const URL_MY = "https://screener-claude.pages.dev/#my", SOON = 3, SHOW = 4;
const ago = (d, n) => new Date(Date.parse(d) + n * 864e5).toISOString().slice(0, 10);
const what = (say) => /^(.+?) [\d,]+(까지|원| )/.exec(say)?.[1] || "돌파 자리";     // "지지 41,200 닿음" → 지지

/* 가격 하나가 종가로 어떻게 됐나. 없으면 null */
export function judge(w, close, touched) {
  if (w.dir === "down") return w.close < w.price ? null : close < w.price ? "깨짐" : touched ? "버팀" : null;
  return w.close > w.price ? null : close > w.price ? "돌파" : touched ? "밀림" : null;
}

export function found(day, stars, watch, sent, snap, cal) {
  const hit = new Set(sent.map((s) => `${s.code}|${s.price}|${s.dir}`)), out = [], end = ago(day, SOON);
  for (const s of stars) {
    const n = snap.c[s.code];
    let best = null;
    if (n && n[1] > 0) for (const w of watch) {
      if (w.code !== s.code) continue;
      if (Math.abs(n[1] / (1 + n[2] / 100) / w.close - 1) > 0.05) continue;     // 액면분할·권리락
      const k = judge(w, n[1], hit.has(`${w.code}|${w.price}|${w.dir}`));
      if (k && (!best || RANK.indexOf(k) < RANK.indexOf(best.k))) best = { code: s.code, name: n[0], k, what: what(w.say), price: w.price, close: n[1] };
    }
    if (best) out.push(best);
    if (!cal) continue;
    const name = n ? n[0] : s.name, e = cal.earn?.[s.code];
    const days = [...(cal.ev || []).filter((x) => x[1] === s.code).map((x) => [x[0], x[2]]), ...(e && e[1] < 2 ? [[e[0], e[1] === 1 ? "실적 발표" : "실적 발표 예상"]] : [])];
    for (const [d, w] of days.sort()) if (d > day && d <= end && !out.some((x) => x.code === s.code && x.d === d && x.what === w)) out.push({ code: s.code, name, k: "일정", what: w, d });
  }
  return out.sort((a, b) => RANK.indexOf(a.k) - RANK.indexOf(b.k) || (a.d || "").localeCompare(b.d || ""));
}

export function note(day, rows, before = []) {
  const old = new Set(before.filter((x) => x.k === "일정").map((x) => `${x.code}|${x.d}|${x.what}`)), list = rows.filter((x) => x.k !== "일정" || !old.has(`${x.code}|${x.d}|${x.what}`));
  if (!list.length) return null;
  const when = (d) => (d === ago(day, 1) ? "내일" : d === ago(day, 2) ? "모레" : `${+d.slice(5, 7)}/${+d.slice(8)}`);
  const say = (x) => `${x.name} ${x.k === "일정" ? `${when(x.d)} ${x.what}` : `${x.what} ${won(x.price)} ${{ 깨짐: "깨짐", 밀림: "넘었다 밀림", 돌파: "넘고 마감", 버팀: "지킴" }[x.k]}`}`;
  const show = list.length > SHOW ? SHOW - 1 : SHOW;
  return { title: `MY ${new Set(list.map((x) => x.code)).size}종목에 변화`, body: list.slice(0, show).map(say).join("\n") + (list.length > show ? `\n외 ${list.length - show}개` : ""), url: URL_MY, tag: "eve" };
}

export async function evening(env, now, { page, groups, send }) {
  const { day, week } = clock(now), all = async (sql, ...a) => (await env.DB.prepare(sql).bind(...a).all()).results;
  if (week === 0 || week === 6) return "쉼";
  if ((await all("SELECT 1 FROM eve WHERE day = ?1", day)).length) return "끝남";
  const stars = MySync.view(await all("SELECT code, name, added, px, st, t, rm FROM stars")).live;
  if (!stars.length) return "MY 없음";
  if (((await page("dates.json")) || [])[0] !== day) return "스캔 기다림";
  const [snap, cal] = await Promise.all([page(`snap/${day}.json`), page("cal/latest.json").catch(() => null)]);
  if (!snap || snap.date !== day) return "종가 못 받음";                       // 다음 10분에 다시
  const rows = found(day, stars, await all("SELECT code, price, dir, say, close FROM watch WHERE day = ?1", day), await all("SELECT code, price, dir FROM sent WHERE day = ?1", day), snap, cal);
  const last = (await all("SELECT rows FROM eve WHERE day < ?1 ORDER BY day DESC LIMIT 1", day))[0];
  // 먼저 적고, 새로 적은 실행만 보낸다: 겹쳐 돌아도 한 번
  if (!(await all("INSERT OR IGNORE INTO eve (day, at, rows) VALUES (?1, ?2, ?3) RETURNING day", day, now, JSON.stringify(rows))).length) return "끝남";
  const n = note(day, rows, last ? JSON.parse(last.rows) : []);
  if (!n) return "조용함";
  if (!(await groups()).eve) return "꺼 둠";
  await send([n]);
  return "알림";
}

export async function lastEve(env) {
  const r = await env.DB.prepare("SELECT day, at, rows FROM eve ORDER BY day DESC LIMIT 1").first();
  return r && { ...r, rows: JSON.parse(r.rows) };
}
