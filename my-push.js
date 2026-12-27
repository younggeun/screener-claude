/* 폰 알림 켜기 (화면 쪽). 받는 것은 sw.js, 서버는 cloudflare/alert/. 규칙은 docs/specs/alerts.md 5번
   o = {store, nav, Notification, PushManager, home(홈 화면 앱인가), linked(), call(방법, 주소, 내용)} */
(function (root) {
  const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const unb64 = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));

  function client(o) {
    const able = !!(o.nav.serviceWorker && o.PushManager && o.Notification);
    const ios = /iPhone|iPad/.test(o.nav.userAgent) || (/Macintosh/.test(o.nav.userAgent) && o.nav.maxTouchPoints > 1);
    const flag = () => { try { return o.store.getItem('mypush') === '1'; } catch (e) { return false; } };
    const mark = (on) => { try { on ? o.store.setItem('mypush', '1') : o.store.removeItem('mypush'); } catch (e) { /* 저장 공간이 막힌 창 */ } };
    let key = '';

    /* home(아이폰 사파리: 홈 화면에 추가해야 함) / none(안 되는 브라우저) / blocked(설정에서 막음) / on / off */
    function where() {
      if (!able) return ios && !o.home ? 'home' : 'none';
      if (o.Notification.permission === 'denied') return 'blocked';
      return flag() && o.Notification.permission === 'granted' ? 'on' : 'off';
    }

    const ready = async () => { if (!key) key = (await o.call('GET', '/v1/push')).key; };
    async function manager() { await o.nav.serviceWorker.register('sw.js'); return (await o.nav.serviceWorker.ready).pushManager; }

    async function register() {
      const pm = await manager();
      let sub = await pm.getSubscription();
      const fresh = async () => { if (sub) await sub.unsubscribe(); sub = await pm.subscribe({ userVisibleOnly: true, applicationServerKey: unb64(key) }); };
      const mine = sub && sub.options && sub.options.applicationServerKey;
      if (!sub || (mine && b64(mine) !== key)) await fresh();
      try { await o.call('PUT', '/v1/push', sub.toJSON()); }
      catch (e) { if (e.status !== 409) throw e; await fresh(); await o.call('PUT', '/v1/push', sub.toJSON()); }   // 409: 만료된 주소
    }

    /* 버튼을 누른 그 순간에 허락부터 물어야 아이폰이 물음 창을 띄운다. 그래서 열쇠는 미리 받아 둔다(ready) */
    async function on() {
      const p = await o.Notification.requestPermission();
      if (p !== 'granted') return where();
      await ready(); await register(); mark(true);
      return where();
    }

    /* 앱을 열 때: 켜 둔 기기만 조용히 다시 등록한다 (주소가 바뀌거나 만료됐을 수 있음) */
    async function keep() { if (where() === 'on' && o.linked()) { await ready(); await register(); } }

    async function off(local) {
      mark(false);
      const s = able && (await (await manager()).getSubscription());
      if (s) await s.unsubscribe();   // 서버에 못 닿아도 이걸로 안 온다 (서버는 다음에 만료로 안다)
      if (!local) await o.call('DELETE', '/v1/push').catch(() => {});
    }
    return { where, ready, on, off, keep, test: (wait) => o.call('POST', '/v1/push/test', { wait }) };
  }

  const api = { client };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.MyPush = api;
})(typeof self !== 'undefined' ? self : this);
