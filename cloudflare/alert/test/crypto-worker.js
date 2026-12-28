// 진짜 Worker 실행기에서 알림 잠그기가 표준 문서의 예시와 같은지 (GitHub 에서만 띄움)
import { b64, encrypt, unb64 } from "../src/senders/webpush.js";
import { rfc } from "./rfc8291.js";
export default {
  async fetch() {
    const fixed = b64(await encrypt(unb64(rfc.plain), { p256dh: rfc.uaPublic, auth: rfc.auth }, { salt: unb64(rfc.salt), jwk: rfc.asJwk }));
    await encrypt(unb64(rfc.plain), { p256dh: rfc.uaPublic, auth: rfc.auth });   // 열쇠를 새로 만드는 길도
    return new Response(fixed === rfc.body ? "같음" : "다름");
  },
};
