-- 폰 알림 (docs/specs/alerts.md 2단계)
ALTER TABLE devices ADD COLUMN push TEXT;       -- 알림 받을 폰 주소 {endpoint, p256dh, auth}. 알림을 끄거나 만료되면 비움
ALTER TABLE devices ADD COLUMN dead TEXT;       -- 만료됐다고 들은 주소. 같은 주소로 다시 등록하면 새로 받으라고 답함
ALTER TABLE devices ADD COLUMN last TEXT;       -- 마지막으로 보낸 결과: ok / gone / fail 403 …
