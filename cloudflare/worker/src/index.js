// 예약 실행: 10분마다 Render 깨우기, 평일 18:10 KST 야간 스캔 실행 요청 (19:10 예비),
// 평일 15:40·15:50 KST 정규장 봉 저장 요청 (16:00부터 애프터마켓 가격이 섞임. 10분 예약 안에서 시각으로 고름).
// GitHub 호출은 정해진 워크플로 두 개의 workflow_dispatch(POST) 뿐.

async function ping(env) {
  const r = await fetch(env.RENDER_HEALTH, { cf: { cacheTtl: 0 } });
  console.log(`healthz ${r.status}`);
}

async function dispatch(env, workflow, inputs) {
  if (!env.GH_DISPATCH_TOKEN) { console.log("GH_DISPATCH_TOKEN 없음 → 건너뜀"); return; }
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
}

// 평일 15:40·15:50 KST (06:40·06:50 UTC)
function snapTime(ms) {
  const d = new Date(ms), w = d.getUTCDay();
  return w >= 1 && w <= 5 && d.getUTCHours() === 6 && [40, 50].includes(d.getUTCMinutes());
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
  },
};
