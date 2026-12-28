/* MY(★) 기기 연동. 규칙은 docs/specs/alerts.md 4번, 서버는 cloudflare/alert/.
   줄 하나 = 종목을 한 번 담은 기록 {code, name, added, px, st, t, rm}
     t  마지막으로 바꾼 때(밀리초)   rm  뺀 날. 뺀 줄도 남겨야 다른 기기에서 되살아나지 않는다
   기기에는 보이는 줄(mywl)과 나머지(myold)로 나눠 둔다. 화면(index.html)과 시험(cloudflare/alert/test)이 같이 쓴다. */
(function (root) {
  const key = (w) => w.code + '|' + w.added;
  // t 가 없던 옛 줄은 담은 날 0시로 본다
  const stamp = (w) => (w.t ? w : { ...w, t: Date.parse(w.added + 'T00:00:00+09:00') || 1 });
  const wins = (a, b) => a.t > b.t || (a.t === b.t && !!a.rm && !b.rm);
  const day = (t) => new Date(t + 324e5).toISOString().slice(0, 10);

  /* 같은 종목·같은 담은 날이면 늦게 바꾼 쪽이 이긴다. 때가 같으면 뺀 쪽. */
  function merge(a, b) {
    const m = new Map();
    for (const x of [...a, ...b]) { const w = stamp(x), o = m.get(key(w)); if (!o || wins(w, o)) m.set(key(w), w); }
    return [...m.values()];
  }

  /* 화면에 보일 줄: 종목마다 하나, 먼저 담은 것. 그 종목을 나중에 뺐으면 (잘못 누른 rm = added 는 말고) 안 보인다. */
  function view(rows) {
    const gone = new Map(), live = new Map(), rest = [];
    rows = rows.map(stamp);
    for (const w of rows) if (w.rm && w.rm !== w.added) gone.set(w.code, Math.max(gone.get(w.code) || 0, w.t));
    for (const w of rows) {
      const o = live.get(w.code);
      if (w.rm || (gone.get(w.code) || 0) > w.t) rest.push(w);
      else if (!o) live.set(w.code, w);
      else if (w.added < o.added) { rest.push(o); live.set(w.code, w); }
      else rest.push(w);
    }
    return { live: [...live.values()], rest };
  }

  function add(rows, w, now) {
    const t = Math.max(now, ...rows.filter((o) => o.code === w.code).map((o) => stamp(o).t + 1));
    const { rm, ...row } = w;
    return merge(rows, [{ ...row, t }]);
  }

  /* on = 뺀 날(마지막 스캔 날짜). 담은 날 바로 뺐거나 안 보이던 줄이면 rm = added 로 두어 기록 비교에서 빠지게 한다. */
  function remove(rows, code, on, now) {
    const seen = view(rows).live.find((w) => w.code === code);
    const t = Math.max(now, ...rows.filter((o) => o.code === code).map((o) => stamp(o).t + 1));
    return rows.map(stamp).map((w) => (w.code !== code || w.rm ? w
      : { ...w, t, rm: seen && key(seen) === key(w) && day(w.t) !== day(now) ? on : w.added }));
  }

  /* 기기 저장과 서버 맞추기. o = {url, site, here, store, fetch, name, changed(목록이 바뀌었나)}
     서버는 site 한 곳만 받는다. 다른 주소(옛 GitHub 주소, 미리보기)의 요청은 브라우저가 이유 없이 막으므로 부르기 전에 here 로 확인한다 */
  function client(o) {
    const away = !!o.site && o.here !== o.site;
    const list = (k) => { try { const v = JSON.parse(o.store.getItem(k) || '[]'); return Array.isArray(v) ? v.filter((w) => w && w.code && w.added) : []; } catch (e) { return []; } };
    const put = (k, v) => { try { o.store.setItem(k, v); } catch (e) { /* 저장 공간이 막힌 창 */ } };
    const auth = () => { try { const v = JSON.parse(o.store.getItem('mylink')); return v && v.id && v.key ? v : null; } catch (e) { return null; } };
    const forget = () => { try { o.store.removeItem('mylink'); } catch (e) { /* 위와 같음 */ } };
    const state = { msg: '', at: 0 };
    let run = null, again = false;

    const rows = () => merge(list('mywl'), list('myold'));
    const save = (all) => { const v = view(all); put('mywl', JSON.stringify(v.live)); put('myold', JSON.stringify(v.rest)); };

    async function call(method, path, body, keep) {
      const a = auth(), text = body === undefined ? undefined : JSON.stringify(body);
      const headers = { 'content-type': 'application/json' };
      if (a) headers.authorization = 'Bearer ' + a.id + '.' + a.key;
      const r = await o.fetch(o.url + path, { method, headers, body: text, ...(keep && (text || '').length < 6e4 ? { keepalive: true } : {}) });
      if (!r.ok) { const e = new Error('HTTP ' + r.status); e.status = r.status; throw e; }
      return r.json();
    }

    async function once(keep) {
      const sent = rows(), was = new Map(sent.map((w) => [key(w), JSON.stringify(w)]));
      const got = (await call('POST', '/v1/stars', { rows: sent }, keep)).rows, has = new Set(got.map(key));
      // 보내는 사이에 이 기기에서 바꾼 줄과 서버가 받지 않은 줄은 지키고, 나머지는 서버 답을 따른다
      const mine = rows().filter((w) => was.get(key(w)) !== JSON.stringify(w) || !has.has(key(w)));
      const before = o.store.getItem('mywl');
      save(merge(got, mine));
      return before !== o.store.getItem('mywl');
    }

    /* 여러 번 불려도 한 번에 하나만 돌고, 도는 중에 바뀐 것은 이어서 한 번 더 보낸다 */
    function sync(keep) {
      if (away || !auth()) return Promise.resolve();
      if (run) { again = true; return run; }
      run = (async () => {
        let diff = false;
        try {
          do { again = false; diff = (await once(keep)) || diff; } while (again);
          state.msg = 'ok'; state.at = Date.now();
        } catch (e) {
          if (e.status === 401) { forget(); state.msg = 'out'; } else state.msg = 'fail';
        } finally { run = null; }
        if (o.changed) o.changed(diff);
      })();
      return run;
    }

    /* 답: ok / key(열쇠가 다름) / wait(잠시 막힘) / full(기기가 꽉 참) / off(서버 준비 안 됨) / site(다른 주소) / net */
    async function link(secret) {
      if (away) return 'site';
      try {
        forget();
        const r = await call('POST', '/v1/devices', { key: secret, name: o.name });
        put('mylink', JSON.stringify({ id: r.id, key: r.key }));
      } catch (e) { return { 401: 'key', 403: 'site', 409: 'full', 429: 'wait', 503: 'off' }[e.status] || 'net'; }
      await sync();
      return 'ok';
    }

    const devices = async () => (await call('GET', '/v1/devices')).devices;
    async function unlink(id) {
      const a = auth(), me = a && a.id === id;
      try { await call('DELETE', '/v1/devices/' + id); } catch (e) { if (!me && e.status !== 404) throw e; }
      if (me) { forget(); state.msg = ''; }
    }
    return { rows, save, sync, link, unlink, devices, state, away, call, linked: () => !!auth() };
  }

  const api = { merge, view, add, remove, client };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.MySync = api;
})(typeof self !== 'undefined' ? self : this);
