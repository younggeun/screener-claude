// 예약 실행: 10분마다 Render 깨우기, 평일 18:10 KST 야간 스캔 실행 요청 (19:10 예비),
// 평일 15:40·15:50 KST 정규장 봉 저장 요청 (16:00부터 애프터마켓 가격이 섞임. 10분 예약 안에서 시각으로 고름).
// 차트(Chart 저장소)의 시세 갱신도 같은 식으로 부름: GitHub 예약이 7~11시간씩 늦어서. 무료 크론 5개를 이미 다 써서 새 예약을 더하지 않는다.
// GitHub 호출은 정해진 워크플로 세 개의 workflow_dispatch(POST) 뿐.

async function ping(env) {
  const r = await fetch(env.RENDER_HEALTH, { cf: { cacheTtl: 0 } });
  console.log(`healthz ${r.status}`);
}

async function dispatch(env, workflow, inputs, repo = env.GH_REPO) {
  if (!env.GH_DISPATCH_TOKEN) { console.log("GH_DISPATCH_TOKEN 없음 → 건너뜀"); return; }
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
}

// 평일 15:40·15:50 KST (06:40·06:50 UTC)
function snapTime(ms) {
  const d = new Date(ms), w = d.getUTCDay();
  return w >= 1 && w <= 5 && d.getUTCHours() === 6 && [40, 50].includes(d.getUTCMinutes());
}

// 차트 갱신: 평일 16:20·17:40·20:30 KST (국장 마감 뒤, 먼저 된 것이 있으면 차트 쪽이 종목을 다시 받지 않음), 화~토 07:20 KST (미장 마감 뒤).
// UTC 로는 모두 월~금이다
const CHART = ["7:20", "8:40", "11:30", "22:20"];
function chartTime(ms) {
  const d = new Date(ms), w = d.getUTCDay();
  return w >= 1 && w <= 5 && CHART.includes(`${d.getUTCHours()}:${d.getUTCMinutes()}`);
}

export default {
  async scheduled(event, env, ctx) {
    if (event.cron.startsWith("10 ")) {
      // auto: 오늘 결과가 이미 있으면 스캔이 스스로 건너뜀. 18:10 본 요청, 19:10 예비
      ctx.waitUntil(dispatch(env, env.GH_WORKFLOW, { auto: "true" }));
      return;
    }
    ctx.waitUntil(ping(env));
    if (snapTime(event.scheduledTime)) ctx.waitUntil(dispatch(env, env.GH_SNAP, {}));
    if (chartTime(event.scheduledTime)) ctx.waitUntil(dispatch(env, env.GH_CHART, { auto: "true" }, env.GH_CHART_REPO));
  },
};
