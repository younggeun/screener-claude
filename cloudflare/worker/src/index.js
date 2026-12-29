// 예약 실행: 10분마다 Render 깨우기, 평일 18:10 KST 야간 스캔 실행 요청 (19:10 예비),
// 평일 15:40·15:50 KST 정규장 봉 저장 요청 (16:00부터 애프터마켓 가격이 섞임. 10분 예약 안에서 시각으로 고름).
// 평일 10:30·13:00·14:50 KST 장중 화면 요청 (이것도 10분 예약 안에서 고름).
// 장중 화면 '새로 받기' 버튼: 알림 Worker(screener-alert)가 안에서 부르는 POST /look 하나만 받는다 (공개 주소 없음).
// 차트(Chart 저장소)의 시세 갱신도 같은 식으로 부름: GitHub 예약이 7~11시간씩 늦어서. 무료 크론 5개를 이미 다 써서 새 예약을 더하지 않는다.
// GitHub 호출은 정해진 워크플로 네 개의 workflow_dispatch(POST) 뿐.

async function ping(env) {
  const r = await fetch(env.RENDER_HEALTH, { cf: { cacheTtl: 0 } });
  console.log(`healthz ${r.status}`);
}

async function dispatch(env, workflow, inputs, repo = env.GH_REPO) {
  if (!env.GH_DISPATCH_TOKEN) { console.log("GH_DISPATCH_TOKEN 없음 → 건너뜀"); return false; }
  const url = `https://api.github.com/repos/${repo}/actions/workflows/${workflow}/dispatches`;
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

// 차트 갱신: 평일 16:20·17:40·20:30 KST (국장 마감 뒤, 먼저 된 것이 있으면 차트 쪽이 종목을 다시 받지 않음), 화~토 07:20 KST (미장 마감 뒤).
// UTC 로는 모두 월~금이다
export const CHART = ["7:20", "8:40", "11:30", "22:20"];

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
    if (at(event.scheduledTime, CHART)) ctx.waitUntil(dispatch(env, env.GH_CHART, { auto: "true" }, env.GH_CHART_REPO));
  },
};
