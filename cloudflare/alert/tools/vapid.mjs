// 알림 서명 열쇠를 하나 만들어 표준 출력으로만 내보낸다 (배포 작업이 바로 Worker 비밀값으로 넘김)
const k = await crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"]);
const { kty, crv, x, y, d } = await crypto.subtle.exportKey("jwk", k.privateKey);
process.stdout.write(JSON.stringify({ kty, crv, x, y, d }));
