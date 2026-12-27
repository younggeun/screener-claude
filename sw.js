/* 폰 알림을 받아 보여 주고, 누르면 그 주소를 연다. 보내는 쪽은 cloudflare/alert/src/senders/webpush.js
   화면이나 데이터를 저장해 두는 기능은 넣지 않는다 (옛날 스캔이 보일 수 있음). */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('push', (e) => {
  let n = {};
  try { n = e.data.json().notification || {}; } catch (x) { /* 비어 와도 꼭 보여 준다: 안 보여 주면 아이폰이 알림 허락을 거둔다 */ }
  e.waitUntil(self.registration.showNotification(n.title || '국장 스캔', { body: n.body || '', tag: n.tag, lang: 'ko', icon: 'icons/icon-192.png', data: { url: n.navigate || './' } }));
});
self.addEventListener('notificationclick', (e) => {
  e.notification.close();
  e.waitUntil(self.clients.openWindow((e.notification.data && e.notification.data.url) || './'));
});
