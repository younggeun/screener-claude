// 예약 실행: 10분마다 Render 깨우기, 평일 18:10 KST 야간 스캔 실행 요청 (19:10 예비).
// GitHub 호출은 정해진 워크플로 한 개의 workflow_dispatch(POST) 하나뿐.

async function ping(env) {
  const r = await fetch(env.RENDER_HEALTH, { cf: { cacheTtl: 0 } });
  console.log(`healthz ${r.status}`);
}

async function dispatchScan(env) {
  if (!env.GH_DISPATCH_TOKEN) { console.log("GH_DISPATCH_TOKEN 없음 → 건너뜀"); return; }
  const url = `https://api.github.com/repos/${env.GH_REPO}/actions/workflows/${env.GH_WORKFLOW}/dispatches`;
  const r = await fetch(url, {
    method: "POST",
    headers: {
      authorization: `Bearer ${env.GH_DISPATCH_TOKEN}`,
      accept: "application/vnd.github+json",
      "x-github-api-version": "2022-11-28",
      "user-agent": "screener-cron-worker",
    },
    // auto: 오늘 결과가 이미 있으면 스캔이 스스로 건너뜀
    body: JSON.stringify({ ref: "main", inputs: { auto: "true" } }),
  });
  console.log(`dispatch ${r.status}`);
  if (r.status !== 204) throw new Error(`dispatch ${r.status}: ${(await r.text()).slice(0, 200)}`);
}

export default {
  async scheduled(event, env, ctx) {
    if (event.cron.startsWith("10 ")) ctx.waitUntil(dispatchScan(env));   // 18:10 본 요청, 19:10 예비
    else ctx.waitUntil(ping(env));
  },
};
