// 떠 있는 Worker(wrangler dev)에 실제로 붙어 보는 확인. node test/smoke.mjs http://127.0.0.1:8787 열쇠
const [base, key] = process.argv.slice(2), origin = "https://screener-claude.pages.dev";
const call = async (method, path, body, auth, from = origin) => {
  const r = await fetch(base + path, { method, headers: { origin: from, "content-type": "application/json", ...(auth ? { authorization: "Bearer " + auth } : {}) }, body: body && JSON.stringify(body) });
  return { status: r.status, body: await r.json() };
};
const must = (name, ok) => { console.log(`${ok ? "ok" : "실패"} - ${name}`); if (!ok) process.exitCode = 1; };
const link = async (name) => { const r = await call("POST", "/v1/devices", { key, name }); return r.body.id + "." + r.body.key; };

for (let i = 0; ; i++) { try { await fetch(base); break; } catch (e) { if (i > 60) throw e; await new Promise((r) => setTimeout(r, 1000)); } }
must("다른 사이트는 거절", (await call("POST", "/v1/stars", { rows: [] }, null, "https://evil.example")).status === 403);
must("틀린 열쇠는 거절", (await call("POST", "/v1/devices", { key: "wrong", name: "x" })).status === 401);
const a = await link("하나"), b = await link("둘"), row = { code: "005930", name: "삼성전자", added: "2026-12-24", px: 71000.5, st: "P", t: 1000 };
must("담기", JSON.stringify((await call("POST", "/v1/stars", { rows: [row] }, a)).body.rows) === JSON.stringify([{ code: row.code, name: row.name, added: row.added, px: row.px, st: row.st, t: row.t }]));
must("다른 기기에서 보임", (await call("POST", "/v1/stars", { rows: [] }, b)).body.rows.length === 1);
await call("POST", "/v1/stars", { rows: [{ ...row, t: 2000, rm: "2026-12-28" }] }, b);
must("빼면 옛 줄이 와도 안 살아남", (await call("POST", "/v1/stars", { rows: [row] }, a)).body.rows[0].rm === "2026-12-28");
const chart = "https://younggeun.github.io", notes = (rows, auth = a, from = chart) => call("POST", "/v1/notes", { rows }, auth, from), note = { id: "smoke0000001", code: "fut:xyz:SMSN", m: "예시 메모 🚀", made: 1000, at: 5000, p: 70000.5, rm: 0, t: 1000 };
must("메모: 차트에서 쓰면 스크리너에서 보임", (await notes([note])).status === 200 && JSON.stringify((await notes([], b, origin)).body.rows) === JSON.stringify([note]));
must("메모: 지우면 글이 비고 옛 줄이 와도 안 살아남", (await notes([{ ...note, rm: 1, t: 2000 }], b, origin)).status === 200 && JSON.stringify((await notes([note])).body.rows) === JSON.stringify([{ ...note, m: "", at: 0, p: null, rm: 1, t: 2000 }]));
must("메모: 되돌리기", (await notes([{ ...note, t: 3000 }])).body.rows[0].m === note.m);
must("메모: 연동 안 된 기기와 다른 사이트는 거절", (await notes([], null)).status === 401 && (await notes([], a, "https://evil.example")).status === 403);
const many = Array.from({ length: 3000 }, (_, i) => ({ ...note, id: "m" + String(i).padStart(23, "0"), m: "가".repeat(80), made: 2000 + i }));
must("메모: 한글로 꽉 찬 3000줄", (await notes(many)).body.rows?.length === 3001);
must("알림 열쇠", /^B[\w-]{86}$/.test((await call("GET", "/v1/push", null, a)).body.key));
const push = (endpoint) => call("PUT", "/v1/push", { endpoint, keys: { p256dh: "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", auth: "BTBZMqHH6r4Tts7J_aSIgg" } }, a);
must("폰 주소 등록", (await push("https://web.push.apple.com/test-only")).status === 200 && (await push("https://evil.example/x")).status === 400);
must("등록 표시", (await call("GET", "/v1/devices", null, a)).body.devices.some((d) => d.me && d.push));
must("가격 감시 기록", (await call("GET", "/v1/watch", null, a)).body.day === null);
must("묶음 켜기", (await call("PUT", "/v1/groups", { hold: true }, a)).body.groups.hold === true);
must("알림 끄기", (await call("DELETE", "/v1/push", null, a)).status === 200 && (await call("POST", "/v1/push/test", { wait: 0 }, a)).status === 409);
must("시장 수급은 연동 없이, 아직 비어 있음", (await call("GET", "/v1/market")).body.date === null);
const devs = (await call("GET", "/v1/devices", null, a)).body.devices;
must("기기 목록", devs.length === 2);
must("끊기", (await call("DELETE", "/v1/devices/" + b.split(".")[0], null, a)).status === 200 && (await call("GET", "/v1/devices", null, b)).status === 401);
