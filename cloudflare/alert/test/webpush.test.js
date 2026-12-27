// 웹 푸시 암호화와 보내기. 표준 문서(RFC 8291 부록 A)의 값으로 맞춰 본다.
import test from "node:test";
import assert from "node:assert/strict";
import { b64, encrypt, publicKey, send, unb64 } from "../src/senders/webpush.js";
import { rfc } from "./rfc8291.js";

const phone = async () => {
  const k = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
  return { keys: k, sub: { endpoint: "https://web.push.apple.com/abc", p256dh: b64(await crypto.subtle.exportKey("raw", k.publicKey)), auth: b64(crypto.getRandomValues(new Uint8Array(16))) } };
};
const vapid = async () => {
  const k = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
  return { JWK: JSON.stringify(await crypto.subtle.exportKey("jwk", k.privateKey)), pub: k.publicKey };
};
const hmac = async (key, data) => new Uint8Array(await crypto.subtle.sign("HMAC", await crypto.subtle.importKey("raw", key, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]), data));
const cat = (...a) => Buffer.concat(a.map((x) => (typeof x === "string" ? Buffer.from(x) : Buffer.from(x))));

// 폰이 하는 일: 받은 것을 푼다
async function open(body, { keys, sub }) {
  const salt = body.slice(0, 16), as = body.slice(21, 86);
  const secret = await crypto.subtle.deriveBits({ name: "ECDH", public: await crypto.subtle.importKey("raw", as, { name: "ECDH", namedCurve: "P-256" }, false, []) }, keys.privateKey, 256);
  const ikm = await hmac(await hmac(unb64(sub.auth), secret), cat("WebPush: info\0", unb64(sub.p256dh), as, "\x01"));
  const prk = await hmac(salt, ikm);
  const cek = (await hmac(prk, cat("Content-Encoding: aes128gcm\0\x01"))).slice(0, 16), iv = (await hmac(prk, cat("Content-Encoding: nonce\0\x01"))).slice(0, 12);
  const out = new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv }, await crypto.subtle.importKey("raw", cek, "AES-GCM", false, ["decrypt"]), body.slice(86)));
  assert.equal(out.at(-1), 2);
  return Buffer.from(out.slice(0, -1)).toString();
}

test("RFC 8291 부록 A 와 한 글자도 다르지 않다", async () => {
  assert.equal(b64(await encrypt(unb64(rfc.plain), { p256dh: rfc.uaPublic, auth: rfc.auth }, { salt: unb64(rfc.salt), jwk: rfc.asJwk })), rfc.body);
});

test("보낸 것을 폰이 풀면 원래 글이고, 보낼 때마다 다르게 잠근다", async () => {
  const p = await phone(), note = new TextEncoder().encode("코스맥스 돌파선 361,000 넘음");
  const a = await encrypt(note, p.sub), b = await encrypt(note, p.sub);
  assert.equal(await open(a, p), "코스맥스 돌파선 361,000 넘음");
  assert.notEqual(b64(a), b64(b));
});

test("요청 모양: 주소·머리글·서명·본문", async () => {
  const p = await phone(), v = await vapid(); let got;
  const r = await send({ VAPID_JWK: v.JWK }, p.sub, { title: "제목", body: "내용", url: "https://younggeun.github.io/Chart/stock/#005930", tag: "t" },
    async (url, o) => { got = { url, ...o }; return new Response(null, { status: 201 }); });
  assert.equal(r, "ok");
  assert.equal(got.url, p.sub.endpoint);
  assert.equal(got.method, "POST");
  assert.equal(got.headers["content-encoding"], "aes128gcm");
  assert.equal(got.headers.urgency, "high");
  assert.ok(Number(got.headers.ttl) > 0);
  const [, jwt, k] = /^vapid t=([^,]+), k=(.+)$/.exec(got.headers.authorization);
  assert.equal(k, publicKey({ VAPID_JWK: v.JWK }));
  assert.equal(unb64(k).length, 65);
  const [h, c, s] = jwt.split("."), claims = JSON.parse(Buffer.from(c, "base64url"));
  assert.deepEqual(JSON.parse(Buffer.from(h, "base64url")), { typ: "JWT", alg: "ES256" });
  assert.equal(claims.aud, "https://web.push.apple.com");
  assert.match(claims.sub, /^https:\/\//);
  const left = claims.exp - Date.now() / 1000;
  assert.ok(left > 3600 && left < 86400);
  assert.ok(await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, v.pub, unb64(s), new TextEncoder().encode(h + "." + c)));
  const seen = JSON.parse(await open(got.body, p));
  assert.equal(seen.web_push, 8030);
  assert.deepEqual([seen.notification.title, seen.notification.body, seen.notification.navigate, seen.notification.tag], ["제목", "내용", "https://younggeun.github.io/Chart/stock/#005930", "t"]);
});

test("서명은 한 시간 안에 다시 만들지 않는다 (애플 규칙)", async () => {
  const p = await phone(), v = await vapid(), seen = [];
  for (let i = 0; i < 2; i++) await send({ VAPID_JWK: v.JWK }, p.sub, { title: "a", url: "https://x.example/" }, async (u, o) => { seen.push(o.headers.authorization); return new Response(null, { status: 201 }); });
  assert.equal(seen[0], seen[1]);
});

test("답을 구분한다: 404·410 은 만료, 그 밖은 실패", async () => {
  const p = await phone(), v = await vapid();
  const as = (f) => send({ VAPID_JWK: v.JWK }, p.sub, { title: "a", url: "https://x.example/" }, f);
  for (const s of [404, 410]) assert.equal(await as(async () => new Response(null, { status: s })), "gone");
  assert.equal(await as(async () => new Response("{}", { status: 403 })), "fail 403");
  assert.equal(await as(async () => { throw new TypeError("x"); }), "fail net");
});
