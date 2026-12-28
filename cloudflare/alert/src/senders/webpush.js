// 웹 푸시로 보내기 (RFC 8291 잠그기, RFC 8292 서명). 보내는 쪽은 이 모양만 지키면 된다:
//   send(env, 주소, {title, body, url, tag, ttl}) → "ok" / "gone"(만료) / "fail 까닭"
// 본문은 아이폰 iOS 18.4 부터 sw.js 없이도 뜨는 모양(web_push: 8030)이고, 그보다 옛것은 docs/sw.js 가 같은 칸을 읽어 띄운다.

const text = new TextEncoder();
export const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
export const unb64 = (s) => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
const join = (...parts) => {
  const all = parts.map((p) => (typeof p === "string" ? text.encode(p) : new Uint8Array(p)));
  const out = new Uint8Array(all.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of all) { out.set(p, at); at += p.length; }
  return out;
};
const hmac = async (key, data) => crypto.subtle.sign("HMAC", await crypto.subtle.importKey("raw", key, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]), data);
const CURVE = { name: "ECDH", namedCurve: "P-256" };

// fixed 는 시험에서만: 표준 문서의 예시 값과 맞춰 볼 때
export async function encrypt(plain, sub, fixed) {
  const salt = fixed ? fixed.salt : crypto.getRandomValues(new Uint8Array(16));
  let mine, open;
  if (fixed) { mine = await crypto.subtle.importKey("jwk", fixed.jwk, CURVE, true, ["deriveBits"]); open = join([4], unb64(fixed.jwk.x), unb64(fixed.jwk.y)); }
  else { const pair = await crypto.subtle.generateKey(CURVE, true, ["deriveBits"]); mine = pair.privateKey; open = new Uint8Array(await crypto.subtle.exportKey("raw", pair.publicKey)); }
  const theirs = unb64(sub.p256dh);
  const secret = await crypto.subtle.deriveBits({ name: "ECDH", public: await crypto.subtle.importKey("raw", theirs, CURVE, false, []) }, mine, 256);
  const ikm = await hmac(await hmac(unb64(sub.auth), secret), join("WebPush: info\0", theirs, open, [1]));
  const prk = await hmac(salt, ikm);
  const cek = (await hmac(prk, join("Content-Encoding: aes128gcm\0", [1]))).slice(0, 16);
  const iv = (await hmac(prk, join("Content-Encoding: nonce\0", [1]))).slice(0, 12);
  const locked = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, await crypto.subtle.importKey("raw", cek, "AES-GCM", false, ["encrypt"]), join(plain, [2]));
  return join(salt, [0, 0, 16, 0], [open.length], open, locked);
}

export function publicKey(env) {
  const { x, y } = JSON.parse(env.VAPID_JWK);
  return b64(join([4], unb64(x), unb64(y)));
}

const signed = new Map();   // 애플은 서명을 한 시간에 한 번보다 자주 바꾸지 말라고 한다
async function sign(env, aud) {
  const now = Math.floor(Date.now() / 1000), id = env.VAPID_JWK + aud, old = signed.get(id);
  if (old && old.exp - now > 6 * 3600) return old.value;
  const { kty, crv, x, y, d } = JSON.parse(env.VAPID_JWK), exp = now + 12 * 3600;
  const key = await crypto.subtle.importKey("jwk", { kty, crv, x, y, d }, { name: "ECDSA", namedCurve: "P-256" }, false, ["sign"]);
  const head = b64(text.encode('{"typ":"JWT","alg":"ES256"}')) + "." + b64(text.encode(JSON.stringify({ aud, exp, sub: "https://screener-claude.pages.dev" })));
  const value = `vapid t=${head}.${b64(await crypto.subtle.sign({ name: "ECDSA", hash: "SHA-256" }, key, text.encode(head)))}, k=${publicKey(env)}`;
  signed.set(id, { exp, value });
  return value;
}

export async function send(env, sub, note, go = fetch) {
  const { title, body = "", url, tag, ttl = 600 } = note;
  const plain = text.encode(JSON.stringify({ web_push: 8030, notification: { title, body, navigate: url, lang: "ko", ...(tag ? { tag } : {}) } }));
  let r;
  try {
    r = await go(sub.endpoint, { method: "POST", body: await encrypt(plain, sub), headers: {
      authorization: await sign(env, new URL(sub.endpoint).origin), "content-encoding": "aes128gcm", "content-type": "application/octet-stream", ttl: String(ttl), urgency: "high",
    } });
  } catch { return "fail net"; }
  if (r.ok) return "ok";
  return r.status === 404 || r.status === 410 ? "gone" : "fail " + r.status;
}
