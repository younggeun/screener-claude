// 사이트 문지기 (Cloudflare Pages). 배포 폴더 맨 위에 놓으면 모든 요청이 여기를 거친다.
//   사람: MY 연동 열쇠(ALERT_KEY)를 한 번 넣으면 기기 열쇠를 받아 쿠키로 둔다. 이미 연동한 기기는 그 열쇠로 저절로 들어온다.
//         맞는 열쇠인지는 screener-alert 서버에 묻는다. MY 에서 기기를 끊으면 늦어도 10분 안에 여기도 막힌다.
//   기계: "Authorization: Bearer 열쇠". GPT_KEY (GPT 쪽), SITE_KEY (우리 서버·위젯). 읽기만 되고 MY 와는 상관없다. 비밀값이 없으면 안 통한다.
//   열린 곳: OPEN. 열쇠는 로그·주소에 남기지 않는다.
const ALERT = "https://screener-alert.screener-83c803.workers.dev", SITE = "https://screener-claude.pages.dev";
const OPEN = /^\/(levels\/[^/]+\.json|icons\/[^/]+|manifest\.webmanifest|favicon\.ico|robots\.txt)$/;   // levels 는 차트 페이지가 읽는다
const DEVICE = /^[0-9a-f]{12}\.[0-9a-f]{64}$/, KEEP = 10 * 60000, YEAR = 34560000;
const seen = new Map();   // 확인한 기기 열쇠의 해시 → 언제까지 믿을지

const hash = async (s) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(s)))].map((b) => b.toString(16).padStart(2, "0")).join("");
const cookie = (v, age) => `gate=${v}; Path=/; Max-Age=${age}; Secure; HttpOnly; SameSite=Lax`;
const json = (status, body, more = {}) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...more } });
const ask = (path, init = {}) => fetch(ALERT + path, { ...init, headers: { origin: SITE, "content-type": "application/json", ...init.headers }, signal: AbortSignal.timeout(8000) });

/* true 맞음 · false 틀림 · null 서버에 못 물어봄 */
async function device(token) {
  if (!DEVICE.test(token || "")) return false;
  const h = await hash(token), now = Date.now();
  if (seen.get(h) > now) return true;
  try {
    const r = await ask("/v1/devices", { headers: { authorization: "Bearer " + token } });
    if (r.status === 401) { seen.delete(h); return false; }
    if (!r.ok) return null;
    if (seen.size > 200) seen.clear();
    seen.set(h, now + KEEP);
    return true;
  } catch { return null; }
}

async function machine(token, env) {
  const h = await hash(token);
  for (const k of [env.GPT_KEY, env.SITE_KEY]) if (k && k.trim().length >= 20 && (await hash(k.trim())) === h) return true;
  return false;
}

/* 들어가기. {key, name} 새 연동 · {token} 이미 연동한 기기 */
async function enter(req) {
  if (req.headers.get("origin") !== new URL(req.url).origin) return json(403, { error: "site" });
  const b = await req.json().catch(() => null);
  if (!b || typeof b !== "object") return json(400, { error: "net" });
  if (b.token) {
    const ok = await device(String(b.token));
    return ok ? json(200, { ok }, { "set-cookie": cookie(b.token, YEAR) }) : json(ok === null ? 502 : 401, { error: ok === null ? "net" : "out" });
  }
  let r;
  try { r = await ask("/v1/devices", { method: "POST", body: JSON.stringify({ key: String(b.key || ""), name: String(b.name || "") }) }); } catch { return json(502, { error: "net" }); }
  if (!r.ok) return json(r.status, { error: { 401: "key", 409: "full", 429: "wait", 503: "off" }[r.status] || "net" });
  const d = await r.json();
  return json(200, { id: d.id, key: d.key }, { "set-cookie": cookie(d.id + "." + d.key, YEAR) });
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url), path = url.pathname;
    if (path === "/_in") return req.method === "POST" ? enter(req) : json(405, { error: "net" });
    if (req.method !== "GET" && req.method !== "HEAD") return json(405, { error: "net" });
    if (OPEN.test(path)) return env.ASSETS.fetch(req);
    const bearer = /^Bearer (\S+)$/.exec(req.headers.get("authorization") || ""), mine = /(?:^|;\s*)gate=([^;]+)/.exec(req.headers.get("cookie") || "");
    let ok = false;
    if (bearer) ok = (await machine(bearer[1], env)) || (await device(bearer[1]));
    else if (mine) ok = await device(mine[1]);
    if (ok) {
      const r = await env.ASSETS.fetch(req), h = new Headers(r.headers);
      h.set("cache-control", "private, no-cache"); h.set("x-robots-tag", "noindex");
      if (mine && !bearer && (h.get("content-type") || "").includes("text/html")) h.append("set-cookie", cookie(mine[1], YEAR));   // 쓸 때마다 기한을 늘림
      return new Response(r.body, { status: r.status, headers: h });
    }
    if ((req.headers.get("accept") || "").includes("text/html"))
      return new Response(req.method === "HEAD" ? null : page(ok === null), { status: ok === null ? 503 : 401, headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-robots-tag": "noindex", "x-frame-options": "DENY" } });
    return json(ok === null ? 503 : 401, { error: ok === null ? "잠시 뒤 다시" : "열쇠가 필요함" });
  },
};

const page = (down) => `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="robots" content="noindex"><title>국장 스캔</title>
<link rel="apple-touch-icon" href="/icons/icon-180.png"><link rel="icon" href="/icons/icon.svg"><link rel="manifest" href="/manifest.webmanifest">
<style>:root{color-scheme:light dark;--bg:#F2F4F6;--sf:#fff;--ink:#191F28;--mu:#4E5968;--ln:#D1D6DB;--w:#B45F00}@media(prefers-color-scheme:dark){:root{--bg:#101114;--sf:#1C1D22;--ink:#F2F4F6;--mu:#B0B8C1;--ln:#3A3D45;--w:#F0A645}}
*{box-sizing:border-box}body{margin:0;min-height:100dvh;display:grid;align-content:center;background:var(--bg);color:var(--ink);font:16px/1.5 -apple-system,"Apple SD Gothic Neo",Pretendard,sans-serif;padding:24px}
main{width:100%;max-width:360px;margin:0 auto}h1{font-size:24px;line-height:1.3;margin:0 0 6px;letter-spacing:-.02em}p{margin:0 0 20px;color:var(--mu)}
input,button{width:100%;height:52px;border-radius:14px;font:inherit}input{border:1px solid var(--ln);background:var(--sf);color:var(--ink);padding:0 16px;margin-bottom:10px}button{border:0;background:var(--ink);color:var(--bg);font-weight:700}button:disabled{opacity:.5}input:focus-visible,button:focus-visible{outline:2px solid var(--ink);outline-offset:2px}
#e{min-height:24px;margin:12px 0 0;color:var(--w)}[hidden]{display:none}</style></head><body><main>
<h1>국장 스캔</h1><p id="t">${down ? "확인하는 서버에 잠시 닿지 않아요. 조금 뒤 새로 고쳐 주세요." : "MY 연동 열쇠를 한 번만 넣으면 돼요."}</p>
<form id="f"${down ? " hidden" : ""}><input name="username" value="국장 스캔" autocomplete="username" hidden><input id="k" type="password" autocomplete="current-password" aria-label="연동 열쇠" placeholder="연동 열쇠" required><button>들어가기</button></form><p id="e" role="alert"></p></main>
<script>
const $=i=>document.getElementById(i),REAL=location.origin==='${SITE}',SAY={key:'열쇠가 맞지 않아요.',wait:'여러 번 틀려서 잠시 막았어요. 10분쯤 뒤에 다시 해 주세요.',full:'연동한 기기가 너무 많아요. MY 에서 안 쓰는 기기를 끊어 주세요.',off:'서버에 연동 열쇠가 아직 없어요.'};
const send=async b=>{const r=await fetch('/_in',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(b)});const x=await r.json();if(!r.ok)throw x.error;return x};
const store=(k,v)=>{try{return v===undefined?localStorage.getItem(k):localStorage.setItem(k,v)}catch(e){return null}};
const name=(REAL?'':'시험 · ')+(/iPhone/.test(navigator.userAgent)?'아이폰':/Android/.test(navigator.userAgent)?'안드로이드':/Macintosh/.test(navigator.userAgent)&&navigator.maxTouchPoints>1?'아이패드':'PC')+(navigator.standalone===true||matchMedia('(display-mode: standalone)').matches?' 홈 화면 앱':'');
/* 이미 MY 를 연동한 기기면 묻지 않고 들어간다. 되풀이되지 않게 한 번만 */
(async()=>{let a=null;try{a=JSON.parse(store('mylink'))}catch(e){}
 if(${down ? "true" : "false"}||!a||!a.id||!a.key||sessionStorage.gate)return;sessionStorage.gate=1;$('f').hidden=true;$('t').textContent='들어가는 중…';
 try{await send({token:a.id+'.'+a.key});location.reload()}catch(e){$('f').hidden=false;$('t').textContent='MY 연동 열쇠를 한 번만 넣으면 돼요.'}})();
$('f').onsubmit=async v=>{v.preventDefault();const b=$('f').querySelector('button');b.disabled=true;$('e').textContent='';
 try{const d=await send({key:$('k').value.trim(),name});if(REAL)store('mylink',JSON.stringify(d));location.reload()}
 catch(e){$('e').textContent=SAY[e]||'서버에 연결하지 못했어요. 잠시 뒤 다시 해 주세요.';b.disabled=false}};
</script></body></html>`;
