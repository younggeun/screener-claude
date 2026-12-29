// 예약 실행: 10분마다 Render 깨우기, 평일 18:10 KST 야간 스캔 실행 요청 (19:10 예비),
// 평일 15:40·15:50 KST 정규장 봉 저장 요청 (16:00부터 애프터마켓 가격이 섞임. 10분 예약 안에서 시각으로 고름).
// 평일 10:30·13:00·14:50 KST 장중 화면 요청 (이것도 10분 예약 안에서 고름).
// 장중 화면 '새로 받기' 버튼: 알림 Worker(screener-alert)가 안에서 부르는 POST /look 하나만 받는다 (공개 주소 없음).
// GitHub 호출은 정해진 워크플로 세 개의 workflow_dispatch(POST) 뿐.

async function ping(env) {
  const r = await fetch(env.RENDER_HEALTH, { cf: { cacheTtl: 0 } });
  console.log(`healthz ${r.status}`);
}

async function dispatch(env, workflow, inputs) {
  if (!env.GH_DISPATCH_TOKEN) { console.log("GH_DISPATCH_TOKEN 없음 → 건너뜀"); return false; }
  const url = `https://api.github.com/repos/${env.GH_REPO}/actions/workflows/${workflow}/dispatches`;
  const r = await fetch(url, {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
      accept: "application/vnd.github+json",
      "x-github-api-version": "2022-11-28",
      "user-agent": "screener-cron-worker",
    },
    body: JSON.stringify({ ref: "main", inputs }),
  });
  console.log(`dispatch ${workflow} ${r.status}`);
  if (r.status !== 204) throw new Error(`dispatch ${workflow} ${r.status}: ${(await r.text()).slice(0, 200)}`);
  return true;
}

// 평일의 정해진 시각 (UTC, KST 는 +9시간)
export const SNAP = ["6:40", "6:50"];            // 15:40·15:50 KST
export const INTRADAY = ["1:30", "4:00", "5:50"]; // 10:30·13:00·14:50 KST
export function at(ms, times) {
  const d = new Date(ms), w = d.getUTCDay();
  return w >= 1 && w <= 5 && times.includes(`${d.getUTCHours()}:${String(d.getUTCMinutes()).padStart(2, "0")}`);
}

export default {
  async fetch(req, env) {
    if (req.method !== "POST" || new URL(req.url).pathname !== "/look") return new Response(null, { status: 404 });
    try { return new Response(null, { status: (await dispatch(env, env.GH_INTRADAY, {})) ? 204 : 503 }); }
    catch (e) { console.error(e.message); return new Response(null, { status: 502 }); }
  },
  async scheduled(event, env, ctx) {
    if (event.cron.startsWith("10 ")) {
      // auto: 오늘 결과가 이미 있으면 스캔이 스스로 건너뜀. 18:10 본 요청, 19:10 예비
      ctx.waitUntil(dispatch(env, env.GH_WORKFLOW, { auto: "true" }));
      return;
    }
    ctx.waitUntil(ping(env));
    if (at(event.scheduledTime, SNAP)) ctx.waitUntil(dispatch(env, env.GH_SNAP, {}));
    if (at(event.scheduledTime, INTRADAY)) ctx.waitUntil(dispatch(env, env.GH_INTRADAY, {}));
  },
};
