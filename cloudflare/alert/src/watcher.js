// 가격 감시: 오늘 볼 가격(watch)과 현재가를 비교해 닿은 것을 알린다. 픽인지 MY 인지, 네이버인지, 웹 푸시인지는 모른다.
//   run(env, now, {file(), sources, quote(코드들, 차례), send(알림들), listening()})
// 규칙은 docs/specs/alerts.md 6번.
import { won } from "./won.js";

const MIN = 60000, MAX_CODES = 40, MAX_BUZZ = 20, BUNDLE = 3, LATE = 10 * MIN, OPEN = 9 * 60, CLOSE = 15 * 60 + 30;
const CHART = "https://younggeun.github.io/Chart/stock/#", HOME = "https://screener-claude.pages.dev/";
const NOTE = {
  old: ["어제 스캔이 없어 알림을 쉬어요", "오늘은 가격 알림이 안 와요."],
  file: ["가격 파일을 못 받아 알림을 쉬어요", "다시 받아지면 이어서 볼게요."],
  lost: ["현재가를 10분 넘게 못 받고 있어요", "그동안은 알림이 안 와요. 돌아오면 다시 볼게요."],
  cap: [`오늘 알림 ${MAX_BUZZ}개를 다 썼어요`, "더 닿는 자리는 MY 탭에만 적어 둘게요."],
};

export function clock(now) {
  const k = new Date(now + 9 * 3600000);
  return { day: k.toISOString().slice(0, 10), week: k.getUTCDay(), min: k.getUTCHours() * 60 + k.getUTCMinutes() };
}

// 장이 열린 뒤 이 가격을 지났나. 1분 사이에 찍고 돌아온 것도 잡으려고 그날 고가·저가로 본다.
export function touched(w, q) {
  if (Math.abs(q.prev / w.close - 1) > 0.05) return false;                    // 액면분할·권리락
  return w.dir === "up" ? q.prev <= w.price && q.h > w.price : q.prev > w.price && q.l <= w.price;
}

const all = async (env, sql, ...a) => (await env.DB.prepare(sql).bind(...a).all()).results;

async function notice(env, day, now, kind, send) {
  const [title, body] = NOTE[kind];
  const put = await all(env, "INSERT OR IGNORE INTO sent (day, code, price, dir, at, name, say) VALUES (?1, '-', 0, ?2, ?3, '안내', ?4) RETURNING dir", day, kind, now, title);
  if (put.length) await send([{ title, body, url: HOME, tag: kind }]);
}

// 오늘 볼 가격을 새로 맞춘다. 앞 출처가 이긴다. 이미 있던 줄은 그대로 두고, 더해진 것과 빠진 것만 고친다.
async function plan(env, day, doc, sources, fresh) {
  const seen = new Set(), codes = new Set(), over = new Set(), none = new Set(), rows = [];
  for (const s of sources) {
    const got = await s.rows(doc, env);
    for (const c of got.none || []) none.add(c);
    for (const r of got.rows) {
      const key = `${r.code}|${r.price}|${r.dir}`;
      if (!(Number.isSafeInteger(r.price) && r.price > 0) || !(r.dir === "up" || r.dir === "down") || !(r.close > 0) || seen.has(key)) continue;
      if (!codes.has(r.code) && codes.size >= MAX_CODES) { over.add(r.code); continue; }
      codes.add(r.code); seen.add(key);
      rows.push({ ...r, src: s.name });
    }
  }
  const json = JSON.stringify(rows);
  await env.DB.batch([
    env.DB.prepare(`DELETE FROM watch WHERE day = ?1 AND NOT EXISTS (SELECT 1 FROM json_each(?2) j
      WHERE j.value ->> 'code' = watch.code AND j.value ->> 'price' = watch.price AND j.value ->> 'dir' = watch.dir)`).bind(day, json),
    env.DB.prepare(`INSERT INTO watch (day, code, price, dir, name, say, src, close, fresh)
      SELECT ?1, value ->> 'code', value ->> 'price', value ->> 'dir', value ->> 'name', value ->> 'say', value ->> 'src', value ->> 'close', ?3 FROM json_each(?2) WHERE true
      ON CONFLICT DO UPDATE SET say = excluded.say, src = excluded.src`).bind(day, json, fresh ? 1 : 0),
  ]);
  return { over: [...over], none: [...none] };
}

export async function run(env, now, { file, sources, quote, send, listening }) {
  const { day, week, min } = clock(now);
  if (week === 0 || week === 6 || min < OPEN || min > CLOSE) return "쉼";
  if (!(await listening())) return "받을 기기 없음";

  let d = await env.DB.prepare("SELECT * FROM days WHERE day = ?1").bind(day).first();
  const sig = (await Promise.all(sources.map((s) => (s.sig ? s.sig(env) : "")))).join("|");
  if (!d || d.sig !== sig || (d.state !== "ok" && now - d.tried >= LATE)) {
    let doc = null;
    try { doc = await file(); } catch { /* 아래에서 fail */ }
    const ok = doc && doc.next_open === day, made = d ? d.made : now;
    const state = !doc ? "fail" : ok ? "ok" : doc.next_open ? "old" : "none";
    if (!ok && d && d.state === "ok") {}                                      // 잘 보던 중에 못 받았으면 하던 대로, 다음 1분에 다시
    else {
      const more = ok ? await plan(env, day, doc, sources, min > OPEN + 5) : {};
      await env.DB.prepare(`INSERT INTO days (day, state, file, sig, made, tried, more) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)
        ON CONFLICT (day) DO UPDATE SET state = excluded.state, file = excluded.file, sig = excluded.sig, tried = excluded.tried, more = excluded.more`)
        .bind(day, state, doc ? doc.date : null, sig, made, now, JSON.stringify(more)).run();
      d = { quote: null, ...d, state, made };
    }
  }

  const told = await all(env, "SELECT code, price, dir, buzz FROM sent WHERE day = ?1", day);
  const was = (kind) => told.some((t) => t.code === "-" && t.dir === kind);
  if (d.state === "none") return "알림 칸 없는 파일";
  if (d.state !== "ok") {
    const kind = d.state === "old" ? "old" : "file";
    if (was(kind) || (kind === "file" && now - d.made < LATE)) return "쉬는 중";
    if ([...(await quote(["005930"], 0)).values()].some((q) => q.open && q.day === day)) await notice(env, day, now, kind, send);   // 휴장일에는 말하지 않는다
    return "쉬는 중";
  }

  const rows = await all(env, "SELECT * FROM watch WHERE day = ?1", day);
  if (!rows.length) return "볼 가격 없음";
  const got = await quote([...new Set(rows.map((w) => w.code))], min);
  if (!got.size) {
    if (now - (d.quote || d.made) > LATE && !was("lost")) await notice(env, day, now, "lost", send);
    return "현재가 못 받음";
  }
  const live = rows.filter((w) => { const q = got.get(w.code); return q && q.open && q.day === day; });
  const done = new Set(told.map((t) => `${t.code}|${t.price}|${t.dir}`));
  const hits = live.filter((w) => !done.has(`${w.code}|${w.price}|${w.dir}`) && touched(w, got.get(w.code)));

  // 장중에 담은 종목이 이미 지나간 자리는 적기만 한다. 하루 한도를 넘은 것도 적기만 한다.
  const loud = hits.filter((w) => !w.fresh), used = new Set(told.map((t) => t.buzz).filter(Boolean)).size;
  const one = loud.length > BUNDLE || used + loud.length > MAX_BUZZ;
  const put = hits.map((w) => ({ code: w.code, price: w.price, dir: w.dir, px: got.get(w.code).c, name: w.name, say: w.say,
    buzz: w.fresh || used >= MAX_BUZZ ? null : one ? `${now}` : `${now}-${loud.indexOf(w)}` }));
  // 먼저 적고, 이번에 새로 적힌 것만 보낸다: 실행이 겹쳐도 두 번 울리지 않는다
  const res = await env.DB.batch([
    env.DB.prepare("UPDATE days SET quote = ?2 WHERE day = ?1").bind(day, now),
    env.DB.prepare("UPDATE watch SET fresh = 0 WHERE day = ?1 AND fresh = 1 AND code IN (SELECT value FROM json_each(?2))").bind(day, JSON.stringify([...new Set(live.map((w) => w.code))])),
    env.DB.prepare(`INSERT OR IGNORE INTO sent (day, code, price, dir, at, px, name, say, buzz)
      SELECT ?1, value ->> 'code', value ->> 'price', value ->> 'dir', ?3, value ->> 'px', value ->> 'name', value ->> 'say', value ->> 'buzz' FROM json_each(?2) WHERE true
      RETURNING code, price, dir, buzz`).bind(day, JSON.stringify(put), now),
  ]);
  const wrote = new Set(res[2].results.filter((r) => r.buzz).map((r) => `${r.code}|${r.price}|${r.dir}`));
  const out = loud.filter((w) => wrote.has(`${w.code}|${w.price}|${w.dir}`));
  if (!out.length) return `${rows.length}줄 봄`;

  await send(one && out.length > 1 ? [bundle(out)] : out.map((w) => single(w, got.get(w.code))));
  const buzzes = used + (one ? 1 : out.length);
  if (buzzes >= MAX_BUZZ && !was("cap")) await notice(env, day, now, "cap", send);
  return `${out.length}개 알림`;
}

function single(w, q) {
  const gap = w.dir === "up" ? q.o > w.price && "시가부터 위 · " : q.o <= w.price && "시가부터 아래 · ", rate = (q.c / q.prev - 1) * 100;
  return { title: `${w.name} ${w.say}`, body: `${gap || ""}지금 ${won(q.c)} (${rate < 0 ? "−" : "+"}${Math.abs(rate).toFixed(1)}%) · ${w.src}`, url: CHART + w.code, tag: `${w.code}-${w.price}-${w.dir}` };
}

function bundle(list) {
  const n = new Set(list.map((w) => w.code)).size, show = list.slice(0, 6).map((w) => `${w.name} ${w.say}`);
  return { title: `${n}종목이 자리에 닿음`, body: show.join("\n") + (list.length > 6 ? `\n외 ${list.length - 6}개` : ""), url: HOME, tag: "many" };
}

// 화면에 보여 줄 것: 가장 최근에 돈 날의 상태, 보는 가격, 닿은 기록
export async function today(env) {
  const d = await env.DB.prepare("SELECT day, state, file, quote, more FROM days ORDER BY day DESC LIMIT 1").first();
  if (!d) return { day: null };
  const [w, s] = await env.DB.batch([
    env.DB.prepare("SELECT code, name, price, dir, say, src FROM watch WHERE day = ?1 ORDER BY src DESC, name, price DESC").bind(d.day),
    env.DB.prepare("SELECT code, name, price, dir, say, at, px, buzz IS NOT NULL AS rang FROM sent WHERE day = ?1 ORDER BY at DESC, name").bind(d.day),
  ]);
  return { ...d, more: JSON.parse(d.more), watch: w.results, sent: s.results.map((x) => ({ ...x, rang: !!x.rang })) };
}
